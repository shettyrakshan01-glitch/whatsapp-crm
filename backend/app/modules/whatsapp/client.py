import re
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import httpx

_PLACEHOLDER_RE = re.compile(r"\{\{(\d+)\}\}")


def render_template_body(body_text: str, variables: List[str]) -> str:
    def _sub(match: re.Match) -> str:
        idx = int(match.group(1)) - 1
        if 0 <= idx < len(variables):
            return str(variables[idx])
        return match.group(0)

    return _PLACEHOLDER_RE.sub(_sub, body_text)


def extract_placeholder_count(body_text: str) -> int:
    nums = [int(m.group(1)) for m in _PLACEHOLDER_RE.finditer(body_text)]
    return max(nums) if nums else 0


@dataclass
class WaSendResult:
    ok: bool
    wamid: Optional[str]
    status: str  # SENT | DELIVERED | FAILED
    failure_reason: Optional[str] = None


class WhatsAppCloudClient:
    """Supports both built-in MOCK sandbox and live Meta WhatsApp Business Cloud API v21.0."""

    GRAPH_BASE = "https://graph.facebook.com/v21.0"

    async def test_connection(
        self,
        *,
        provider_mode: str,
        phone_number_id: str,
        waba_id: str,
        access_token: str,
    ) -> Dict[str, Any]:
        if provider_mode == "MOCK":
            return {
                "connected": True,
                "mode": "MOCK",
                "display_phone": "+918045678900",
                "verified_name": "PulseDesk Mock Business",
            }
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.get(
                f"{self.GRAPH_BASE}/{phone_number_id}",
                params={"fields": "display_phone_number,verified_name"},
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if res.status_code != 200:
                return {"connected": False, "error": res.text}
            data = res.json()
            return {
                "connected": True,
                "mode": "META",
                "display_phone": data.get("display_phone_number"),
                "verified_name": data.get("verified_name"),
                "waba_id": waba_id,
            }

    async def send_template(
        self,
        *,
        provider_mode: str,
        phone_number_id: str,
        access_token: str,
        to_phone_e164: str,
        template_name: str,
        language: str,
        variables: List[str],
    ) -> WaSendResult:
        if provider_mode == "MOCK":
            return WaSendResult(
                ok=True,
                wamid=f"wamid.mock.{uuid.uuid4().hex[:16]}",
                status="DELIVERED",
            )

        components = []
        if variables:
            components.append(
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": str(v)} for v in variables],
                }
            )
        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone_e164.lstrip("+"),
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language},
                "components": components,
            },
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.post(
                f"{self.GRAPH_BASE}/{phone_number_id}/messages",
                json=payload,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if res.status_code >= 400:
                return WaSendResult(
                    ok=False, wamid=None, status="FAILED", failure_reason=res.text[:250]
                )
            data = res.json()
            wamid = (data.get("messages") or [{}])[0].get("id")
            return WaSendResult(ok=True, wamid=wamid, status="SENT")

    async def send_freeform(
        self,
        *,
        provider_mode: str,
        phone_number_id: str,
        access_token: str,
        to_phone_e164: str,
        msg_type: str,  # TEXT | IMAGE | PDF | VIDEO
        text: Optional[str] = None,
        media_url: Optional[str] = None,
        filename: Optional[str] = None,
    ) -> WaSendResult:
        if provider_mode == "MOCK":
            return WaSendResult(
                ok=True,
                wamid=f"wamid.mock.{uuid.uuid4().hex[:16]}",
                status="DELIVERED",
            )

        payload: Dict[str, Any] = {
            "messaging_product": "whatsapp",
            "to": to_phone_e164.lstrip("+"),
        }
        if msg_type == "TEXT":
            payload["type"] = "text"
            payload["text"] = {"body": text or ""}
        elif msg_type == "IMAGE":
            payload["type"] = "image"
            payload["image"] = {"link": media_url, "caption": text or ""}
        elif msg_type == "PDF":
            payload["type"] = "document"
            payload["document"] = {
                "link": media_url,
                "filename": filename or "document.pdf",
                "caption": text or "",
            }
        elif msg_type == "VIDEO":
            payload["type"] = "video"
            payload["video"] = {"link": media_url, "caption": text or ""}

        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.post(
                f"{self.GRAPH_BASE}/{phone_number_id}/messages",
                json=payload,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if res.status_code >= 400:
                return WaSendResult(
                    ok=False, wamid=None, status="FAILED", failure_reason=res.text[:250]
                )
            data = res.json()
            wamid = (data.get("messages") or [{}])[0].get("id")
            return WaSendResult(ok=True, wamid=wamid, status="SENT")

    async def sync_templates(
        self, *, provider_mode: str, waba_id: str, access_token: str
    ) -> List[Dict[str, Any]]:
        if provider_mode == "MOCK":
            return [
                {
                    "meta_template_id": "mock_tpl_1",
                    "name": "welcome_donor_utility",
                    "language": "en",
                    "category": "UTILITY",
                    "status": "APPROVED",
                    "body_text": "Hello {{1}}, thank you for connecting with {{2}}. Reply anytime if you have questions!",
                    "buttons": [{"type": "QUICK_REPLY", "text": "Send Brochure"}],
                },
                {
                    "meta_template_id": "mock_tpl_2",
                    "name": "payment_reminder_utility",
                    "language": "en",
                    "category": "UTILITY",
                    "status": "APPROVED",
                    "body_text": "Hi {{1}}, your contribution/plan of INR {{2}} is scheduled for {{3}}. Tap below for payment details.",
                    "buttons": [{"type": "QUICK_REPLY", "text": "Request Payment Link"}],
                },
                {
                    "meta_template_id": "mock_tpl_3",
                    "name": "festival_appeal_marketing",
                    "language": "en",
                    "category": "MARKETING",
                    "status": "APPROVED",
                    "body_text": "Namaste {{1}}! Join our {{2}} initiative and make an impact today.",
                    "buttons": [{"type": "QUICK_REPLY", "text": "Interested"}],
                },
                {
                    "meta_template_id": "mock_tpl_4",
                    "name": "otp_verify_auth",
                    "language": "en",
                    "category": "AUTHENTICATION",
                    "status": "PENDING",
                    "body_text": "Your verification code is {{1}}. Valid for 10 minutes.",
                    "buttons": [],
                },
            ]

        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.get(
                f"{self.GRAPH_BASE}/{waba_id}/message_templates",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            res.raise_for_status()
            out = []
            for item in res.json().get("data", []):
                body_comp = next(
                    (c for c in item.get("components", []) if c.get("type") == "BODY"),
                    {},
                )
                out.append(
                    {
                        "meta_template_id": item.get("id"),
                        "name": item.get("name"),
                        "language": item.get("language", "en"),
                        "category": item.get("category", "UTILITY"),
                        "status": item.get("status", "PENDING"),
                        "body_text": body_comp.get("text", ""),
                        "buttons": [],
                    }
                )
            return out


wa_client = WhatsAppCloudClient()
