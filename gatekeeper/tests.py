"""Integration tests for the Django 20i Support Gatekeeper web flow."""

from __future__ import annotations

import re
from unittest.mock import MagicMock, patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from twentyi import StackUser, compute_intercom_user_hash


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    TWENTYI_API_TOKEN="MjBpX3Rlc3Rfa2V5",
    INTERCOM_SECRET_KEY="test_intercom_secret",
    INTERCOM_APP_ID="wksp_test",
    INTERCOM_ACCESS_TOKEN="ic_access_test",
    OTP_DIGITS=6,
    OTP_TTL_SECONDS=600,
    OTP_MAX_ATTEMPTS=3,
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage",
)
class GatekeeperFlowTests(TestCase):
    def _sample_stack_user(self) -> StackUser:
        return StackUser(
            id="88412",
            email="customer@example.com",
            first_name="Chidi",
            last_name="Okafor",
            ref="stack-user:88412",
        )

    @patch("gatekeeper.views._build_twentyi_client")
    @patch("gatekeeper.views.fetch_user_conversations")
    def test_full_login_otp_and_intercom_hmac_dashboard_flow(
        self,
        mock_fetch_convs: MagicMock,
        mock_build_client: MagicMock,
    ) -> None:
        client_instance = MagicMock()
        client_instance.find_stack_user_by_email.return_value = self._sample_stack_user()
        mock_build_client.return_value = client_instance
        mock_fetch_convs.return_value = [
            {
                "id": "conv_1",
                "subject": "Nameserver update",
                "status": "Open",
                "status_color": "blue",
                "created_at": 1700000000,
                "updated_at": 1700000100,
                "link_url": "",
            }
        ]

        # Step 1: POST email to login
        resp = self.client.post(reverse("login"), {"email": "customer@example.com"})
        self.assertRedirects(resp, reverse("verify_otp"))
        self.assertEqual(len(mail.outbox), 1)

        # Extract 6-digit OTP from email body and verify plaintext OTP is NOT stored in session
        match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(match)
        assert match is not None
        otp_code = match.group(1)
        self.assertNotIn(otp_code, str(dict(self.client.session)))

        # Step 2: Submit OTP to verify
        verify_resp = self.client.post(reverse("verify_otp"), {"otp": otp_code})
        self.assertRedirects(verify_resp, reverse("dashboard"))

        # Step 3: Load dashboard and verify Intercom HMAC-SHA256 user_hash
        dash_resp = self.client.get(reverse("dashboard"))
        self.assertEqual(dash_resp.status_code, 200)
        expected_hash = compute_intercom_user_hash("test_intercom_secret", "88412")
        self.assertEqual(dash_resp.context["user_hash"], expected_hash)
        self.assertEqual(dash_resp.context["user_id"], "88412")

    @patch("gatekeeper.views._build_twentyi_client")
    def test_unknown_20i_email_is_rejected_without_sending_mail(
        self, mock_build_client: MagicMock
    ) -> None:
        client_instance = MagicMock()
        client_instance.find_stack_user_by_email.return_value = None
        mock_build_client.return_value = client_instance

        resp = self.client.post(reverse("login"), {"email": "stranger@example.com"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    @patch("gatekeeper.views._build_twentyi_client")
    def test_otp_brute_force_lockout_clears_session_after_max_attempts(
        self, mock_build_client: MagicMock
    ) -> None:
        client_instance = MagicMock()
        client_instance.find_stack_user_by_email.return_value = self._sample_stack_user()
        mock_build_client.return_value = client_instance

        self.client.post(reverse("login"), {"email": "customer@example.com"})

        # Exhaust all 3 allowed attempts with wrong codes
        r1 = self.client.post(reverse("verify_otp"), {"otp": "000000"})
        self.assertEqual(r1.status_code, 200)
        r2 = self.client.post(reverse("verify_otp"), {"otp": "111111"})
        self.assertEqual(r2.status_code, 200)
        r3 = self.client.post(reverse("verify_otp"), {"otp": "222222"})
        self.assertRedirects(r3, reverse("login"))
        self.assertNotIn("otp_challenge", self.client.session)

    def test_unauthenticated_dashboard_and_ticket_creation_redirect_to_login(self) -> None:
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("login"))
        self.assertRedirects(self.client.get(reverse("create_ticket")), reverse("login"))
