from datetime import timedelta

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.utils import timezone


class User(AbstractUser):
    class Role(models.TextChoices):
        USER = "user", "User"
        CREATOR = "creator", "Creator"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.USER)
    display_name = models.CharField(max_length=80, blank=True)
    avatar = models.CharField(max_length=400, blank=True)
    github_id = models.PositiveBigIntegerField(null=True, unique=True)


class Session(models.Model):
    class Category(models.TextChoices):
        MEDITATION = "meditation", "Meditation"
        BREATHWORK = "breathwork", "Breathwork"
        MOVEMENT = "movement", "Movement"
        SOUND = "sound", "Sound"

    creator = models.ForeignKey(User, on_delete=models.PROTECT, related_name="hosted_sessions")
    title = models.CharField(max_length=120)
    description = models.TextField(max_length=5000)
    category = models.CharField(max_length=20, choices=Category.choices)
    starts_at = models.DateTimeField()
    duration_minutes = models.PositiveSmallIntegerField()
    capacity = models.PositiveSmallIntegerField()
    price = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    location = models.CharField(max_length=160)
    cover = models.CharField(max_length=400, blank=True)
    archived = models.BooleanField(default=False)

    class Meta:
        ordering = ("starts_at", "id")
        indexes = [models.Index(fields=["archived", "starts_at"])]
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name="nonnegative_price"),
            models.CheckConstraint(condition=Q(capacity__gte=1), name="positive_capacity"),
            models.CheckConstraint(condition=Q(duration_minutes__gte=1), name="positive_duration"),
        ]

    @property
    def ends_at(self):
        return self.starts_at + timedelta(minutes=self.duration_minutes)


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting payment"
        CONFIRMED = "confirmed", "Confirmed"
        EXPIRED = "expired", "Expired"

    session = models.ForeignKey(Session, on_delete=models.PROTECT, related_name="bookings")
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="bookings")
    status = models.CharField(max_length=12, choices=Status.choices)
    amount = models.DecimalField(max_digits=7, decimal_places=2)
    created_at = models.DateTimeField(default=timezone.now)
    stripe_checkout_id = models.CharField(max_length=255, null=True, unique=True)
    checkout_url = models.URLField(max_length=1000, blank=True)

    class Meta:
        ordering = ("-created_at", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=["session", "user"],
                condition=Q(status__in=["pending", "confirmed"]),
                name="one_active_booking_per_user_session",
            ),
        ]
