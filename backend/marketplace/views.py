from django.conf import settings
from django.db import connection, transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_GET
from rest_framework import generics, permissions, status
from rest_framework.decorators import api_view, parser_classes, permission_classes, throttle_classes
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from . import payments
from .models import Booking, Session, User
from .serializers import BookingSerializer, CreatorBookingSerializer, ProfileSerializer, SessionSerializer
from .storage import upload_image

RESERVED = (Booking.Status.PENDING, Booking.Status.CONFIRMED)


class Conflict(APIException):
    status_code = 409


class BookingThrottle(UserRateThrottle):
    scope = "booking"


class UploadThrottle(UserRateThrottle):
    scope = "upload"


class Creator(permissions.BasePermission):
    message = "This action requires a creator account."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == User.Role.CREATOR


class Attendee(permissions.BasePermission):
    message = "This action requires an attendee account."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == User.Role.USER


class Pages(PageNumberPagination):
    page_size = 9


def sessions():
    return Session.objects.select_related("creator").annotate(
        occupied=Count("bookings", filter=Q(bookings__status__in=RESERVED)),
    )


@require_GET
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})


class Catalog(generics.ListAPIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    serializer_class = SessionSerializer
    pagination_class = Pages

    def get_queryset(self):
        queryset = sessions().filter(archived=False, starts_at__gt=timezone.now())
        category = self.request.query_params.get("category")
        if category in Session.Category.values:
            queryset = queryset.filter(category=category)
        search = self.request.query_params.get("q", "").strip()[:100]
        if search:
            queryset = queryset.filter(
                Q(title__icontains=search) | Q(description__icontains=search)
                | Q(creator__display_name__icontains=search) | Q(location__icontains=search),
            )
        return queryset.order_by("starts_at", "id")


class SessionDetail(generics.RetrieveAPIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    serializer_class = SessionSerializer

    def get_queryset(self):
        return sessions().filter(archived=False)


class Profile(generics.RetrieveUpdateAPIView):
    serializer_class = ProfileSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user


class CreatorSessions(generics.ListCreateAPIView):
    serializer_class = SessionSerializer
    permission_classes = [Creator]

    def get_queryset(self):
        return sessions().filter(creator=self.request.user).order_by("archived", "starts_at", "id")

    def perform_create(self, serializer):
        if serializer.validated_data.get("price", 0) > 0 and not settings.RAZORPAY_ENABLED:
            raise ValidationError({"price": "Configure Razorpay test mode before publishing paid sessions."})
        serializer.save(creator=self.request.user).occupied = 0


class CreatorSession(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = SessionSerializer
    permission_classes = [Creator]

    def get_queryset(self):
        return sessions().filter(creator=self.request.user)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        get_object_or_404(Session.objects.select_for_update(), pk=kwargs["pk"], creator=request.user)
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        if serializer.instance.archived:
            raise Conflict("Archived sessions are read-only.")
        price = serializer.validated_data.get("price", serializer.instance.price)
        if price > 0 and price != serializer.instance.price and not settings.RAZORPAY_ENABLED:
            raise ValidationError({"price": "Configure Razorpay test mode before publishing paid sessions."})
        serializer.save()

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        session = get_object_or_404(Session.objects.select_for_update(), pk=kwargs["pk"], creator=request.user)
        if session.bookings.filter(status=Booking.Status.PENDING).exists():
            raise Conflict("Wait for pending payments to resolve before archiving this session.")
        session.archived = True
        session.save(update_fields=["archived"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class CreatorBookings(generics.ListAPIView):
    serializer_class = CreatorBookingSerializer
    permission_classes = [Creator]

    def get_queryset(self):
        queryset = Booking.objects.filter(session__creator=self.request.user).select_related("session", "user")
        if "session" in self.request.query_params:
            raw_id = self.request.query_params["session"]
            if not raw_id.isascii() or not raw_id.isdecimal() or len(raw_id) > 18:
                raise ValidationError({"session": "Choose a valid session."})
            queryset = queryset.filter(session_id=raw_id)
        return queryset


class MyBookings(generics.ListAPIView):
    serializer_class = BookingSerializer
    permission_classes = [Attendee]

    def get_queryset(self):
        return Booking.objects.filter(user=self.request.user).select_related("session")


def reserve(user, session_id):
    with transaction.atomic():
        session = get_object_or_404(Session.objects.select_for_update(), pk=session_id, archived=False)
        if session.starts_at <= timezone.now():
            raise Conflict("This session has already started.")
        existing = session.bookings.filter(user=user, status__in=RESERVED).first()
        if existing:
            return existing, False
        if session.bookings.filter(status__in=RESERVED).count() >= session.capacity:
            raise Conflict("This session is sold out.")
        if session.price > 0 and not settings.RAZORPAY_ENABLED:
            raise payments.PaymentUnavailable("Paid bookings are currently unavailable.")
        if session.price > 0 and session.starts_at <= timezone.now() + payments.PAID_BOOKING_LEAD:
            raise Conflict("Paid bookings close 35 minutes before the session starts.")
        booking = Booking.objects.create(
            session=session, user=user, amount=session.price,
            status=Booking.Status.PENDING if session.price > 0 else Booking.Status.CONFIRMED,
        )
        if booking.status == Booking.Status.PENDING:
            payments.checkout_url(booking)
        return booking, True


def booking_response(booking, created=False):
    checkout = None
    if booking.status == Booking.Status.PENDING:
        if not settings.RAZORPAY_ENABLED:
            raise payments.PaymentUnavailable()
        if not payments.is_razorpay_link(booking.payment_link_id):
            raise Conflict("This reservation has no active Razorpay checkout.")
        checkout = booking.checkout_url
    return Response(
        {"booking": BookingSerializer(booking).data, "checkout_url": checkout},
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([Attendee])
@throttle_classes([BookingThrottle])
def book(request, pk):
    booking, created = reserve(request.user, pk)
    if not created and booking.status == Booking.Status.PENDING:
        payments.reconcile(booking)
        if booking.status == Booking.Status.EXPIRED:
            booking, created = reserve(request.user, pk)
    return booking_response(booking, created)


@api_view(["POST"])
@permission_classes([Attendee])
@throttle_classes([BookingThrottle])
def resume_checkout(request, pk):
    booking = get_object_or_404(Booking.objects.select_related("session"), pk=pk, user=request.user)
    if booking.status == Booking.Status.EXPIRED or booking.session.starts_at <= timezone.now():
        raise Conflict("This reservation cannot be paid now.")
    payments.reconcile(booking)
    if booking.status == Booking.Status.EXPIRED:
        raise Conflict("This checkout expired. Return to the session to reserve another spot.")
    return booking_response(booking)


@api_view(["POST"])
@permission_classes([Attendee])
@throttle_classes([BookingThrottle])
def payment_status(request, pk):
    booking = get_object_or_404(Booking.objects.select_related("session"), pk=pk, user=request.user)
    payments.reconcile(booking)
    return Response(BookingSerializer(booking).data)


@api_view(["POST"])
@parser_classes([MultiPartParser])
@throttle_classes([UploadThrottle])
def upload(request):
    kind = request.data.get("kind")
    if kind not in ("cover", "avatar"):
        raise ValidationError({"kind": "Select a valid image type."})
    if kind == "cover" and request.user.role != User.Role.CREATOR:
        return Response({"detail": "Only creators can upload session covers."}, status=403)
    return Response({"url": upload_image(request.user, kind, request.FILES.get("image"))}, status=201)
