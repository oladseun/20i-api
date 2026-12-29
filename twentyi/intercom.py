"""Zero-dependency, framework-agnostic Intercom REST API bridge for 20i Stack Users."""

from __future__ import annotations

from html.parser import HTMLParser
from typing import Any

from ._http import StdlibHTTPTransport, TransportNetworkError
from .exceptions import IntercomBridgeError
from .models import IntercomTicket

INTERCOM_CONVERSATIONS_URL = "https://api.intercom.io/conversations"


class _HTMLStripper(HTMLParser):
    """Minimal stdlib HTML tag stripper so IntercomBridge has zero external dependencies."""

    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []

    def handle_data(self, data: str) -> None:
        self._chunks.append(data)

    def get_text(self) -> str:
        return "".join(self._chunks).strip()


def strip_html_tags(value: str) -> str:
    parser = _HTMLStripper()
    parser.feed(value or "")
    return parser.get_text()


class IntercomBridge:
    """
    Lightweight client for listing and creating Intercom conversations tied to a
    20i Stack User ID.
    """

    def __init__(
        self,
        access_token: str,
        *,
        app_id: str = "",
        timeout: float = 10.0,
        session: Any | None = None,
    ) -> None:
        self.access_token = (access_token or "").strip()
        self.app_id = (app_id or "").strip()
        self.timeout = timeout
        self._session = session if session is not None else StdlibHTTPTransport()

    @property
    def is_configured(self) -> bool:
        return bool(self.access_token)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def list_user_conversations(
        self, user_id: str | int, *, per_page: int = 20
    ) -> list[IntercomTicket]:
        """Return recent Intercom conversations initiated by or linked to ``user_id``."""
        if not self.is_configured:
            return []

        params = {
            "type": "user",
            "user_id": str(user_id),
            "per_page": per_page,
        }
        try:
            response = self._session.get(
                INTERCOM_CONVERSATIONS_URL,
                headers=self._headers(),
                params=params,
                timeout=self.timeout,
            )
        except (TransportNetworkError, OSError, Exception) as exc:
            if isinstance(exc, IntercomBridgeError):
                raise
            raise IntercomBridgeError(f"Intercom connection error: {exc}") from exc

        if response.status_code != 200:
            raise IntercomBridgeError(
                f"Intercom API returned HTTP {response.status_code}.",
                status_code=response.status_code,
            )

        data: dict[str, Any] = response.json()
        conversations = data.get("conversations", [])
        tickets: list[IntercomTicket] = []

        for conv in conversations:
            if not isinstance(conv, dict):
                continue
            state = conv.get("state", "open")
            if state == "closed":
                status_label = "Resolved"
                status_color = "green"
            else:
                status_label = "Open"
                status_color = "blue"

            source = conv.get("source") or {}
            raw_subject = source.get("subject") or source.get("body") or "No Subject"
            clean_subject = strip_html_tags(str(raw_subject)) or "No Subject"
            if len(clean_subject) > 60:
                clean_subject = f"{clean_subject[:57]}..."

            conv_id = str(conv.get("id", ""))
            link_url = (
                f"https://app.intercom.com/a/inbox/{self.app_id}/inbox/conversation/{conv_id}"
                if self.app_id and conv_id
                else ""
            )

            tickets.append(
                IntercomTicket(
                    id=conv_id,
                    subject=clean_subject,
                    status=status_label,
                    status_color=status_color,
                    created_at=conv.get("created_at"),
                    updated_at=conv.get("updated_at"),
                    link_url=link_url,
                )
            )
        return tickets

    def create_user_conversation(
        self,
        *,
        user_id: str | int,
        subject: str,
        body: str,
        priority: str = "normal",
    ) -> str:
        """
        Create a new Intercom conversation on behalf of ``user_id``.
        Returns the created conversation ID or raises ``IntercomBridgeError``.
        """
        if not self.is_configured:
            raise IntercomBridgeError("Missing INTERCOM_ACCESS_TOKEN.")

        payload = {
            "from": {
                "type": "user",
                "user_id": str(user_id),
            },
            "body": f"[{priority.strip().upper()} PRIORITY] {subject.strip()}\n\n{body.strip()}",
        }

        try:
            response = self._session.post(
                INTERCOM_CONVERSATIONS_URL,
                headers=self._headers(),
                json=payload,
                timeout=self.timeout,
            )
        except (TransportNetworkError, OSError, Exception) as exc:
            if isinstance(exc, IntercomBridgeError):
                raise
            raise IntercomBridgeError(f"Intercom connection error: {exc}") from exc

        if response.status_code != 200:
            raise IntercomBridgeError(
                f"Intercom API error (HTTP {response.status_code}).",
                status_code=response.status_code,
            )

        return str(response.json().get("id", ""))
