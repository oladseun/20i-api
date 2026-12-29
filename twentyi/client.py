"""Typed zero-dependency Python HTTP client for the 20i Reseller Hosting API."""

from __future__ import annotations

from typing import Any

from ._http import StdlibHTTPTransport, TransportNetworkError
from .exceptions import (
    TwentyIAuthError,
    TwentyIError,
    TwentyINotFoundError,
    TwentyIRateLimitError,
    TwentyIUpstreamError,
)
from .models import HostingPackage, ResellerAccount, StackUser
from .security import normalize_bearer_token

DEFAULT_BASE_URL = "https://api.20i.com"


class TwentyIClient:
    """
    Zero-dependency Python client for interacting with 20i Reseller endpoints.

    Uses Python's standard library ``urllib.request`` by default, while also
    accepting any custom ``requests.Session``-compatible object via ``session=...``
    for connection pooling or test mocking.
    """

    def __init__(
        self,
        bearer_token: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 10.0,
        session: Any | None = None,
        auto_encode_raw_key: bool = False,
    ) -> None:
        if not bearer_token or not bearer_token.strip():
            raise TwentyIAuthError("TWENTYI_API_TOKEN is missing or empty.")
        self._token = normalize_bearer_token(
            bearer_token, auto_encode_raw=auto_encode_raw_key
        )
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._session = session if session is not None else StdlibHTTPTransport()

    @property
    def headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "twentyi-python-sdk/0.2.0",
        }

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            response = self._session.request(
                method=method,
                url=url,
                headers=self.headers,
                timeout=self.timeout,
                **kwargs,
            )
        except (TransportNetworkError, OSError, Exception) as exc:
            if isinstance(exc, TwentyIError):
                raise
            raise TwentyIUpstreamError(f"Network error contacting 20i API: {exc}") from exc

        status = response.status_code
        if status in (401, 403):
            raise TwentyIAuthError(
                f"20i API authentication failed (HTTP {status}). Ensure your General API Key is Base64-encoded.",
                status_code=status,
            )
        if status == 404:
            raise TwentyINotFoundError(
                f"20i resource not found at {path} (HTTP 404).",
                status_code=404,
            )
        if status == 429:
            raise TwentyIRateLimitError(
                "20i API rate limit exceeded (HTTP 429).",
                status_code=429,
            )
        if status >= 500:
            raise TwentyIUpstreamError(
                f"20i API upstream error (HTTP {status}).",
                status_code=status,
            )
        if status >= 400:
            raise TwentyIError(
                f"20i API request failed (HTTP {status}).",
                status_code=status,
            )

        try:
            return response.json()
        except ValueError as exc:
            raise TwentyIUpstreamError("20i API returned invalid JSON.") from exc

    def get_resellers(self) -> list[ResellerAccount]:
        """Fetch all reseller accounts visible to the authenticated API key."""
        payload = self._request("GET", "/reseller")
        if isinstance(payload, dict):
            payload = [payload]
        if not isinstance(payload, list):
            return []

        accounts: list[ResellerAccount] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            reseller_id = str(item.get("id", "")).strip()
            if not reseller_id:
                continue
            accounts.append(
                ResellerAccount(
                    id=reseller_id,
                    name=str(item.get("name", "") or "").strip(),
                    raw=item,
                )
            )
        return accounts

    def get_primary_reseller_id(self) -> str:
        """Return the primary reseller ID or raise ``TwentyINotFoundError``."""
        resellers = self.get_resellers()
        if not resellers:
            raise TwentyINotFoundError("No reseller accounts found for this 20i API key.")
        return resellers[0].id

    @staticmethod
    def _parse_stack_user(ref_key: str, data: dict[str, Any]) -> StackUser | None:
        raw_email = str(data.get("email", "") or "").strip()
        raw_name = str(data.get("name", "") or "").strip()
        email = raw_email
        if not email and "@" in raw_name:
            email = raw_name

        explicit_id = str(data.get("id", "") or "").strip()
        if explicit_id:
            user_id = explicit_id
        elif ":" in ref_key:
            user_id = ref_key.split(":", 1)[1].strip()
        else:
            user_id = ref_key.strip()

        if not user_id:
            return None

        first_name = str(data.get("firstName", "") or "").strip()
        last_name = str(data.get("lastName", "") or "").strip()
        person_name = str(data.get("person_name", "") or "").strip()
        if not (first_name or last_name) and person_name:
            parts = person_name.split(" ", 1)
            first_name = parts[0]
            last_name = parts[1] if len(parts) > 1 else ""

        return StackUser(
            id=user_id,
            email=email,
            first_name=first_name,
            last_name=last_name,
            company_name=str(data.get("company_name", "") or "").strip(),
            ref=ref_key,
            raw=data,
        )

    def list_stack_users(self, reseller_id: str | None = None) -> list[StackUser]:
        """
        Retrieve and normalize Stack Users across 20i ``/reseller/{id}/susers`` payload variants.
        """
        resolved_id = reseller_id or self.get_primary_reseller_id()
        raw_data = self._request("GET", f"/reseller/{resolved_id}/susers")

        seen_ids: set[str] = set()
        results: list[StackUser] = []

        if isinstance(raw_data, dict):
            candidate_maps: list[dict[str, Any]] = []
            if isinstance(raw_data.get("contact"), dict) and raw_data["contact"]:
                candidate_maps.append(raw_data["contact"])
            if isinstance(raw_data.get("users"), dict) and raw_data["users"]:
                candidate_maps.append(raw_data["users"])
            if not candidate_maps:
                candidate_maps.append(raw_data)

            for mapping in candidate_maps:
                for ref_key, record in mapping.items():
                    if not isinstance(record, dict):
                        continue
                    parsed = self._parse_stack_user(str(ref_key), record)
                    if parsed and parsed.id not in seen_ids:
                        seen_ids.add(parsed.id)
                        results.append(parsed)

        elif isinstance(raw_data, list):
            for idx, record in enumerate(raw_data):
                if not isinstance(record, dict):
                    continue
                parsed = self._parse_stack_user(str(record.get("id", idx)), record)
                if parsed and parsed.id not in seen_ids:
                    seen_ids.add(parsed.id)
                    results.append(parsed)

        return results

    def find_stack_user_by_email(
        self, email: str, *, reseller_id: str | None = None
    ) -> StackUser | None:
        """Case-insensitive lookup of a 20i Stack User by email address."""
        target = (email or "").strip().lower()
        if not target or "@" not in target:
            return None
        for user in self.list_stack_users(reseller_id=reseller_id):
            if user.email.lower() == target:
                return user
        return None

    def list_packages(self, reseller_id: str | None = None) -> list[HostingPackage]:
        """List hosting packages under the reseller account."""
        resolved_id = reseller_id or self.get_primary_reseller_id()
        payload = self._request("GET", f"/reseller/{resolved_id}/package")
        if not isinstance(payload, list):
            return []

        packages: list[HostingPackage] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            pkg_id = str(item.get("id", "")).strip()
            if not pkg_id:
                continue
            raw_susers = item.get("stackUsers") or []
            susers = tuple(str(u) for u in raw_susers) if isinstance(raw_susers, list) else ()
            packages.append(
                HostingPackage(
                    id=pkg_id,
                    name=str(item.get("name", "") or "").strip(),
                    package_type_name=str(item.get("packageTypeName", "") or "").strip(),
                    stack_users=susers,
                    enabled=bool(item.get("enabled", True)),
                    raw=item,
                )
            )
        return packages
