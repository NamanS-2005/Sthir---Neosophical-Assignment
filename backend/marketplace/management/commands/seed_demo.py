from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from marketplace.models import Booking, Session, User

SESSIONS = [
    ("The Morning Reset", "meditation", 1, 45, 14, "Live online", "Maya Chen",
     "Begin the day with a 45-minute guided meditation. We’ll settle into a comfortable seat, explore a gentle body scan, and finish with a few minutes of quiet reflection. Bring a cushion and a notebook if you like."),
    ("Restorative Sound Bath", "sound", 2, 60, 12, "The Still Room · Brooklyn", "Sofia Rivera",
     "Unwind in a small group with the layered tones of singing bowls. Wear something comfortable and arrive ten minutes early to make yourself a nest with the mats and blankets provided."),
    ("Slow Flow & Stretch", "movement", 3, 50, 16, "Live online", "Anika Rao",
     "Make time for an easy-paced yoga sequence with longer holds and plenty of options. Have a mat or a towel nearby. No previous yoga experience is needed."),
    ("Breath for Balance", "breathwork", 4, 40, 10, "Live online", "Maya Chen",
     "Explore a few gentle breathing patterns and notice how each one feels. The session includes breaks and time to ask questions. You’re welcome to pause or sit out any exercise."),
    ("A Quiet Sunday", "meditation", 6, 35, 20, "Live online", "Maya Chen",
     "Close the week with a short guided meditation and a simple journaling prompt. Bring a notebook and make yourself comfortable somewhere quiet."),
    ("Listening Circle", "sound", 8, 55, 12, "The Still Room · Brooklyn", "Sofia Rivera",
     "Gather for a listening practice using chimes, bowls and stretches of silence. There’s time after the session to share what you noticed."),
]


class Command(BaseCommand):
    help = "Create a local demo catalog and two demo accounts once."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEMO_MODE:
            raise CommandError("Set DEMO_MODE=true to seed local demo data.")
        hosts = {}
        for name, username in (
            ("Maya Chen", "demo-creator"), ("Sofia Rivera", "demo-sofia"), ("Anika Rao", "demo-anika"),
        ):
            hosts[name], _ = User.objects.get_or_create(username=username, defaults={
                "display_name": name, "role": User.Role.CREATOR, "password": "!",
            })
        attendee, created = User.objects.get_or_create(username="demo-user", defaults={
            "display_name": "Jamie Lee", "role": User.Role.USER, "password": "!",
        })
        base = (timezone.now() + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
        paid_sample, _ = Session.objects.get_or_create(
            creator=hosts["Maya Chen"], title="Evening Sound Bath",
            defaults={
                "category": Session.Category.SOUND, "starts_at": base + timedelta(hours=20),
                "duration_minutes": 50, "capacity": 16, "location": "Live online", "price": Decimal("499.00"),
                "description": "Bring a blanket and settle in for a guided evening practice with singing bowls.",
            },
        )
        if paid_sample.price == Decimal("18.00") and not paid_sample.bookings.exists():
            paid_sample.price = Decimal("499.00")
            paid_sample.save(update_fields=["price"])
        if not created:
            return
        for title, category, days, minutes, capacity, location, host, description in SESSIONS:
            Session.objects.create(
                creator=hosts[host], title=title, category=category, starts_at=base + timedelta(days=days),
                duration_minutes=minutes, capacity=capacity, location=location, description=description,
                price=0,
            )
        past = Session.objects.create(
            creator=hosts["Maya Chen"], title="An Evening of Stillness", category="meditation",
            starts_at=base - timedelta(days=4), duration_minutes=40, capacity=12, location="Live online",
            description="A guided evening meditation with a brief journaling exercise.",
        )
        Booking.objects.create(
            user=attendee, session=past, amount=0, status=Booking.Status.CONFIRMED,
            created_at=past.starts_at - timedelta(days=1),
        )
        self.stdout.write(self.style.SUCCESS("Demo accounts and sessions are ready."))
