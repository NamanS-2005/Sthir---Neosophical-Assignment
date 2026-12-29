import base64
import hashlib
import logging
import secrets
import time
from urllib.parse import urlencode, urlsplit

import requests
from django.conf import settings
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from .models import User

logger = logging.getLogger(__name__)
REFRESH_COOKIE = "stillpoint_refresh"
COOKIE_OPTIONS = {"path": "/api/auth/", "httponly": True, "samesite": "Lax"}


def csrf_failure(request, reason=""):
    return JsonResponse({"detail": "Your session verification expired. Reload and try again."}, status=403)


def refresh_cookie(response, token):
    response.set_cookie(
        REFRESH_COOKIE, str(token),
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        secure=settings.COOKIE_SECURE, **COOKIE_OPTIONS,
    )
    return response


def invalidate_refresh(request):
    try:
        RefreshToken(request.COOKIES.get(REFRESH_COOKIE, "")).blacklist()
    except TokenError:
        pass


@require_GET
@ensure_csrf_cookie
def config(request):
    response = JsonResponse({
        "github": bool(settings.GITHUB_CLIENT_ID and settings.GITHUB_CLIENT_SECRET),
        "demo": settings.DEMO_MODE,
        "payments": settings.STRIPE_ENABLED,
        "session": REFRESH_COOKIE in request.COOKIES,
        "csrf": get_token(request),
    })
    response["Cache-Control"] = "no-store"
    return response


def safe_return(value):
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/dashboard"
    if any(ord(character) < 32 for character in value):
        return "/dashboard"
    return value


def callback_url():
    return settings.PUBLIC_ORIGIN + "/api/auth/github/callback/"


@require_GET
def github_start(request):
    if not settings.GITHUB_CLIENT_ID or not settings.GITHUB_CLIENT_SECRET:
        return redirect("/sign-in?error=github_unavailable")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    request.session["github_oauth"] = {
        "state": state, "verifier": verifier, "issued": time.time(),
        "next": safe_return(request.GET.get("next")),
    }
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return redirect("https://github.com/login/oauth/authorize?" + urlencode({
        "client_id": settings.GITHUB_CLIENT_ID,
        "redirect_uri": callback_url(), "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    }))


@require_GET
def github_callback(request):
    flow = request.session.pop("github_oauth", {})
    state = request.GET.get("state", "")
    code = request.GET.get("code", "")
    if (not code or not state or not secrets.compare_digest(
        flow.get("state", "").encode(), state.encode()
    ) or time.time() - flow.get("issued", 0) > 600):
        return redirect("/sign-in?error=github_state")

    try:
        exchange = requests.post("https://github.com/login/oauth/access_token", data={
            "client_id": settings.GITHUB_CLIENT_ID, "client_secret": settings.GITHUB_CLIENT_SECRET,
            "redirect_uri": callback_url(), "code": code, "code_verifier": flow["verifier"],
        }, headers={"Accept": "application/json"}, timeout=8)
        exchange.raise_for_status()
        provider_token = exchange.json()["access_token"]
        profile = requests.get("https://api.github.com/user", headers={
            "Authorization": f"Bearer {provider_token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }, timeout=8)
        profile.raise_for_status()
        identity = profile.json()
        github_id = int(identity["id"])
        name = str(identity.get("name") or identity["login"])[:80]
        avatar = urlsplit(str(identity.get("avatar_url", "")))
    except (requests.RequestException, KeyError, TypeError, ValueError):
        logger.warning("GitHub OAuth exchange or profile lookup failed.")
        return redirect("/sign-in?error=github_failed")

    user, _ = User.objects.get_or_create(github_id=github_id, defaults={
        "username": f"github-{github_id}", "display_name": name,
        "avatar": avatar.geturl()[:400] if avatar.scheme == "https" and avatar.netloc == "avatars.githubusercontent.com" else "",
        "password": "!",
    })
    if not user.is_active:
        return redirect("/sign-in?error=github_failed")

    role = User.Role.CREATOR if str(github_id) in settings.GITHUB_CREATOR_IDS else User.Role.USER
    if user.role != role:
        user.role = role
        user.save(update_fields=["role"])
    invalidate_refresh(request)
    request.session.cycle_key()
    return refresh_cookie(redirect(flow["next"]), RefreshToken.for_user(user))


@require_POST
@csrf_protect
def refresh(request):
    token = request.COOKIES.get(REFRESH_COOKIE)
    if not token:
        return JsonResponse({"detail": "Sign in to continue."}, status=401)
    serializer = TokenRefreshSerializer(data={"refresh": token})
    try:
        serializer.is_valid(raise_exception=True)
    except (TokenError, InvalidToken, AuthenticationFailed):
        return JsonResponse({"detail": "Your sign-in expired. Please sign in again."}, status=401)
    response = JsonResponse({"access": serializer.validated_data["access"]})
    response["Cache-Control"] = "no-store"
    return refresh_cookie(response, serializer.validated_data["refresh"])


@require_POST
@csrf_protect
def logout(request):
    invalidate_refresh(request)
    response = JsonResponse({"detail": "Signed out."})
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_OPTIONS["path"], samesite="Lax")
    return response


@require_POST
@csrf_protect
def demo_login(request, role):
    if not settings.DEMO_MODE or role not in User.Role.values:
        return JsonResponse({"detail": "Demo account unavailable."}, status=404)
    user = User.objects.filter(username=f"demo-{role}", role=role, is_active=True).first()
    if user is None:
        return JsonResponse({"detail": "The demo accounts are still being prepared."}, status=503)
    invalidate_refresh(request)
    request.session.cycle_key()
    return refresh_cookie(JsonResponse({"detail": "Signed in."}), RefreshToken.for_user(user))
