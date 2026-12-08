import hashlib
import hmac
import io
import math
import struct
import uuid
import wave
from typing import Any, Dict

from app.modules.telephony.interface import (
    BridgeCallResult,
    ITelephonyProvider,
    StubCloudProvider,
    WebhookCallEvent,
)


def generate_mock_wav_bytes(duration_sec: float = 2.5, freq_hz: float = 440.0) -> bytes:
    """Generate a lightweight playable PCM WAV tone representing a recorded call."""
    sample_rate = 8000
    num_samples = int(sample_rate * max(0.5, min(duration_sec, 4.0)))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(num_samples):
            # Pleasant two-tone cadence
            f = freq_hz if (i // 4000) % 2 == 0 else freq_hz * 1.25
            val = int(7000 * math.sin(2.0 * math.pi * f * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class MockTelephonyProvider(ITelephonyProvider):
    provider_name = "MOCK"

    async def initiate_bridge_call(
        self,
        *,
        agent_phone: str,
        lead_phone: str,
        virtual_number: str,
        callback_url: str,
        credentials: Dict[str, Any],
    ) -> BridgeCallResult:
        call_sid = f"mock_call_{uuid.uuid4().hex[:14]}"
        return BridgeCallResult(
            provider_call_id=call_sid,
            status="RINGING",
            raw_response={
                "provider": "MOCK",
                "call_sid": call_sid,
                "agent_leg": agent_phone,
                "lead_leg": lead_phone,
                "virtual_number": virtual_number,
                "callback_url": callback_url,
            },
        )

    async def hangup_call(
        self, *, provider_call_id: str, credentials: Dict[str, Any]
    ) -> bool:
        return True

    def verify_webhook(
        self, *, headers: Dict[str, str], raw_body: bytes, secret: str
    ) -> bool:
        sig = headers.get("x-mock-signature") or headers.get("x-telephony-signature")
        if not sig:
            return True  # Mock sandbox allows local simulator calls without HMAC if omitted
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected) or sig == secret

    def parse_webhook(self, payload: Dict[str, Any]) -> WebhookCallEvent:
        status = str(payload.get("status", "COMPLETED")).upper()
        duration = int(payload.get("duration_sec", 0))
        rec_bytes = (
            generate_mock_wav_bytes(duration_sec=2.5)
            if status == "COMPLETED" and duration > 0
            else None
        )
        return WebhookCallEvent(
            provider_call_id=str(payload.get("provider_call_id", "")),
            direction=str(payload.get("direction", "OUTBOUND")).upper(),
            from_number=str(payload.get("from_number", "")),
            to_number=str(payload.get("to_number", "")),
            virtual_number=str(payload.get("virtual_number", "")),
            status=status,
            duration_sec=duration,
            recording_bytes=rec_bytes,
            recording_ext="wav",
        )


def get_telephony_provider(provider_name: str) -> ITelephonyProvider:
    name = (provider_name or "MOCK").upper()
    if name == "MOCK":
        return MockTelephonyProvider()
    if name in ("EXOTEL", "MYOPERATOR", "KNOWLARITY", "OZONETEL"):
        return StubCloudProvider(name)
    return MockTelephonyProvider()
