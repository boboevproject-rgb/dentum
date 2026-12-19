"""Adapters for signed inbound Meta events and Twilio Voice form callbacks.

The caller supplies a clinic's decrypted settings, persists event IDs before
processing and binds each voice callback URL to a single conversation turn.
"""

from __future__ import annotations

import asyncio
import base64
import hmac
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

import httpx

_E164 = re.compile(r"\+[1-9][0-9]{6,14}")
_META_ID = re.compile(r"[0-9]{1,32}")
_PREFIX = {"whatsapp": "wa", "instagram": "ig"}
_VOICES = {"ru-RU": "Polly.Tatyana", "en-US": "Polly.Joanna"}


@dataclass(frozen=True, slots=True)
class Incoming:
    channel: str
    event_id: str = field(repr=False)
    sender: str = field(repr=False)
    text: str = field(repr=False)
    unsupported: bool = False
    timestamp: int = 0


class ChannelError(RuntimeError):
    """A safe error code. Never expose the provider's body or access token."""


def verify_meta(config: dict, channel: str, raw: bytes, signature: str) -> bool:
    """Check X-Hub-Signature-256 against the original, unmodified body."""
    prefix = _PREFIX.get(channel)
    if not prefix or not config.get(f"{channel}_enabled") or not signature:
        return False
    secret = config.get(f"{prefix}_app_secret")
    if not secret:
        return False
    expected = "sha256=" + hmac.digest(secret.encode(), raw, "sha256").hex()
    return hmac.compare_digest(expected.encode(), signature.encode())


def _items(value: object) -> Iterator[dict]:
    if isinstance(value, list):
        yield from (item for item in value if isinstance(item, dict))


def _get(obj: object, key: str) -> str:
    value = obj.get(key) if isinstance(obj, dict) else None
    return value if isinstance(value, str) else ""


def _whatsapp(entry: dict, account: str) -> Iterator[tuple[dict, str, str, str]]:
    for change in _items(entry.get("changes")):
        value = change.get("value")
        if change.get("field") != "messages" or not isinstance(value, dict):
            continue
        if _get(value.get("metadata"), "phone_number_id") != account:
            continue
        for msg in _items(value.get("messages")):
            kind = _get(msg, "type")
            if msg.get("is_echo") or kind in ("system", "reaction", "request_welcome"):
                continue
            sender = "+" + _get(msg, "from").removeprefix("+")
            if not _E164.fullmatch(sender):
                continue
            text = _get(msg.get("text"), "body") if kind == "text" else ""
            yield msg, sender, _get(msg, "id"), text


def _instagram(entry: dict, account: str) -> Iterator[tuple[dict, str, str, str]]:
    if _get(entry, "id") != account:
        return
    for event in _items(entry.get("messaging")):
        sender = _get(event.get("sender"), "id")
        if sender == account or not _META_ID.fullmatch(sender):
            continue
        if _get(event.get("recipient"), "id") != account:
            continue
        msg = event.get("message")
        if not isinstance(msg, dict) or msg.get("is_echo") or msg.get("is_deleted"):
            continue
        # Don't process media captions as booking instructions, or fetch files.
        media = msg.get("attachments") or msg.get("is_unsupported")
        yield event, sender, _get(msg, "mid"), "" if media else _get(msg, "text")


def _fresh(timestamp: int) -> bool:
    # Allow small clock differences, but never extend the 24h reply window.
    return -300 <= time.time() - timestamp < 86400


def parse_meta(config: dict, channel: str, payload: dict) -> list[Incoming]:
    """Extract patient messages only. Ignore receipts, echoes and stale events."""
    if not isinstance(payload, dict) or not config.get(f"{channel}_enabled"):
        return []
    if channel == "whatsapp" and payload.get("object") == "whatsapp_business_account":
        account, extract = _get(config, "wa_phone_id"), _whatsapp
    elif channel == "instagram" and payload.get("object") == "instagram":
        account, extract = _get(config, "ig_account_id"), _instagram
    else:
        return []
    if not _META_ID.fullmatch(account):
        return []

    events: dict[str, Incoming] = {}
    for entry in _items(payload.get("entry")):
        for msg, sender, event_id, text in extract(entry, account):
            if not re.fullmatch(r"[!-~]{1,512}", event_id) or event_id in events:
                continue
            # WhatsApp supplies seconds. Instagram usually supplies milliseconds.
            stamp = str(msg.get("timestamp"))
            if not re.fullmatch(r"[0-9]{10}(?:[0-9]{3})?", stamp):
                continue
            timestamp = int(stamp[:10])
            if not _fresh(timestamp):
                continue
            text = text.strip()
            if len(text) > 2000 or re.search(r"[\x00\ud800-\udfff]", text):
                text = ""
            events[event_id] = Incoming(channel, event_id, sender, text, not text, timestamp)
    return sorted(events.values(), key=lambda event: event.timestamp)


