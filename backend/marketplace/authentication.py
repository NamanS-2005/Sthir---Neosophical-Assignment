import base64
import hashlib
import logging
import secrets
import time
from urllib.parse import urlencode, urlsplit

import requests
from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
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
PORTAL_ROLES = {"attendee": User.Role.USER, "creator": User.Role.CREATOR}
AUTH_ACTIONS = {"sign-in", "sign-up"}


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
        "github": settings.GITHUB_ENABLED,
        "demo": settings.DEMO_MODE,
        "payments": settings.RAZORPAY_ENABLED,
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


def portal_error(error, portal=None, action=None, next_path=None):
    path = f"/{portal}/{action}" if portal in PORTAL_ROLES and action in AUTH_ACTIONS else "/sign-in"
    query = {"error": error}
    if next_path and next_path != "/dashboard":
        query["next"] = next_path
    return redirect(path + "?" + urlencode(query))


@require_GET
@never_cache
def github_start(request):
    portal = request.GET.get("portal", "attendee")
    action = request.GET.get("action", "sign-in")
    if portal not in PORTAL_ROLES or action not in AUTH_ACTIONS:
        return portal_error("github_flow")
    next_path = safe_return(request.GET.get("next"))
    if not settings.GITHUB_ENABLED:
        return portal_error("github_unavailable", portal, action, next_path)
    switch_account = request.GET.get("switch_account") == "1"
    if request.get_host().lower() != urlsplit(settings.PUBLIC_ORIGIN).netloc.lower():
        local_parameters = {
            "next": next_path, "portal": portal, "action": action,
        }
        if switch_account:
            local_parameters["switch_account"] = "1"
        return redirect(settings.PUBLIC_ORIGIN + "/api/auth/github/?" + urlencode(local_parameters))
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    request.session["github_oauth"] = {
        "state": state, "verifier": verifier, "issued": time.time(),
        "next": next_path, "portal": portal, "action": action,
    }
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    provider_parameters = {
        "client_id": settings.GITHUB_CLIENT_ID,
        "redirect_uri": callback_url(), "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    }
    if switch_account or action == "sign-up":
        provider_parameters["prompt"] = "select_account"
    return redirect("https://github.com/login/oauth/authorize?" + urlencode(provider_parameters))


@transaction.atomic
def resolve_account(github_id, name, avatar, portal, action):
    role = PORTAL_ROLES[portal]
    creator_id = str(github_id) in settings.GITHUB_CREATOR_IDS
    accounts = User.objects.select_for_update()
    if action == "sign-in":
        user = accounts.filter(github_id=github_id).first()
        if user is None:
            return None, "account_missing"
    else:
        if role == User.Role.CREATOR and settings.GITHUB_CREATOR_IDS and not creator_id:
            return None, "creator_not_allowed"
        user, created = accounts.get_or_create(github_id=github_id, defaults={
            "username": f"github-{github_id}", "display_name": name,
            "avatar": avatar, "role": role, "password": "!",
        })
        if created:
            return user, None
    if not user.is_active:
        return None, "github_failed"
    if user.role != role:
        if action == "sign-up" and role == User.Role.CREATOR and creator_id:
            user.role = User.Role.CREATOR
            user.save(update_fields=["role"])
            return user, None
        return None, "account_role_creator" if user.role == User.Role.CREATOR else "account_role_attendee"
    if action == "sign-up":
        return None, "account_exists"
    return user, None


@require_GET
@never_cache
def github_callback(request):
    flow = request.session.pop("github_oauth", {})
    portal, action, next_path = flow.get("portal"), flow.get("action"), flow.get("next")
    state = request.GET.get("state", "")
    code = request.GET.get("code", "")
    if (
        portal not in PORTAL_ROLES or action not in AUTH_ACTIONS or not code or not state
        or not secrets.compare_digest(flow.get("state", "").encode(), state.encode())
        or time.time() - flow.get("issued", 0) > 600
    ):
        return portal_error("github_state", portal, action, next_path)

    try:
        exchange = requests.post("https://github.com/login/oauth/access_token", data={
            "client_id": settings.GITHUB_CLIENT_ID, "client_secret": settings.GITHUB_CLIENT_SECRET,
            "redirect_uri": callback_url(), "code": code, "code_verifier": flow["verifier"],
        }, headers={"Accept": "application/json"}, timeout=8)
        token_payload = exchange.json()
        if isinstance(token_payload, dict) and token_payload.get("error") in {
            "incorrect_client_credentials", "redirect_uri_mismatch",
        }:
            logger.warning("GitHub OAuth rejected the client configuration.")
            return portal_error("github_config", portal, action, next_path)
        exchange.raise_for_status()
        provider_token = token_payload["access_token"]
        profile = requests.get("https://api.github.com/user", headers={
            "Authorization": f"Bearer {provider_token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }, timeout=8)
        profile.raise_for_status()
        identity = profile.json()
        github_id = int(identity["id"])
        if github_id <= 0:
            raise ValueError("Invalid provider identity")
        name = str(identity.get("name") or identity["login"])[:80]
        avatar = urlsplit(str(identity.get("avatar_url", "")))
    except (requests.RequestException, KeyError, TypeError, ValueError):
        logger.warning("GitHub OAuth exchange or profile lookup failed.")
        return portal_error("github_failed", portal, action, next_path)

    avatar_url = avatar.geturl()[:400] if avatar.scheme == "https" and avatar.netloc == "avatars.githubusercontent.com" else ""
    user, error = resolve_account(github_id, name, avatar_url, portal, action)
    if error:
        return portal_error(error, portal, action, next_path)
    invalidate_refresh(request)
    request.session.cycle_key()
    destination = "/creator" if user.role == User.Role.CREATOR else next_path
    return refresh_cookie(redirect(destination), RefreshToken.for_user(user))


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
