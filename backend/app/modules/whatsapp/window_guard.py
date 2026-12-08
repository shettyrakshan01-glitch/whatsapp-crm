from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from fastapi import HTTPException

from app.models.crm import Lead


def compute_24h_window(last_inbound_at: Optional[datetime]) -> Tuple[bool, int]:
    """
    Returns (is_window_open, remaining_seconds).
    Meta Cloud API allows free-form messages only within 24 hours of the donor/lead's
    last inbound WhatsApp message.
    """
    if not last_inbound_at:
        return False, 0
    anchor = (
        last_inbound_at
        if last_inbound_at.tzinfo is not None
        else last_inbound_at.replace(tzinfo=timezone.utc)
    )
    expires_at = anchor + timedelta(hours=24)
    now = datetime.now(timezone.utc)
    diff = int((expires_at - now).total_seconds())
    if diff <= 0:
        return False, 0
    return True, diff


def assert_can_message_lead(lead: Lead, *, is_template: bool, last_inbound_at: Optional[datetime]) -> None:
    if lead.is_blocked:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "WA_LEAD_BLOCKED",
                "message": "Lead is blocked (DND). Unblock before sending WhatsApp messages.",
            },
        )
    if not lead.wa_opt_in:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "WA_OPT_OUT",
                "message": "Lead has opted out of WhatsApp messages.",
            },
        )
    if not is_template:
        is_open, _ = compute_24h_window(last_inbound_at)
        if not is_open:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "WA_WINDOW_EXPIRED",
                    "message": "24-hour customer service window is closed. Send an approved WhatsApp template instead.",
                },
            )
