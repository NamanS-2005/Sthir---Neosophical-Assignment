import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Booking, Session, User
from .views import Conflict, reserve

TEST_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


def create_session(creator, **overrides):
    fields = {
        "creator": creator, "title": "A short meditation", "description": "Guided practice for beginners.",
        "category": Session.Category.MEDITATION, "duration_minutes": 30, "capacity": 1,
        "location": "Live online", "starts_at": timezone.now() + timedelta(days=1),
    }
    return Session.objects.create(**(fields | overrides))


def authenticated(user):
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
    return api


def begin_github(browser, portal, action, **params):
    response = browser.get("/api/auth/github/", {"portal": portal, "action": action, **params})
    return parse_qs(urlsplit(response.url).query)


def finish_github(browser, query, **params):
    return browser.get("/api/auth/github/callback/", {"code": "sample", "state": query["state"][0], **params})


@override_settings(CACHES=TEST_CACHE)
class MarketplaceTests(TestCase):
    def setUp(self):
        self.creator = User.objects.create(username="creator", display_name="Maya", role=User.Role.CREATOR)
        self.other_creator = User.objects.create(username="other", role=User.Role.CREATOR)
        self.attendee = User.objects.create(username="attendee", display_name="Jamie")
        self.session = create_session(self.creator)

    def test_creator_crud_and_ownership(self):
        path = f"/api/creator/sessions/{self.session.pk}/"
        self.assertEqual(authenticated(self.attendee).get(path).status_code, 403)
        self.assertEqual(authenticated(self.other_creator).patch(path, {"title": "Other"}, format="json").status_code, 404)
        api = authenticated(self.creator)
        response = api.post("/api/creator/sessions/", {
            "title": "Evening breathwork", "description": "Guided practice.", "category": "breathwork",
            "starts_at": (timezone.now() + timedelta(days=2)).isoformat(), "duration_minutes": 45,
            "capacity": 10, "location": "Online",
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["seats_left"], 10)
        self.assertEqual(api.patch(path, {"title": "Morning practice"}, format="json").status_code, 200)
        self.assertEqual(APIClient().get("/api/sessions/?q=morning").data["count"], 1)
        self.assertEqual(api.delete(path).status_code, 204)
        self.assertEqual(APIClient().get(f"/api/sessions/{self.session.pk}/").status_code, 404)

    def test_bookings_are_idempotent_and_dashboard_views_are_scoped(self):
        path = f"/api/sessions/{self.session.pk}/book/"
        self.assertEqual(APIClient().post(path).status_code, 401)
        self.assertEqual(authenticated(self.creator).post(path).status_code, 403)
        api = authenticated(self.attendee)
        first = api.post(path)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(api.post(path).data["booking"]["id"], first.data["booking"]["id"])
        other = User.objects.create(username="other-attendee")
        self.assertEqual(authenticated(other).post(path).status_code, 409)
        self.assertEqual(authenticated(other).get("/api/bookings/").data, [])
        self.assertEqual(authenticated(self.other_creator).get("/api/creator/bookings/").data, [])
        creator_api = authenticated(self.creator)
        self.assertEqual(creator_api.get("/api/creator/bookings/").data[0]["attendee"], "Jamie")
        creator_path = f"/api/creator/sessions/{self.session.pk}/"
        self.assertEqual(creator_api.patch(creator_path, {"location": "Another location"}, format="json").status_code, 400)
        self.assertEqual(creator_api.delete(creator_path).status_code, 204)
        self.assertEqual(api.get("/api/bookings/").data[0]["period"], "active")
        Session.objects.filter(pk=self.session.pk).update(starts_at=timezone.now() - timedelta(days=1))
        self.assertEqual(api.get("/api/bookings/").data[0]["period"], "past")

    def test_profile_rejects_avatar_from_another_account_and_role_changes(self):
        api = authenticated(self.attendee)
        response = api.patch("/api/profile/", {"display_name": "Jamie K", "role": "creator"}, format="json")
        self.assertEqual(response.data["role"], "user")
        self.assertEqual(response.data["display_name"], "Jamie K")
        url = f"/api/media/avatar/{self.creator.pk}/" + "a" * 32 + ".jpg"
        self.assertEqual(api.patch("/api/profile/", {"avatar": url}, format="json").status_code, 400)

    def test_invalid_upload_and_booking_rate_limit(self):
        api = authenticated(self.attendee)
        upload = SimpleUploadedFile("sample.png", b"not an image", content_type="image/png")
        response = api.post("/api/uploads/", {"image": upload, "kind": "avatar"}, format="multipart")
        self.assertEqual(response.status_code, 400)
        path = f"/api/sessions/{self.session.pk}/book/"
        for _ in range(20):
            self.assertIn(api.post(path).status_code, (200, 201))
        self.assertEqual(api.post(path).status_code, 429)

    @override_settings(DEMO_MODE=True)
    def test_demo_session_requires_csrf_and_rotates_refresh(self):
        User.objects.create(username="demo-user")
        browser = Client(enforce_csrf_checks=True)
        self.assertEqual(browser.post("/api/auth/demo/user/").status_code, 403)
        csrf = browser.get("/api/auth/config/").json()["csrf"]
        self.assertEqual(browser.post("/api/auth/demo/user/", HTTP_X_CSRFTOKEN=csrf).status_code, 200)
        first = browser.cookies["stillpoint_refresh"].value
        self.assertTrue(browser.cookies["stillpoint_refresh"]["httponly"])
        refresh = browser.post("/api/auth/refresh/", HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(refresh.status_code, 200)
        self.assertNotEqual(first, browser.cookies["stillpoint_refresh"].value)
        self.assertEqual(browser.get("/api/profile/", HTTP_AUTHORIZATION="Bearer " + refresh.json()["access"]).status_code, 200)
        browser.post("/api/auth/logout/", HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(browser.post("/api/auth/refresh/", HTTP_X_CSRFTOKEN=csrf).status_code, 401)

    @override_settings(PUBLIC_ORIGIN="http://testserver", GITHUB_ENABLED=True, GITHUB_CLIENT_ID="test-id", GITHUB_CLIENT_SECRET="test-secret", GITHUB_CREATOR_IDS={"42"})
    @patch("marketplace.authentication.requests.get")
    @patch("marketplace.authentication.requests.post")
    def test_creator_signup_verifies_state_and_creator_can_sign_in(self, exchange, profile):
        exchange.return_value.json.return_value = {"access_token": "test-provider-token"}
        profile.return_value.json.return_value = {"id": 42, "login": "maya", "name": "Maya"}
        browser = Client()
        query = begin_github(browser, "creator", "sign-up")
        response = finish_github(browser, query, state="incorrect")
        self.assertEqual(response.url, "/creator/sign-up?error=github_state")
        exchange.assert_not_called()
        query = begin_github(browser, "creator", "sign-up")
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["prompt"], ["select_account"])
        response = finish_github(browser, query, portal="attendee", action="sign-in")
        self.assertEqual(response.url, "/creator")
        creator = User.objects.get(github_id=42)
        self.assertEqual(creator.role, User.Role.CREATOR)
        self.assertTrue(response.cookies["stillpoint_refresh"]["httponly"])
        self.assertIn("code_verifier", exchange.call_args.kwargs["data"])
        self.assertEqual(authenticated(creator).get("/api/creator/sessions/").status_code, 200)
        self.assertEqual(authenticated(creator).post(f"/api/sessions/{self.session.pk}/book/").status_code, 403)
        response = finish_github(browser, begin_github(browser, "creator", "sign-in"))
        self.assertEqual(response.url, "/creator")
        self.assertIn("stillpoint_refresh", response.cookies)

    @override_settings(PUBLIC_ORIGIN="http://testserver", GITHUB_ENABLED=True, GITHUB_CREATOR_IDS=set())
    @patch("marketplace.authentication.requests.get")
    @patch("marketplace.authentication.requests.post")
    def test_attendee_signin_requires_signup_and_preserves_account_role(self, exchange, profile):
        exchange.return_value.json.return_value = {"access_token": "test-provider-token"}
        profile.return_value.json.return_value = {"id": 43, "login": "guest", "name": "Guest"}
        browser = Client()
        response = finish_github(browser, begin_github(browser, "attendee", "sign-in", next="/sessions/123"))
        self.assertEqual(response.url, "/attendee/sign-in?error=account_missing&next=%2Fsessions%2F123")
        self.assertFalse(User.objects.filter(github_id=43).exists())
        self.assertNotIn("stillpoint_refresh", response.cookies)

        response = finish_github(browser, begin_github(browser, "attendee", "sign-up", next="/sessions/123"))
        self.assertEqual(response.url, "/sessions/123")
        attendee = User.objects.get(github_id=43)
        self.assertEqual(attendee.role, User.Role.USER)
        self.assertEqual(authenticated(attendee).get("/api/profile/").data["github_id"], 43)
        self.assertEqual(authenticated(attendee).get("/api/creator/sessions/").status_code, 403)

        for action in ("sign-in", "sign-up"):
            response = finish_github(browser, begin_github(browser, "creator", action))
            self.assertEqual(response.url, f"/creator/{action}?error=account_role_attendee")
            self.assertNotIn("stillpoint_refresh", response.cookies)
        repeat_signup = finish_github(browser, begin_github(browser, "attendee", "sign-up"))
        self.assertEqual(repeat_signup.url, "/attendee/sign-up?error=account_exists")
        self.assertEqual(User.objects.filter(github_id=43).count(), 1)
        attendee.refresh_from_db()
        self.assertEqual(attendee.role, User.Role.USER)
        response = finish_github(browser, begin_github(browser, "attendee", "sign-in"))
        self.assertEqual(response.url, "/dashboard")
        self.assertIn("stillpoint_refresh", response.cookies)

    @override_settings(PUBLIC_ORIGIN="http://testserver", GITHUB_ENABLED=True, GITHUB_CREATOR_IDS={"42"})
    @patch("marketplace.authentication.requests.get")
    @patch("marketplace.authentication.requests.post")
    def test_creator_allowlist_controls_registration_and_explicit_role_changes(self, exchange, profile):
        exchange.return_value.json.return_value = {"access_token": "test-provider-token"}
        profile.return_value.json.return_value = {"id": 43, "login": "guest"}
        browser = Client()
        response = finish_github(browser, begin_github(browser, "creator", "sign-up"))
        self.assertEqual(response.url, "/creator/sign-up?error=creator_not_allowed")
        self.assertFalse(User.objects.filter(github_id=43).exists())

        approved = User.objects.create(github_id=42, username="github-42")
        profile.return_value.json.return_value = {"id": 42, "login": "approved"}
        response = finish_github(browser, begin_github(browser, "creator", "sign-in"))
        self.assertEqual(response.url, "/creator/sign-in?error=account_role_attendee")
        approved.refresh_from_db()
        self.assertEqual(approved.role, User.Role.USER)
        response = finish_github(browser, begin_github(browser, "creator", "sign-up"))
        self.assertEqual(response.url, "/creator")
        approved.refresh_from_db()
        self.assertEqual(approved.role, User.Role.CREATOR)

    @override_settings(PUBLIC_ORIGIN="http://testserver", GITHUB_ENABLED=True, GITHUB_CREATOR_IDS=set())
    @patch("marketplace.authentication.requests.get")
    @patch("marketplace.authentication.requests.post")
    def test_creator_self_registration_when_allowlist_is_empty(self, exchange, profile):
        exchange.return_value.json.return_value = {"access_token": "test-provider-token"}
        profile.return_value.json.return_value = {"id": 44, "login": "newcreator"}
        browser = Client()
        response = finish_github(browser, begin_github(browser, "creator", "sign-up"))
        self.assertEqual(response.url, "/creator")
        self.assertEqual(User.objects.get(github_id=44).role, User.Role.CREATOR)

    @override_settings(PUBLIC_ORIGIN="http://localhost:8080", GITHUB_ENABLED=True)
    def test_oauth_uses_callback_hostname_before_creating_state(self):
        browser = Client(HTTP_HOST="127.0.0.1:8080")
        response = browser.get("/api/auth/github/", {"next": "/sessions/123"})
        target = urlsplit(response.url)
        self.assertEqual(target.netloc, "localhost:8080")
        self.assertEqual(target.path, "/api/auth/github/")
        self.assertEqual(parse_qs(target.query), {
            "next": ["/sessions/123"], "portal": ["attendee"], "action": ["sign-in"],
        })
        self.assertNotIn("github_oauth", browser.session)

    @override_settings(RAZORPAY_ENABLED=True, RAZORPAY_WEBHOOK_SECRET="test-webhook-secret")
    @patch("marketplace.payments.requests.request")
    def test_razorpay_checkout_and_signed_webhook(self, request):
        link = {"id": "plink_Checkout", "short_url": "https://rzp.io/i/example", "currency": "INR", "amount": 1250}

        def create_link(method, url, **kwargs):
            self.assertEqual((method, url), ("POST", "https://api.razorpay.com/v1/payment_links"))
            data = kwargs["json"]
            self.assertEqual((data["amount"], data["currency"]), (1250, "INR"))
            self.assertFalse(data["accept_partial"])
            response = request.return_value
            response.status_code = 200
            response.json.return_value = {**link, "reference_id": data["reference_id"]}
            return response

        request.side_effect = create_link
        self.session.price = Decimal("12.50")
        self.session.save(update_fields=["price"])
        api = authenticated(self.attendee)
        response = api.post(f"/api/sessions/{self.session.pk}/book/")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["checkout_url"], link["short_url"])
        booking = Booking.objects.get(session=self.session)
        self.assertEqual(booking.status, Booking.Status.PENDING)

        event = {
            "event": "payment_link.paid",
            "payload": {"payment_link": {"entity": {**link, "status": "paid", "amount_paid": 1250}}},
        }
        payload = json.dumps(event, separators=(",", ":"))
        signature = hmac.new(b"test-webhook-secret", payload.encode(), hashlib.sha256).hexdigest()
        path = "/api/payments/webhook/"
        self.assertEqual(self.client.post(path, payload, content_type="application/json").status_code, 400)
        for _ in range(2):
            response = self.client.post(path, payload, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=signature)
            self.assertEqual(response.status_code, 200)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CONFIRMED)
        self.assertEqual(booking.checkout_url, "")

    @override_settings(RAZORPAY_ENABLED=True)
    @patch("marketplace.payments.razorpay_request")
    def test_return_checks_owned_checkout_with_razorpay(self, retrieve):
        booking = Booking.objects.create(
            session=self.session, user=self.attendee, amount=Decimal("18.00"),
            status=Booking.Status.PENDING, payment_link_id="plink_Return",
            checkout_url="https://rzp.io/i/example",
        )
        retrieve.return_value = {
            "id": "plink_Return", "status": "paid",
            "currency": "INR", "amount": 1800, "amount_paid": 100,
        }
        path = f"/api/bookings/{booking.pk}/payment-status/"
        other = User.objects.create(username="other-payer")
        self.assertEqual(authenticated(other).post(path).status_code, 404)
        retrieve.assert_not_called()
        api = authenticated(self.attendee)
        self.assertEqual(api.post(path).data["status"], Booking.Status.PENDING)
        retrieve.return_value["amount_paid"] = 1800
        self.assertEqual(api.post(path).data["status"], Booking.Status.CONFIRMED)
        retrieve.assert_called_with("GET", "https://api.razorpay.com/v1/payment_links/plink_Return")


class CapacityRaceTest(TransactionTestCase):
    def test_only_one_attendee_can_take_the_last_seat(self):
        creator = User.objects.create(username="race-creator", role=User.Role.CREATOR)
        users = [User.objects.create(username=f"race-attendee-{i}") for i in range(2)]
        session = create_session(creator)
        barrier = Barrier(2, timeout=5)

        def attempt(user):
            close_old_connections()
            try:
                barrier.wait()
                reserve(user, session.pk)
                return "confirmed"
            except Conflict:
                return "sold out"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(attempt, users), ["confirmed", "sold out"])
        self.assertEqual(session.bookings.count(), 1)
