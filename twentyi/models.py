"""Immutable data models returned by the twentyi SDK."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ResellerAccount:
    """Represents a 20i reseller account."""

    id: str
    name: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class StackUser:
    """Normalized representation of a 20i Stack User across API payload variants."""

    id: str
    email: str
    first_name: str = ""
    last_name: str = ""
    company_name: str = ""
    ref: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def full_name(self) -> str:
        joined = f"{self.first_name} {self.last_name}".strip()
        if joined:
            return joined
        if self.company_name:
            return self.company_name
        return self.email.split("@", 1)[0] if "@" in self.email else self.id


@dataclass(frozen=True)
class HostingPackage:
    """Summary of a 20i hosting package under a reseller account."""

    id: str
    name: str
    package_type_name: str = ""
    stack_users: tuple[str, ...] = ()
    enabled: bool = True
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class IntercomTicket:
    """Normalized Intercom conversation summary suitable for UI templates or JSON APIs."""

    id: str
    subject: str
    status: str
    status_color: str
    created_at: int | None = None
    updated_at: int | None = None
    link_url: str = ""


@dataclass(frozen=True)
class OTPVerificationResult:
    """Outcome of verifying an OTP submission against an OTPChallenge."""

    ok: bool
    reason: str
    remaining_attempts: int
    challenge: dict[str, Any] | None = None
