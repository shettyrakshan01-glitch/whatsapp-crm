import re
from typing import Optional, Tuple

_NON_DIGIT_PLUS = re.compile(r"[^\d+]")
_DIGITS_ONLY = re.compile(r"\D")


def normalize_phone(raw: str, default_country_code: str = "+91") -> Tuple[str, str]:
    """
    Normalize a raw phone number into (phone_e164, phone_last10).
    Raises ValueError if the input cannot form a valid 10-15 digit phone number.
    """
    if raw is None:
        raise ValueError("Phone number is required")

    cleaned = _NON_DIGIT_PLUS.sub("", str(raw).strip())
    if not cleaned:
        raise ValueError("Phone number is empty")

    # Strip leading 00 international prefix -> +
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]

    if cleaned.startswith("+"):
        digits = _DIGITS_ONLY.sub("", cleaned[1:])
        if not (10 <= len(digits) <= 15):
            raise ValueError("Phone number must be between 10 and 15 digits")
        e164 = f"+{digits}"
        return e164, digits[-10:]

    digits = _DIGITS_ONLY.sub("", cleaned)
    # Strip leading single 0 (e.g. 09876543210 -> 9876543210)
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]

    if len(digits) == 10:
        cc = default_country_code if default_country_code.startswith("+") else f"+{default_country_code}"
        e164 = f"{cc}{digits}"
        return e164, digits

    if 11 <= len(digits) <= 15:
        return f"+{digits}", digits[-10:]

    raise ValueError("Invalid phone number length")


def get_phone_for_actor(
    phone_e164: Optional[str],
    *,
    actor_role: Optional[str] = None,
    masking_enabled: bool = False,
    purpose: str = "DISPLAY",
) -> Optional[str]:
    """
    SINGLE BACKEND PHONE-NUMBER ACCESS GATEWAY.

    Every API serializer, timeline formatter, exporter, and integration must
    obtain lead/call phone numbers exclusively through this function.
    Masking is disabled right now ('No masking for now'), and can be activated
    across the entire platform by updating this single function.
    """
    if not phone_e164:
        return None

    # Reserved hook for future number masking:
    # if masking_enabled and purpose == "DISPLAY" and actor_role == "AGENT":
    #     return f"{phone_e164[:3]} ******{phone_e164[-4:]}"
    _ = (actor_role, masking_enabled, purpose)
    return phone_e164
