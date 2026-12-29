from django.urls import path

from . import authentication, payments, storage, views

urlpatterns = [
    path("health/", views.health),
    path("auth/config/", authentication.config),
    path("auth/github/", authentication.github_start),
    path("auth/github/callback/", authentication.github_callback),
    path("auth/refresh/", authentication.refresh),
    path("auth/logout/", authentication.logout),
    path("auth/demo/<str:role>/", authentication.demo_login),
    path("profile/", views.Profile.as_view()),
    path("sessions/", views.Catalog.as_view()),
    path("sessions/<int:pk>/", views.SessionDetail.as_view()),
    path("sessions/<int:pk>/book/", views.book),
    path("bookings/", views.MyBookings.as_view()),
    path("bookings/<int:pk>/checkout/", views.resume_checkout),
    path("bookings/<int:pk>/payment-status/", views.payment_status),
    path("creator/sessions/", views.CreatorSessions.as_view()),
    path("creator/sessions/<int:pk>/", views.CreatorSession.as_view()),
    path("creator/bookings/", views.CreatorBookings.as_view()),
    path("uploads/", views.upload),
    path("media/<path:key>", storage.media),
    path("payments/webhook/", payments.webhook),
]
