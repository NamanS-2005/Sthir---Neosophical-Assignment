import re
from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from .models import Booking, Session, User
from .payments import PAID_BOOKING_LEAD
from .storage import MEDIA_PREFIX


def owned_image(value, user, kind):
    expected = re.escape(f"{MEDIA_PREFIX}{kind}/{user.pk}/") + r"[a-f0-9]{32}\.jpg"
    if value and not re.fullmatch(expected, value):
        raise serializers.ValidationError("Select an image uploaded from this account.")
    return value


class ProfileSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(max_length=80, min_length=2)

    class Meta:
        model = User
        fields = ("id", "display_name", "avatar", "role", "github_id")
        read_only_fields = ("id", "role", "github_id")

    def validate_avatar(self, value):
        return owned_image(value, self.context["request"].user, "avatar")


class SessionSerializer(serializers.ModelSerializer):
    creator_name = serializers.CharField(source="creator.display_name", read_only=True)
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    ends_at = serializers.DateTimeField(read_only=True)
    seats_left = serializers.SerializerMethodField()
    booking_available = serializers.SerializerMethodField()
    duration_minutes = serializers.IntegerField(min_value=5, max_value=480)
    capacity = serializers.IntegerField(min_value=1, max_value=1000)

    class Meta:
        model = Session
        fields = (
            "id", "creator_name", "title", "description", "category", "category_label",
            "starts_at", "ends_at", "duration_minutes", "capacity", "price", "location",
            "cover", "archived", "seats_left", "booking_available",
        )
        read_only_fields = ("archived",)

    def get_seats_left(self, obj):
        return max(obj.capacity - obj.occupied, 0)

    def get_booking_available(self, obj):
        from django.conf import settings
        now = timezone.now()
        return (
            not obj.archived and obj.starts_at > now and obj.capacity > obj.occupied
            and (obj.price == 0 or (settings.RAZORPAY_ENABLED and obj.starts_at > now + PAID_BOOKING_LEAD))
        )

    def validate_cover(self, value):
        return owned_image(value, self.context["request"].user, "cover")

    def validate_price(self, value):
        if value < 0 or 0 < value < Decimal("1.00"):
            raise serializers.ValidationError("Enter 0 for a free session, or at least ₹1.")
        return value

    def validate(self, attrs):
        old = self.instance
        if "starts_at" in attrs and attrs["starts_at"] <= timezone.now():
            if old is None or attrs["starts_at"] != old.starts_at:
                raise serializers.ValidationError({"starts_at": "Choose a future start time."})
        if old is not None and old.occupied:
            for field in ("starts_at", "duration_minutes", "location", "price"):
                if field in attrs and attrs[field] != getattr(old, field):
                    raise serializers.ValidationError({field: "This field is locked after the first reservation."})
            if attrs.get("capacity", old.capacity) < old.occupied:
                raise serializers.ValidationError({"capacity": f"There are already {old.occupied} reserved seats."})
        return attrs


class BookingSerializer(serializers.ModelSerializer):
    session_id = serializers.IntegerField(read_only=True)
    title = serializers.CharField(source="session.title")
    starts_at = serializers.DateTimeField(source="session.starts_at")
    ends_at = serializers.DateTimeField(source="session.ends_at")
    location = serializers.CharField(source="session.location")
    cover = serializers.CharField(source="session.cover")
    category = serializers.CharField(source="session.category")
    period = serializers.SerializerMethodField()

    class Meta:
        model = Booking
        fields = (
            "id", "session_id", "title", "starts_at", "ends_at", "location", "cover", "category",
            "status", "amount", "period", "created_at",
        )

    def get_period(self, obj):
        if obj.status == Booking.Status.EXPIRED or obj.session.ends_at <= timezone.now():
            return "past"
        return "active"


class CreatorBookingSerializer(BookingSerializer):
    attendee = serializers.CharField(source="user.display_name")

    class Meta(BookingSerializer.Meta):
        fields = (*BookingSerializer.Meta.fields, "attendee")
