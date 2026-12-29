"""
Cryptographic helpers for 20i API key encoding, CSPRNG email OTP challenges,
and Intercom Identity Verification (HMAC-SHA256).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from typing import Any

from .models import OTPVerificationResult


def encode_general_api_key(general_api_key: str) -> str:
    """
    Encode a raw 20i General API Key into the Base64 Bearer token format expected
    by ``Authorization: Bearer <token>``.
    """
    cleaned = (general_api_key or "").strip()
    if not cleaned:
        raise ValueError("general_api_key must not be empty")
    return base64.b64encode(cleaned.encode("utf-8")).decode("ascii")


def _looks_like_base64_ascii(token: str) -> bool:
    """
    Heuristic check for whether ``token`` is already a valid Base64-encoded ASCII key.
    20i raw General API keys are alphanumeric hex/random strings (typically 20-32 chars
    without '=' padding), whereas Base64-encoded keys decode cleanly back to printable ASCII.
    """
    if len(token) % 4 != 0:
        return False
    try:
        decoded = base64.b64decode(token.encode("ascii"), validate=True)
        decoded_str = decoded.decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return False
    return bool(decoded_str) and all(32 <= ord(ch) <= 126 for ch in decoded_str)


def normalize_bearer_token(token: str, *, auto_encode_raw: bool = False) -> str:
    """
    Clean a 20i API token string (stripping accidental ``Bearer `` prefixes and whitespace).

    If ``auto_encode_raw=True`` and the supplied value is not valid Base64-encoded ASCII,
    it is automatically Base64-encoded.
    """
    cleaned = (token or "").strip()
    if cleaned.lower().startswith("bearer "):
        cleaned = cleaned[7:].strip()
    if not cleaned:
        raise ValueError("20i API token must not be empty")
    if auto_encode_raw and not _looks_like_base64_ascii(cleaned):
        return encode_general_api_key(cleaned)
    return cleaned


def generate_otp(digits: int = 6) -> str:
    """Generate a zero-padded numeric OTP using Python's OS-backed CSPRNG."""
    if digits < 4 or digits > 10:
        raise ValueError("OTP digits must be between 4 and 10")
    upper = 10**digits
    return f"{secrets.randbelow(upper):0{digits}d}"


def compute_intercom_user_hash(secret_key: str, identifier: str | int) -> str:
    """
    Compute the Intercom Identity Verification ``user_hash`` (HMAC-SHA256 hex digest)
    for a given user identifier.
    """
    if not secret_key:
        raise ValueError("Intercom secret_key must not be empty")
    ident_str = str(identifier).strip()
    if not ident_str:
        raise ValueError("User identifier must not be empty")
    return hmac.new(
        secret_key.encode("utf-8"),
        ident_str.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_intercom_user_hash(
    secret_key: str, identifier: str | int, candidate_hash: str
) -> bool:
    """Verify an Intercom HMAC-SHA256 ``user_hash`` in constant time."""
    if not secret_key or not candidate_hash:
        return False
    expected = compute_intercom_user_hash(secret_key, identifier)
    return hmac.compare_digest(expected, candidate_hash.strip().lower())


@dataclass
class OTPChallenge:
    """
    Session-serializable OTP challenge enforcing cryptographic digest storage,
    TTL expiration, constant-time comparison, and brute-force attempt lockout.

    Instead of storing the plaintext OTP in user session storage, only an
    HMAC-SHA256 digest keyed with a per-challenge random salt is persisted.
    """

    code_digest: str
    salt: str
    expires_at: float
    max_attempts: int = 5
    attempts: int = 0
    digits: int = 6

    @classmethod
    def issue(
        cls,
        *,
        digits: int = 6,
        ttl_seconds: int = 600,
        max_attempts: int = 5,
        now: float | None = None,
    ) -> tuple[str, OTPChallenge]:
        """Issue a fresh `(plaintext_otp, challenge)` pair."""
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        if max_attempts <= 0:
            raise ValueError("max_attempts must be positive")
        current_time = time.time() if now is None else now
        code = generate_otp(digits=digits)
        salt = secrets.token_hex(16)
        digest = hmac.new(
            salt.encode("ascii"), code.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        challenge = cls(
            code_digest=digest,
            salt=salt,
            expires_at=current_time + ttl_seconds,
            max_attempts=max_attempts,
            attempts=0,
            digits=digits,
        )
        return code, challenge

    def to_dict(self) -> dict[str, Any]:
        """Serialize challenge state into a JSON/session-safe dictionary."""
        return {
            "code_digest": self.code_digest,
            "salt": self.salt,
            "expires_at": self.expires_at,
            "max_attempts": self.max_attempts,
            "attempts": self.attempts,
            "digits": self.digits,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> OTPChallenge:
        """Rehydrate an `OTPChallenge` from session storage."""
        return cls(
            code_digest=str(payload["code_digest"]),
            salt=str(payload["salt"]),
            expires_at=float(payload["expires_at"]),
            max_attempts=int(payload.get("max_attempts", 5)),
            attempts=int(payload.get("attempts", 0)),
            digits=int(payload.get("digits", 6)),
        )

    def verify(self, submitted_code: str, *, now: float | None = None) -> OTPVerificationResult:
        """
        Verify ``submitted_code`` in constant time, enforcing TTL and attempt limits.
        """
        current_time = time.time() if now is None else now
        if current_time > self.expires_at:
            return OTPVerificationResult(
                ok=False,
                reason="expired",
                remaining_attempts=0,
                challenge=None,
            )

        if self.attempts >= self.max_attempts:
            return OTPVerificationResult(
                ok=False,
                reason="locked",
                remaining_attempts=0,
                challenge=None,
            )

        cleaned = (submitted_code or "").strip()
        candidate_digest = hmac.new(
            self.salt.encode("ascii"), cleaned.encode("utf-8"), hashlib.sha256
        ).hexdigest()

        if hmac.compare_digest(self.code_digest, candidate_digest):
            return OTPVerificationResult(
                ok=True,
                reason="verified",
                remaining_attempts=self.max_attempts - self.attempts,
                challenge=None,
            )

        self.attempts += 1
        remaining = max(0, self.max_attempts - self.attempts)
        if remaining == 0:
            return OTPVerificationResult(
                ok=False,
                reason="locked",
                remaining_attempts=0,
                challenge=None,
            )
        return OTPVerificationResult(
            ok=False,
            reason="invalid_code",
            remaining_attempts=remaining,
            challenge=self.to_dict(),
        )
