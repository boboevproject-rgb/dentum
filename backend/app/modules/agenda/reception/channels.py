"""Adapters for signed inbound Meta events and Twilio Voice form callbacks.

The caller supplies a clinic's decrypted settings, persists event IDs before
processing and binds each voice callback URL to a single conversation turn.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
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
    audio_ref: str = field(default="", repr=False)
    audio_mime: str = field(default="", repr=False)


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
        # Do not treat media captions as booking instructions.
        media = msg.get("attachments") or msg.get("is_unsupported")
        yield event, sender, _get(msg, "mid"), "" if media else _get(msg, "text")


_MAX_AUDIO = 8 * 1024 * 1024
_WA_MEDIA = re.compile(r"https://lookaside\.fbsbx\.com/whatsapp_business/attachments/?\?[^#\\]+")
_IG_MEDIA = re.compile(
    r"https://(?:lookaside\.fbsbx\.com/ig_messaging_cdn/?\?"
    r"|(?:[a-z0-9-]{1,63}\.)+(?:cdninstagram\.com|fbcdn\.net)/)[^#\\]+"
)
_AUDIO_TYPES = {
    "audio/ogg": "audio/ogg",
    "application/ogg": "audio/ogg",
    "audio/opus": "audio/ogg",
    "audio/mp4": "audio/mp4",
    "audio/m4a": "audio/mp4",
    "audio/x-m4a": "audio/mp4",
    "audio/aac": "audio/mp4",
    "audio/wav": "audio/wav",
    "audio/x-wav": "audio/wav",
    "audio/mpeg": "audio/mpeg",
    "audio/mp3": "audio/mpeg",
    "audio/webm": "audio/webm",
}


def detect_audio_mime(data: bytes) -> str:
    """Check supported container signatures independently of extension or MIME headers."""
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data[4:8] == b"ftyp":
        return "audio/mp4"
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "audio/wav"
    if data.startswith(b"ID3") or (len(data) > 1 and data[0] == 255 and data[1] & 0xE6 == 0xE2):
        return "audio/mpeg"
    if data.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in data[:128]:
        return "audio/webm"
    return ""


def _media_url(channel: str, url: str) -> bool:
    # Restrict the raw authority and path before handing the URL to any HTTP parser.
    allowed = _WA_MEDIA if channel == "whatsapp" else _IG_MEDIA
    return bool(re.fullmatch(r"[!-~]{1,8192}", url) and allowed.fullmatch(url))


def _audio_ref(channel: str, msg: dict) -> tuple[str, str]:
    if channel == "whatsapp" and msg.get("type") == "audio":
        obj = msg.get("audio")
        media_id = _get(obj, "id")
        mime = _get(obj, "mime_type").split(";")[0].strip().lower()
        if _META_ID.fullmatch(media_id) and re.fullmatch(r"[!-~]{0,64}", mime):
            return media_id, mime
    if channel == "instagram":
        obj = msg.get("message")
        if not isinstance(obj, dict) or obj.get("is_unsupported"):
            return "", ""
        attachments = obj.get("attachments")
        if isinstance(attachments, list) and len(attachments) == 1:
            audio = attachments[0]
            if isinstance(audio, dict) and audio.get("type") == "audio":
                url = _get(audio.get("payload"), "url")
                if _media_url(channel, url):
                    return url, ""
    return "", ""


async def _download(
    transport: httpx.AsyncHTTPTransport, url: str, token: str, limit: int
) -> tuple[bytes, str]:
    # Use the transport directly: no redirects, cookie jar, environment proxies
    # or HTTP client INFO logs containing the private signed media URL.
    headers = {"Accept-Encoding": "identity"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    response = await transport.handle_async_request(httpx.Request("GET", url, headers=headers))
    try:
        if (
            response.status_code != 200
            or response.headers.get("content-encoding", "identity") != "identity"
        ):
            raise ChannelError("audio_unavailable")
        if int(response.headers.get("content-length", "0")) > limit:
            raise ChannelError("audio_too_large")
        data = bytearray()
        async for chunk in response.aiter_bytes():
            if len(data) + len(chunk) > limit:
                raise ChannelError("audio_too_large")
            data.extend(chunk)
        if not data:
            raise ChannelError("audio_empty")
        return bytes(data), response.headers.get("content-type", "")
    finally:
        await response.aclose()


async def fetch_audio(
    config: dict, channel: str, audio_ref: str, audio_mime: str = ""
) -> tuple[bytes, str]:
    """Resolve a signed event's reference, then fetch its voice note in memory."""
    if channel not in _PREFIX or not config.get(f"{channel}_enabled"):
        raise ChannelError("channel_disabled")
    try:
        async with asyncio.timeout(12), httpx.AsyncHTTPTransport(trust_env=False) as transport:
            token, url, metadata = "", audio_ref, {}
            if channel == "whatsapp":
                version = _get(config, "meta_version")
                phone_id = _get(config, "wa_phone_id")
                token = _get(config, "wa_token")
                if not (
                    _META_ID.fullmatch(audio_ref)
                    and _META_ID.fullmatch(phone_id)
                    and re.fullmatch(r"v[0-9]{1,3}\.0", version)
                    and re.fullmatch(r"[!-~]+", token)
                ):
                    raise ChannelError("invalid_media")
                endpoint = (
                    f"https://graph.facebook.com/{version}/{audio_ref}?phone_number_id={phone_id}"
                )
                raw, _ = await _download(transport, endpoint, token, 32768)
                metadata = json.loads(raw)
                if not isinstance(metadata, dict) or _get(metadata, "id") != audio_ref:
                    raise ChannelError("invalid_media")
                if int(metadata.get("file_size", 0)) > _MAX_AUDIO:
                    raise ChannelError("audio_too_large")
                url = _get(metadata, "url")
            if not _media_url(channel, url):
                raise ChannelError("invalid_media")
            data, content_type = await _download(transport, url, token, _MAX_AUDIO)
            mime = detect_audio_mime(data)
            if not mime:
                raise ChannelError("unsupported_audio")
            for hint in (audio_mime, _get(metadata, "mime_type"), content_type):
                media_type = hint.split(";")[0].strip().lower()
                if (
                    media_type not in ("", "application/octet-stream")
                    and _AUDIO_TYPES.get(media_type) != mime
                ):
                    raise ChannelError("unsupported_audio")
            digest = _get(metadata, "sha256")
            if digest:
                checksum = hashlib.sha256(data)
                if digest not in (
                    checksum.hexdigest(),
                    base64.b64encode(checksum.digest()).decode(),
                ):
                    raise ChannelError("invalid_media")
            return data, mime
    except (httpx.HTTPError, TimeoutError, ValueError, TypeError, RecursionError, OverflowError):
        raise ChannelError("audio_unavailable") from None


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
            audio_ref, audio_mime = _audio_ref(channel, msg)
            events[event_id] = Incoming(
                channel,
                event_id,
                sender,
                text,
                not (text or audio_ref),
                timestamp,
                audio_ref,
                audio_mime,
            )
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
    return signed_twilio_form(token, url, params, signature)


