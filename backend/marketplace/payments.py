import logging
from datetime import timedelta

import stripe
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


class PaymentUnavailable(APIException):
    status_code = 503
    default_detail = "Checkout is temporarily unavailable. You can retry from your bookings."


def stripe_client():
    return stripe.StripeClient(
        settings.STRIPE_SECRET_KEY, max_network_retries=1,
        http_client=stripe.RequestsClient(timeout=8),
    )


def cents(amount):
    return int(amount * 100)


def checkout_url(booking):
    if booking.checkout_url:
        return booking.checkout_url
    origin = settings.PUBLIC_ORIGIN
    try:
        checkout = stripe_client().v1.checkout.sessions.create({
            "mode": "payment",
            "expires_at": int((booking.created_at + CHECKOUT_WINDOW).timestamp()),
            "payment_method_types": ["card"],
            "client_reference_id": str(booking.pk),
            "metadata": {"booking_id": str(booking.pk)},
            "success_url": f"{origin}/dashboard?payment=returned",
            "cancel_url": f"{origin}/dashboard?payment=cancelled",
            "line_items": [{
                "price_data": {
                    "currency": "usd",
                    "product_data": {"name": f"Stillpoint session #{booking.session_id}"},
                    "unit_amount": cents(booking.amount),
                },
                "quantity": 1,
            }],
        }, options={"idempotency_key": f"stillpoint-booking-{booking.pk}"})
    except stripe.StripeError:
        logger.warning("Stripe Checkout creation failed for booking %s.", booking.pk)
        raise PaymentUnavailable() from None
    booking.stripe_checkout_id = checkout.id
    booking.checkout_url = checkout.url
    booking.save(update_fields=["stripe_checkout_id", "checkout_url"])
    return booking.checkout_url


@csrf_exempt
@require_POST
def webhook(request):
    if not settings.STRIPE_ENABLED:
        return JsonResponse({"detail": "Payments are disabled."}, status=503)
    try:
        event = stripe.Webhook.construct_event(
            request.body, request.headers.get("Stripe-Signature", ""), settings.STRIPE_WEBHOOK_SECRET,
        )
    except (ValueError, stripe.SignatureVerificationError):
        return JsonResponse({"detail": "Invalid webhook signature."}, status=400)
    kind = event["type"]
    if event["livemode"] or kind not in {"checkout.session.completed", "checkout.session.expired"}:
        return JsonResponse({"received": True})
    checkout = event["data"]["object"]
    booking_id = (checkout.get("metadata") or {}).get("booking_id", "")
    if not isinstance(booking_id, str) or not booking_id.isascii() or not booking_id.isdecimal() or len(booking_id) > 18:
        return JsonResponse({"received": True})
    found = Booking.objects.filter(pk=booking_id).values_list("session_id", flat=True).first()
    if found is None:
        return JsonResponse({"received": True})

    with transaction.atomic():
        Session.objects.select_for_update().get(pk=found)
        booking = Booking.objects.select_for_update().get(pk=booking_id)
        if (
            booking.status != Booking.Status.PENDING or booking.amount <= 0
            or booking.stripe_checkout_id not in (None, checkout["id"])
            or checkout.get("client_reference_id") != str(booking.pk)
            or checkout.get("amount_total") != cents(booking.amount)
            or checkout.get("currency") != "usd"
        ):
            return JsonResponse({"received": True})
        if kind == "checkout.session.expired":
            booking.status = Booking.Status.EXPIRED
        elif checkout.get("payment_status") == "paid":
            booking.status = Booking.Status.CONFIRMED
        else:
            return JsonResponse({"received": True})
        booking.stripe_checkout_id = checkout["id"]
        booking.checkout_url = ""
        booking.save(update_fields=["status", "stripe_checkout_id", "checkout_url"])
    return JsonResponse({"received": True})
