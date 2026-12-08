from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass
class BridgeCallResult:
    provider_call_id: str
    status: str  # INITIATED | RINGING | FAILED
    raw_response: Dict[str, Any]


@dataclass
class WebhookCallEvent:
    provider_call_id: str
    direction: str  # OUTBOUND | INBOUND
    from_number: str
    to_number: str
    virtual_number: str
    status: str  # RINGING | CONNECTED | COMPLETED | MISSED | BUSY | FAILED
    duration_sec: int = 0
    recording_bytes: Optional[bytes] = None
    recording_ext: str = "wav"
    external_recording_url: Optional[str] = None


class ITelephonyProvider(ABC):
    """Abstract cloud telephony adapter contract (Exotel / MyOperator / Knowlarity / Ozonetel / Mock)."""

    provider_name: str = "BASE"

    @abstractmethod
    async def initiate_bridge_call(
        self,
        *,
        agent_phone: str,
        lead_phone: str,
        virtual_number: str,
        callback_url: str,
        credentials: Dict[str, Any],
    ) -> BridgeCallResult:
        raise NotImplementedError

    @abstractmethod
    async def hangup_call(
        self, *, provider_call_id: str, credentials: Dict[str, Any]
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def verify_webhook(
        self, *, headers: Dict[str, str], raw_body: bytes, secret: str
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def parse_webhook(self, payload: Dict[str, Any]) -> WebhookCallEvent:
        raise NotImplementedError


class StubCloudProvider(ITelephonyProvider):
    """Base adapter scaffold for Indian cloud telephony providers (Exotel, MyOperator, Knowlarity, Ozonetel)."""

    def __init__(self, provider_name: str) -> None:
        self.provider_name = provider_name

    async def initiate_bridge_call(
        self,
        *,
        agent_phone: str,
        lead_phone: str,
        virtual_number: str,
        callback_url: str,
        credentials: Dict[str, Any],
    ) -> BridgeCallResult:
        raise NotImplementedError(
            f"{self.provider_name} live API credentials required. Switch provider to MOCK in Settings for sandbox testing."
        )

    async def hangup_call(
        self, *, provider_call_id: str, credentials: Dict[str, Any]
    ) -> bool:
        return True

    def verify_webhook(
        self, *, headers: Dict[str, str], raw_body: bytes, secret: str
    ) -> bool:
        sig = headers.get("x-telephony-signature", "")
        return bool(sig and sig == secret)

    def parse_webhook(self, payload: Dict[str, Any]) -> WebhookCallEvent:
        return WebhookCallEvent(
            provider_call_id=str(payload.get("CallSid") or payload.get("call_id") or ""),
            direction=str(payload.get("Direction") or "OUTBOUND").upper(),
            from_number=str(payload.get("From") or ""),
            to_number=str(payload.get("To") or ""),
            virtual_number=str(payload.get("CallerId") or ""),
            status=str(payload.get("Status") or "COMPLETED").upper(),
            duration_sec=int(payload.get("Duration") or 0),
            external_recording_url=payload.get("RecordingUrl"),
        )