def signed_twilio_form(token: str, url: str, params: dict[str, str], signature: str) -> bool:
    """Callers must separately bind the signed account and resource to their clinic."""
    if not token or not signature:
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


def voice_xml(
    config: dict,
    action_url: str,
    text: str,
    status: str,
    *,
    playback: str = "",
    record_cleanup: str = "",
) -> str:
    """Generate a TwiML response. The caller and model can only provide text."""
    language = _get(config, "voice_language")
    if language not in _VOICES and language != "tg-TJ":
        language = "ru-RU"
    root = ET.Element("Response")
    parent = root
    tajik = language == "tg-TJ"
    # Twilio has no native Tajik voice or Gather speech model. Never send
    # Tajik text through a Russian voice, or record without a consent step.
    if tajik and not playback:
        text = ""
        status = "handoff"
    if status in ("active", "consent") and not record_cleanup:
        speech = (
            {}
            if tajik or status == "consent"
            else {
                "language": language,
                "speechModel": "phone_call",
                "speechTimeout": "2",
            }
        )
        parent = ET.SubElement(
            root,
            "Gather",
            input="speech dtmf" if speech else "dtmf",
            timeout="6",
            numDigits="1",
            action=action_url,
            actionOnEmptyResult="true",
            method="POST",
            **speech,
        )
    if playback:
        ET.SubElement(parent, "Play").text = playback
    elif text:
        say = ET.SubElement(parent, "Say", language=language, voice=_VOICES[language])
        say.text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", text)
    if tajik and status == "active" and playback and record_cleanup:
        ET.SubElement(
            root,
            "Record",
            action=action_url,
            method="POST",
            playBeep="true",
            maxLength="12",
            timeout="3",
            finishOnKey="0123456789",
            recordingStatusCallback=record_cleanup,
            recordingStatusCallbackMethod="POST",
            recordingStatusCallbackEvent="completed",
        )
    transfer = _get(config, "handoff_number")
    if status == "handoff" and _E164.fullmatch(transfer) and transfer != config.get("voice_number"):
        dial = ET.SubElement(root, "Dial", timeout="25")
        ET.SubElement(dial, "Number").text = transfer
    ET.SubElement(root, "Hangup")
    return ET.tostring(root, encoding="unicode")
