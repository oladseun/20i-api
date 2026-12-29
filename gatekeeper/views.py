"""
Django views powering the 20i Reseller Support Gatekeeper reference web app.

Uses the ``twentyi`` Python SDK for 20i Stack User resolution, salted HMAC OTP
challenges (with TTL expiration and brute-force lockout), and Intercom Identity
Verification (HMAC-SHA256).
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.shortcuts import redirect, render

from services.intercom import create_ticket, fetch_user_conversations
from twentyi import (
    OTPChallenge,
    TwentyIAuthError,
    TwentyIClient,
    TwentyIError,
    compute_intercom_user_hash,
)

from .forms import TicketForm

logger = logging.getLogger(__name__)

SESSION_OTP_KEY = "otp_challenge"


def _build_twentyi_client() -> TwentyIClient:
    return TwentyIClient(
        settings.TWENTYI_API_TOKEN,
        base_url=getattr(settings, "TWENTYI_API_BASE_URL", "https://api.20i.com"),
        auto_encode_raw_key=getattr(settings, "TWENTYI_AUTO_ENCODE_KEY", True),
    )


def _clear_pending_otp_session(request) -> None:
    for key in (SESSION_OTP_KEY, "user_email", "user_id", "user_name"):
        request.session.pop(key, None)
    request.session.modified = True


def login_view(request):
    """
    Step 1: Email verification against 20i Stack Users and OTP challenge issuance.
    """
    if request.method == "POST":
        email = request.POST.get("email", "").strip()
        if not email:
            messages.error(request, "Please enter an email address.")
            return render(request, "gatekeeper/login.html")

        try:
            client = _build_twentyi_client()
            stack_user = client.find_stack_user_by_email(email)
        except TwentyIAuthError as exc:
            logger.error("20i authentication misconfiguration: %s", exc)
            messages.error(
                request,
                "Authentication service configuration error. Please contact support.",
            )
            return render(request, "gatekeeper/login.html")
        except TwentyIError as exc:
            logger.warning("20i upstream error during login lookup: %s", exc)
            messages.error(
                request,
                "Error connecting to authentication service. Please try again shortly.",
            )
            return render(request, "gatekeeper/login.html")

        if not stack_user:
            messages.error(request, "No account found with this email address.")
            return render(request, "gatekeeper/login.html")

        digits = getattr(settings, "OTP_DIGITS", 6)
        ttl_seconds = getattr(settings, "OTP_TTL_SECONDS", 600)
        max_attempts = getattr(settings, "OTP_MAX_ATTEMPTS", 5)

        otp_code, challenge = OTPChallenge.issue(
            digits=digits,
            ttl_seconds=ttl_seconds,
            max_attempts=max_attempts,
        )

        request.session[SESSION_OTP_KEY] = challenge.to_dict()
        request.session["user_email"] = stack_user.email
        request.session["user_id"] = stack_user.id
        request.session["user_name"] = stack_user.full_name
        request.session.modified = True

        ttl_minutes = max(1, ttl_seconds // 60)
        try:
            send_mail(
                subject="Your Support Gatekeeper Login Code",
                message=(
                    f"Your verification code is: {otp_code}\n\n"
                    f"This code expires in {ttl_minutes} minutes."
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[stack_user.email],
                fail_silently=False,
            )
            messages.success(
                request, f"A verification code has been sent to {stack_user.email}"
            )
        except Exception as exc:
            logger.error("SMTP delivery failed for %s: %s", stack_user.email, type(exc).__name__)
            _clear_pending_otp_session(request)
            messages.error(
                request,
                "Unable to deliver verification email right now. Please try again later.",
            )
            return render(request, "gatekeeper/login.html")

        return redirect("verify_otp")

    return render(request, "gatekeeper/login.html")


def verify_otp_view(request):
    """
    Step 2: Constant-time OTP verification with TTL expiration and attempt lockout.
    """
    raw_challenge = request.session.get(SESSION_OTP_KEY)
    if not raw_challenge or not isinstance(raw_challenge, dict):
        messages.error(request, "Session expired. Please login again.")
        return redirect("login")

    if request.method == "POST":
        entered_otp = request.POST.get("otp", "").strip()
        if not entered_otp:
            messages.error(request, "Please enter the verification code.")
            return render(request, "gatekeeper/verify_otp.html")

        challenge = OTPChallenge.from_dict(raw_challenge)
        result = challenge.verify(entered_otp)

        if result.ok:
            user_id = request.session.get("user_id")
            email = request.session.get("user_email", "")
            name = request.session.get("user_name", "")

            name_parts = name.split(" ", 1)
            first_name = name_parts[0]
            last_name = name_parts[1] if len(name_parts) > 1 else ""

            user, _ = User.objects.get_or_create(username=str(user_id))
            user.email = email
            user.first_name = first_name
            user.last_name = last_name
            user.save()

            login(request, user)
            request.session.pop(SESSION_OTP_KEY, None)
            messages.success(request, "Verification successful! Welcome to your dashboard.")
            return redirect("dashboard")

        if result.reason == "expired":
            _clear_pending_otp_session(request)
            messages.error(request, "Verification code expired. Please request a new code.")
            return redirect("login")

        if result.reason == "locked":
            _clear_pending_otp_session(request)
            messages.error(
                request,
                "Too many invalid attempts. Please start a new login request.",
            )
            return redirect("login")

        request.session[SESSION_OTP_KEY] = result.challenge
        request.session.modified = True
        messages.error(
            request,
            f"Invalid verification code ({result.remaining_attempts} attempts remaining).",
        )
        return render(request, "gatekeeper/verify_otp.html")

    return render(request, "gatekeeper/verify_otp.html")


def dashboard_view(request):
    """
    Step 3: Protected support dashboard with Intercom Identity Verification HMAC-SHA256.
    """
    if not request.user.is_authenticated:
        messages.error(request, "Please login to access the dashboard.")
        return redirect("login")

    user = request.user
    user_id = user.username
    user_email = user.email
    user_name = user.get_full_name() or (user.email.split("@")[0] if user.email else user_id)

    user_hash = ""
    if settings.INTERCOM_SECRET_KEY:
        user_hash = compute_intercom_user_hash(settings.INTERCOM_SECRET_KEY, user_id)

    tickets = fetch_user_conversations(user_id)

    context = {
        "user_id": user_id,
        "user_email": user_email,
        "user_name": user_name,
        "user_hash": user_hash,
        "intercom_app_id": settings.INTERCOM_APP_ID,
        "tickets": tickets,
    }
    return render(request, "gatekeeper/dashboard.html", context)


def logout_view(request):
    """Clear authenticated Django session and return to login."""
    logout(request)
    messages.success(request, "You have been logged out successfully.")
    return redirect("login")


def create_ticket_view(request):
    """
    Step 4: Submit a new support conversation to Intercom for the authenticated 20i user.
    """
    if not request.user.is_authenticated:
        messages.error(request, "Please login to create a ticket.")
        return redirect("login")

    if request.method == "POST":
        form = TicketForm(request.POST)
        if form.is_valid():
            user = request.user
            success, result = create_ticket(
                user_id=user.username,
                email=user.email,
                subject=form.cleaned_data["subject"],
                body=form.cleaned_data["message"],
                priority=form.cleaned_data["priority"],
            )
            if success:
                messages.success(
                    request, "Ticket created successfully! Support will respond shortly."
                )
                return redirect("dashboard")
            messages.error(request, f"Failed to create ticket: {result}")
    else:
        form = TicketForm()

    context = {
        "form": form,
        "user_name": request.user.get_full_name() or request.user.email,
    }
    return render(request, "gatekeeper/create_ticket.html", context)
