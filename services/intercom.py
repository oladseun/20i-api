"""Django adapter wrapping ``twentyi.IntercomBridge``."""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Any

from django.conf import settings

from twentyi import IntercomBridge, IntercomBridgeError

logger = logging.getLogger(__name__)


def _get_bridge() -> IntercomBridge:
    return IntercomBridge(
        access_token=getattr(settings, "INTERCOM_ACCESS_TOKEN", ""),
        app_id=getattr(settings, "INTERCOM_APP_ID", ""),
    )


def fetch_user_conversations(user_id: str | int) -> list[dict[str, Any]]:
    """
    Fetch recent Intercom conversations for ``user_id`` as template-ready dictionaries.
    """
    bridge = _get_bridge()
    if not bridge.is_configured:
        return []

    try:
        tickets = bridge.list_user_conversations(user_id)
        return [asdict(ticket) for ticket in tickets]
    except IntercomBridgeError as exc:
        logger.warning("Failed to fetch Intercom conversations for user %s: %s", user_id, exc)
        return []


def create_ticket(
    user_id: str | int, email: str, subject: str, body: str, priority: str
) -> tuple[bool, str]:
    """
    Create a new Intercom conversation on behalf of ``user_id``.
    """
    bridge = _get_bridge()
    if not bridge.is_configured:
        return False, "Missing API Token"

    try:
        conversation_id = bridge.create_user_conversation(
            user_id=user_id,
            subject=subject,
            body=body,
            priority=priority,
        )
        return True, conversation_id
    except IntercomBridgeError as exc:
        logger.warning("Failed to create Intercom conversation for user %s: %s", user_id, exc)
        return False, str(exc)