async def send_reply(
    config: dict, channel: str, sender: str, text: str, *, timestamp: int | None = None
) -> None:
    """Reply to an inbound sender. Pass the original timestamp for queued replies."""
    if timestamp is not None and not _fresh(timestamp):
        raise ChannelError("reply_window_expired")
    if channel not in _PREFIX or not config.get(f"{channel}_enabled"):
        raise ChannelError("channel_disabled")
    version = _get(config, "meta_version")
    token = _get(config, f"{_PREFIX[channel]}_token")
    if not re.fullmatch(r"v[0-9]{1,3}\.0", version) or not re.fullmatch(r"[!-~]+", token):
        raise ChannelError("channel_not_configured")
    if channel == "whatsapp":
        host, account = "graph.facebook.com", _get(config, "wa_phone_id")
        if not _E164.fullmatch(sender):
            raise ChannelError("invalid_recipient")
        body = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": sender[1:],
            "type": "text",
            "text": {"body": text, "preview_url": False},
        }
    else:
        host, account = "graph.instagram.com", _get(config, "ig_account_id")
        if not _META_ID.fullmatch(sender) or sender == account:
            raise ChannelError("invalid_recipient")
        body = {"recipient": {"id": sender}, "message": {"text": text}}
    if not _META_ID.fullmatch(account) or not text.strip():
        raise ChannelError("invalid_reply")

    # Keep access tokens out of URLs. Never follow redirects with a bearer
    # token or re-send after an ambiguous timeout that might mean delivery.
    try:
        async with (
            asyncio.timeout(10),
            httpx.AsyncClient(timeout=8, follow_redirects=False) as client,
        ):
            response = await client.post(
                f"https://{host}/{version}/{account}/messages",
                headers={"Authorization": f"Bearer {token}"},
                json=body,
            )
    except (httpx.HTTPError, TimeoutError, ValueError):
        raise ChannelError("delivery_unavailable") from None
    if not response.is_success:
        raise ChannelError(f"delivery_http_{response.status_code}")


def verify_voice(config: dict, url: str, params: dict[str, str], signature: str) -> bool:
    """Validate one signed inbound Twilio form against its public callback URL.

    Twilio signs the unmodified query and all form fields sorted by name.
    The endpoint must reject repeated form keys before constructing the dict.
    """
    token = config.get("twilio_auth_token")
    number = _get(config, "voice_number")
    account = _get(config, "twilio_account_sid")
    if (
        not config.get("voice_enabled")
        or not token
        or not signature
        or not account
        or params.get("AccountSid") != account
        or not _E164.fullmatch(number)
        or params.get("To") != number
        or not params.get("CallSid")
        or params.get("Direction", "inbound") != "inbound"
    ):
        return False
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.fragment or parts.username:
        return False
    # HTTPS voice callbacks omit the port in Twilio's signature.
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    canonical = parts._replace(netloc=host).geturl()
    signed = canonical + "".join(key + params[key] for key in sorted(params))
    expected = base64.b64encode(hmac.digest(token.encode(), signed.encode(), "sha1"))
    return hmac.compare_digest(expected, signature.encode())


def voice_xml(config: dict, action_url: str, text: str, status: str) -> str:
    """Generate a TwiML response. The caller and model can only provide text."""
    language = _get(config, "voice_language")
    if language not in _VOICES:
        language = "ru-RU"
    root = ET.Element("Response")
    parent = root
    if status == "active":
        parent = ET.SubElement(
            root,
            "Gather",
            input="speech dtmf",
            language=language,
            speechModel="phone_call",
            speechTimeout="2",
            timeout="6",
            numDigits="1",
            action=action_url,
            actionOnEmptyResult="true",
            method="POST",
        )
    if text:
        say = ET.SubElement(parent, "Say", language=language, voice=_VOICES[language])
        say.text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", text)
    transfer = _get(config, "handoff_number")
    if status == "handoff" and _E164.fullmatch(transfer) and transfer != config.get("voice_number"):
        dial = ET.SubElement(root, "Dial", timeout="25")
        ET.SubElement(dial, "Number").text = transfer
    ET.SubElement(root, "Hangup")
    return ET.tostring(root, encoding="unicode")
