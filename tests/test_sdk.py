"""Standalone unit tests for the framework-agnostic `twentyi` Python SDK and CLI."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from typing import Any
from unittest.mock import MagicMock

from twentyi import (
    HostingPackage,
    IntercomBridge,
    IntercomBridgeError,
    OTPChallenge,
    TwentyIAuthError,
    TwentyIClient,
    TwentyINotFoundError,
    TwentyIRateLimitError,
    compute_intercom_user_hash,
    encode_general_api_key,
    generate_otp,
    normalize_bearer_token,
    verify_intercom_user_hash,
)
from twentyi.cli import main as cli_main


def _mock_response(status_code: int, payload: Any) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.text = json.dumps(payload)
    return resp


class TestSecurityPrimitives(unittest.TestCase):
    def test_encode_and_normalize_api_key(self) -> None:
        raw_key = "20i_general_api_key_abc123xyz"
        encoded = encode_general_api_key(raw_key)
        self.assertEqual(encoded, "MjBpX2dlbmVyYWxfYXBpX2tleV9hYmMxMjN4eXo=")
        # Auto-encoding raw key produces identical Base64 token
        self.assertEqual(
            normalize_bearer_token(raw_key, auto_encode_raw=True),
            encoded,
        )
        # Already Base64-encoded token is preserved verbatim (idempotent)
        self.assertEqual(
            normalize_bearer_token(f"Bearer {encoded}", auto_encode_raw=True),
            encoded,
        )

    def test_generate_otp_length_and_digits(self) -> None:
        for digits in (4, 6, 8):
            code = generate_otp(digits=digits)
            self.assertEqual(len(code), digits)
            self.assertTrue(code.isdigit())

    def test_otp_challenge_happy_path_and_no_plaintext_stored(self) -> None:
        code, challenge = OTPChallenge.issue(digits=6, ttl_seconds=300, max_attempts=3, now=1000.0)
        serialized = challenge.to_dict()
        self.assertNotIn(code, json.dumps(serialized))

        rehydrated = OTPChallenge.from_dict(serialized)
        res = rehydrated.verify(code, now=1100.0)
        self.assertTrue(res.ok)
        self.assertEqual(res.reason, "verified")

    def test_otp_challenge_lockout_and_expiration(self) -> None:
        code, challenge = OTPChallenge.issue(digits=6, ttl_seconds=60, max_attempts=2, now=1000.0)

        # First wrong attempt leaves 1 attempt remaining
        first = challenge.verify("000000" if code != "000000" else "999999", now=1010.0)
        self.assertFalse(first.ok)
        self.assertEqual(first.reason, "invalid_code")
        self.assertEqual(first.remaining_attempts, 1)

        # Second wrong attempt locks the challenge
        rehydrated = OTPChallenge.from_dict(first.challenge)
        second = rehydrated.verify("000000" if code != "000000" else "999999", now=1020.0)
        self.assertFalse(second.ok)
        self.assertEqual(second.reason, "locked")
        self.assertIsNone(second.challenge)

        # Expired challenge fails even with the right code
        valid_code, short_challenge = OTPChallenge.issue(ttl_seconds=30, now=500.0)
        expired = short_challenge.verify(valid_code, now=531.0)
        self.assertFalse(expired.ok)
        self.assertEqual(expired.reason, "expired")

    def test_intercom_hmac_roundtrip(self) -> None:
        secret = "intercom-identity-secret"
        digest = compute_intercom_user_hash(secret, "984512")
        self.assertEqual(len(digest), 64)
        self.assertTrue(verify_intercom_user_hash(secret, 984512, digest))
        self.assertFalse(verify_intercom_user_hash(secret, "984513", digest))


class TestTwentyIClient(unittest.TestCase):
    def test_stack_user_normalization_across_contact_and_users_maps(self) -> None:
        session = MagicMock()
        session.request.side_effect = [
            _mock_response(200, [{"id": "res-42", "name": "Acme Hosting"}]),
            _mock_response(
                200,
                {
                    "contact": {
                        "stack-user:101": {
                            "email": "Ada@Example.com",
                            "firstName": "Ada",
                            "lastName": "Lovelace",
                            "company_name": "Analytical Engines Ltd",
                        }
                    },
                    "users": {
                        "stack-user:202": {
                            "name": "grace@hopper.dev",
                            "person_name": "Grace Hopper",
                        }
                    },
                },
            ),
        ]

        client = TwentyIClient("raw_api_key_value", session=session, auto_encode_raw_key=True)
        users = client.list_stack_users()
        self.assertEqual(len(users), 2)
        self.assertEqual(users[0].id, "101")
        self.assertEqual(users[0].full_name, "Ada Lovelace")
        self.assertEqual(users[1].id, "202")
        self.assertEqual(users[1].email, "grace@hopper.dev")
        self.assertEqual(users[1].full_name, "Grace Hopper")

    def test_find_stack_user_by_email_case_insensitive(self) -> None:
        session = MagicMock()
        session.request.return_value = _mock_response(
            200,
            {
                "contact": {
                    "stack-user:777": {
                        "email": "client@domain.ng",
                        "person_name": "Tunde Bakare",
                    }
                }
            },
        )
        client = TwentyIClient("MjBpX2tleQ==", session=session)
        found = client.find_stack_user_by_email("CLIENT@domain.ng", reseller_id="res-1")
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(found.id, "777")
        self.assertEqual(found.full_name, "Tunde Bakare")

    def test_list_packages_and_error_mapping(self) -> None:
        session = MagicMock()
        session.request.side_effect = [
            _mock_response(
                200,
                [
                    {
                        "id": 5501,
                        "name": "client-site.com",
                        "packageTypeName": "WordPress Unlimited",
                        "stackUsers": ["stack-user:777"],
                        "enabled": True,
                    }
                ],
            ),
            _mock_response(401, {"error": "Unauthorized"}),
            _mock_response(404, {"error": "Not found"}),
            _mock_response(429, {"error": "Too many requests"}),
        ]

        client = TwentyIClient("MjBpX2tleQ==", session=session)
        packages = client.list_packages(reseller_id="res-1")
        self.assertEqual(
            packages,
            [
                HostingPackage(
                    id="5501",
                    name="client-site.com",
                    package_type_name="WordPress Unlimited",
                    stack_users=("stack-user:777",),
                    enabled=True,
                    raw=packages[0].raw,
                )
            ],
        )

        with self.assertRaises(TwentyIAuthError):
            client.get_resellers()
        with self.assertRaises(TwentyINotFoundError):
            client.get_resellers()
        with self.assertRaises(TwentyIRateLimitError):
            client.get_resellers()


class TestIntercomBridgeAndCLI(unittest.TestCase):
    def test_intercom_bridge_strips_html_and_creates_ticket(self) -> None:
        session = MagicMock()
        session.get.return_value = _mock_response(
            200,
            {
                "conversations": [
                    {
                        "id": "conv_91",
                        "state": "closed",
                        "created_at": 1700000000,
                        "updated_at": 1700000500,
                        "source": {"body": "<p>DNS propagation issue on <b>primary</b> domain</p>"},
                    }
                ]
            },
        )
        session.post.return_value = _mock_response(200, {"id": "conv_92"})

        bridge = IntercomBridge("ic_tok", app_id="app123", session=session)
        tickets = bridge.list_user_conversations("777")
        self.assertEqual(len(tickets), 1)
        self.assertEqual(tickets[0].status, "Resolved")
        self.assertEqual(tickets[0].subject, "DNS propagation issue on primary domain")

        created_id = bridge.create_user_conversation(
            user_id="777",
            subject="SSL Renewal",
            body="Let's Encrypt certificate stuck pending.",
            priority="high",
        )
        self.assertEqual(created_id, "conv_92")

        session.post.return_value = _mock_response(500, {"error": "server_error"})
        with self.assertRaises(IntercomBridgeError):
            bridge.create_user_conversation(user_id="777", subject="Test", body="Body")

    def test_cli_encode_key_and_intercom_hmac(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["encode-key", "raw-20i-secret"])
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue().strip(), encode_general_api_key("raw-20i-secret"))

        hmac_buf = io.StringIO()
        with redirect_stdout(hmac_buf):
            rc2 = cli_main(["intercom-hmac", "--user-id", "777", "--secret", "topsecret"])
        self.assertEqual(rc2, 0)
        self.assertEqual(
            hmac_buf.getvalue().strip(),
            compute_intercom_user_hash("topsecret", "777"),
        )


if __name__ == "__main__":
    unittest.main()
