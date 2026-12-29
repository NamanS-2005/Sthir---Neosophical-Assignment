import hashlib
import hmac
import json
import logging
import re
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework.exceptions import APIException

from .models import Booking, Session

logger = logging.getLogger(__name__)
CHECKOUT_WINDOW = timedelta(minutes=33)
PAID_BOOKING_LEAD = timedelta(minutes=35)
PAYMENT_LINKS_API = "https://api.razorpay.com/v1/payment_links"
PAYMENT_EVENTS = {"payment_link.paid", "payment_link.expired", "payment_link.cancelled"}


class PaymentUnavailable(APIException):
    status_code = 503
    default_detail = "Razorpay checkout is temporarily unavailable. Please try again shortly."


def paise(amount):
    return int(amount * 100)


def is_razorpay_link(value):
    return isinstance(value, str) and re.fullmatch(r"plink_[a-zA-Z0-9]+", value) is not None


def razorpay_request(method, url, **kwargs):
    try:
        response = requests.request(
            method, url, auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
            headers={"Accept": "application/json"}, timeout=(3, 8), allow_redirects=False, **kwargs,
        )
        response.raise_for_status()
        if response.status_code >= 300:
            raise ValueError("Unexpected Razorpay redirect")
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Unexpected Razorpay response")
        return data
    except (ValueError, requests.RequestException) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        logger.warning("Razorpay %s failed (status %s).", method, status)
        raise PaymentUnavailable() from None


def checkout_url(booking):
    amount = paise(booking.amount)
    data = {
        "amount": amount,
        "currency": "INR",
        "accept_partial": False,
        "description": booking.session.title,
        "reference_id": f"sp-{secrets.token_hex(16)}",
        "expire_by": int((booking.created_at + CHECKOUT_WINDOW).timestamp()),
        "notify": {"sms": False, "email": False},
        "reminder_enable": False,
    }
    if not settings.LOCAL_ORIGIN:
        data.update(
            callback_url=f"{settings.PUBLIC_ORIGIN}/dashboard?payment=returned&booking={booking.pk}",
            callback_method="get",
        )
    link = razorpay_request("POST", PAYMENT_LINKS_API, json=data)
    link_id = link.get("id")
    hosted_url = link.get("short_url")
    if not isinstance(hosted_url, str):
        raise PaymentUnavailable()
    try:
        origin = urlsplit(hosted_url)
    except ValueError:
        raise PaymentUnavailable() from None
    if (
        not is_razorpay_link(link_id) or origin.scheme != "https"
        or origin.netloc not in {"rzp.io", "rzp.link"}
        or link.get("amount") != amount or link.get("currency") != "INR"
        or link.get("reference_id") != data["reference_id"]
    ):
        raise PaymentUnavailable()
    booking.payment_link_id = link_id
    booking.checkout_url = hosted_url
    booking.save(update_fields=["payment_link_id", "checkout_url"])


def apply_checkout(link):
    link_id = link.get("id")
    if not is_razorpay_link(link_id):
        return
    match = Booking.objects.filter(payment_link_id=link_id).values_list("session_id", "pk").first()
    if match is None:
        return
    session_id, booking_pk = match
    with transaction.atomic():
        Session.objects.select_for_update().get(pk=session_id)
        booking = Booking.objects.select_for_update().get(pk=booking_pk)
        if (
            booking.status != Booking.Status.PENDING or booking.amount <= 0
            or link.get("amount") != paise(booking.amount) or link.get("currency") != "INR"
        ):
            return
        if link.get("status") == "paid" and link.get("amount_paid") == paise(booking.amount):
            booking.status = Booking.Status.CONFIRMED
        elif link.get("status") in {"expired", "cancelled"} and link.get("amount_paid") == 0:
            booking.status = Booking.Status.EXPIRED
        else:
            return
        booking.checkout_url = ""
        booking.save(update_fields=["status", "checkout_url"])


def reconcile(booking):
    if booking.status != Booking.Status.PENDING or not is_razorpay_link(booking.payment_link_id):
        return
    if not settings.RAZORPAY_ENABLED:
        raise PaymentUnavailable("Razorpay test checkout is unavailable.")
    link = razorpay_request("GET", f"{PAYMENT_LINKS_API}/{booking.payment_link_id}")
    if link.get("id") != booking.payment_link_id:
        raise PaymentUnavailable()
    apply_checkout(link)
    booking.refresh_from_db()


@csrf_exempt
@require_POST
def webhook(request):
    if not settings.RAZORPAY_ENABLED or not settings.RAZORPAY_WEBHOOK_SECRET:
        return JsonResponse({"detail": "The Razorpay webhook is not configured."}, status=503)
    expected = hmac.new(settings.RAZORPAY_WEBHOOK_SECRET.encode(), request.body, hashlib.sha256).hexdigest()
    signature = request.headers.get("X-Razorpay-Signature", "")
    if not signature.isascii() or not hmac.compare_digest(expected, signature):
        return JsonResponse({"detail": "Invalid webhook signature."}, status=400)
    try:
        event = json.loads(request.body)
        if event.get("event") in PAYMENT_EVENTS:
            apply_checkout(event["payload"]["payment_link"]["entity"])
    except (ValueError, KeyError, AttributeError, TypeError):
        return JsonResponse({"detail": "Invalid Razorpay event."}, status=400)
    return JsonResponse({"received": True})
