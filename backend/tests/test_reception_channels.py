"""Provider contracts tested with synthetic events and intercepted HTTP only."""

import base64
import hashlib
import hmac
import json
import time
from xml.etree import ElementTree as ET

import httpx
import pytest

from app.modules.agenda.reception.channels import (
    ChannelError,
    fetch_audio,
    parse_meta,
    send_reply,
    verify_meta,
    verify_voice,
    voice_xml,
)

CONFIG = {
    "whatsapp_enabled": True,
    "wa_phone_id": "101",
    "wa_token": "wa-token",
    "wa_app_secret": "wa-secret",
    "instagram_enabled": True,
    "ig_account_id": "102",
    "ig_token": "ig-token",
    "ig_app_secret": "ig-secret",
    "meta_version": "v24.0",
    "voice_enabled": True,
    "twilio_account_sid": "AC" + "1" * 32,
    "twilio_auth_token": "test-token",
    "voice_number": "+12025550101",
    "handoff_number": "+12025550102",
}
IG_URL = "https://lookaside.fbsbx.com/ig_messaging_cdn/?asset_id=123&signature=example"
WA_URL = "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=606&hash=example"
VOICE_URL = "https://example.org/voice?turn=2&test=%2B"


def test_meta_authenticates_raw_body_for_the_correct_channel():
    body = '{"test": "Запись"}'.encode()
    sig = "sha256=" + hmac.new(b"wa-secret", body, hashlib.sha256).hexdigest()
    assert verify_meta(CONFIG, "whatsapp", body, sig)
    assert not verify_meta(CONFIG, "instagram", body, sig)
    assert not verify_meta(CONFIG, "whatsapp", body + b" ", sig)
    assert not verify_meta(CONFIG, "whatsapp", body, "invalid")
    assert not verify_meta({**CONFIG, "wa_app_secret": ""}, "whatsapp", body, sig)
    assert not verify_meta({**CONFIG, "whatsapp_enabled": False}, "whatsapp", body, sig)


def test_whatsapp_scopes_batches_to_own_number_and_deduplicates():
    now = int(time.time())
    msg = {
        "id": "wamid.1",
        "timestamp": str(now),
        "from": "12025550103",
        "type": "text",
        "text": {"body": "  Здравствуйте  "},
    }
    messages = [
        msg,
        msg,
        None,
        {**msg, "id": "expired", "timestamp": str(now - 86401)},
        {**msg, "id": "future", "timestamp": str(now + 500)},
        {**msg, "id": "missing", "timestamp": None},
        {**msg, "id": "bad", "from": "invalid"},
        {**msg, "id": "react", "type": "reaction"},
        {**msg, "id": "echo", "is_echo": True},
        {**msg, "id": "wamid.2", "type": "audio"},
    ]
    value = {"metadata": {"phone_number_id": "101"}, "messages": messages}
    changes = [
        {"field": "messages", "value": {"statuses": [{"status": "read"}]}},
        {"field": "messages", "value": {**value, "metadata": {"phone_number_id": "202"}}},
        {"field": "messages", "value": value},
    ]
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": changes}]}
    events = parse_meta(CONFIG, "whatsapp", payload)
    assert [e.event_id for e in events] == ["wamid.1", "wamid.2"]
    assert events[0].sender == "+12025550103" and events[0].timestamp == now
    assert events[0].text == "Здравствуйте" and not events[0].unsupported
    assert events[1].unsupported and not events[1].text
    assert events[0].sender not in repr(events) and events[0].text not in repr(events)
    assert not parse_meta(CONFIG, "instagram", payload)
    assert not parse_meta({**CONFIG, "wa_phone_id": "303"}, "whatsapp", payload)


def test_instagram_filters_echoes_receipts_and_cross_account_messages():
    now = int(time.time())
    item = {
        "timestamp": now * 1000,
        "sender": {"id": "303"},
        "recipient": {"id": "102"},
        "message": {"mid": "m1", "text": "Hello"},
    }
    items = [
        {**item, "message": {"mid": "echo", "is_echo": True}},
        {**item, "message": {"mid": "deleted", "is_deleted": True}},
        {**item, "sender": {"id": "102"}, "message": {"mid": "self"}},
        {**item, "recipient": {"id": "101"}, "message": {"mid": "other"}},
        {"delivery": {"mids": ["m1"]}},
        item,
        {**item, "message": {"mid": "m2", "attachments": [{"type": "image"}]}},
    ]
    payload = {"object": "instagram", "entry": [{"id": "102", "messaging": items}]}
    events = parse_meta(CONFIG, "instagram", payload)
    assert [e.event_id for e in events] == ["m1", "m2"]
    assert events[0].sender == "303" and events[0].timestamp == now
    assert events[0].text == "Hello"
    assert events[1].unsupported
    assert not parse_meta({**CONFIG, "instagram_enabled": False}, "instagram", payload)
    assert not parse_meta({**CONFIG, "ig_account_id": "900"}, "instagram", payload)


async def test_replies_are_sent_only_to_the_matching_graph_endpoint(monkeypatch):
    requests = []

    async def capture(client, request, **kwargs):
        requests.append(request)
        return httpx.Response(200, json={"message_id": "example"}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", capture)
    timestamp = int(time.time())
    await send_reply(CONFIG, "whatsapp", "+12025550103", "Hi", timestamp=timestamp)
    await send_reply(CONFIG, "instagram", "303", "Привет", timestamp=timestamp)
    with pytest.raises(ChannelError, match="expired"):
        await send_reply(CONFIG, "instagram", "303", "Hi", timestamp=timestamp - 86400)
    with pytest.raises(ChannelError):
        await send_reply({**CONFIG, "instagram_enabled": False}, "instagram", "303", "Hi")
    with pytest.raises(ChannelError):
        await send_reply({**CONFIG, "wa_phone_id": "../"}, "whatsapp", "+12025550103", "Hi")
    wa, ig = requests
    assert str(wa.url) == "https://graph.facebook.com/v24.0/101/messages"
    assert wa.headers["authorization"] == "Bearer wa-token"
    assert json.loads(wa.content) == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "type": "text",
        "to": "12025550103",
        "text": {"body": "Hi", "preview_url": False},
    }
    assert str(ig.url) == "https://graph.instagram.com/v24.0/102/messages"
    assert ig.headers["authorization"] == "Bearer ig-token"
    assert json.loads(ig.content) == {"recipient": {"id": "303"}, "message": {"text": "Привет"}}


@pytest.mark.parametrize("status", [302, 401, 429, 503, None])
async def test_provider_failure_never_forwards_secrets_or_body(monkeypatch, status):
    async def failed(client, request, **kwargs):
        if status is None:
            raise httpx.ReadTimeout("untrusted upstream details")
        return httpx.Response(status, text="untrusted upstream details", request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", failed)
    with pytest.raises(ChannelError, match="^delivery_") as err:
        await send_reply(CONFIG, "instagram", "303", "patient message")
    assert all(value not in str(err.value) for value in ("untrusted", "patient", "ig-token"))


def test_voice_binds_form_to_tenant_number_and_exact_turn():
    params = {
        "CallSid": "CA" + "2" * 32,
        "SpeechResult": " Да!",
        "AccountSid": CONFIG["twilio_account_sid"],
        "To": CONFIG["voice_number"],
        "From": "+12025550103",
    }
    canonical = VOICE_URL + (
        f"AccountSid{params['AccountSid']}CallSid{params['CallSid']}"
        "From+12025550103SpeechResult Да!To+12025550101"
    )
    sig = base64.b64encode(
        hmac.new(b"test-token", canonical.encode(), hashlib.sha1).digest()
    ).decode()
    assert verify_voice(CONFIG, VOICE_URL, params, sig)
    assert verify_voice(CONFIG, VOICE_URL.replace(".org/", ".org:443/"), params, sig)
    assert not verify_voice(CONFIG, VOICE_URL.replace("turn=2", "turn=1"), params, sig)
    assert not verify_voice(CONFIG, VOICE_URL, {**params, "SpeechResult": "Нет"}, sig)
    assert not verify_voice({**CONFIG, "voice_number": "+12025550104"}, VOICE_URL, params, sig)
    assert not verify_voice({**CONFIG, "twilio_account_sid": "other"}, VOICE_URL, params, sig)
    assert not verify_voice({**CONFIG, "voice_enabled": False}, VOICE_URL, params, sig)
    assert not verify_voice(CONFIG, VOICE_URL, params, "")


def test_voice_prompts_accept_speech_or_a_digit_and_escape_dynamic_text():
    prompt = "Врач & пациент <Dial>123</Dial>\0"
    xml = ET.fromstring(voice_xml(CONFIG, VOICE_URL, prompt, "active"))
    gather = xml.find("Gather")
    assert gather.attrib["action"] == VOICE_URL
    assert gather.attrib["language"] == "ru-RU"
    assert gather.attrib["input"] == "speech dtmf" and gather.attrib["numDigits"] == "1"
    assert gather.attrib["method"] == "POST" and gather.attrib["actionOnEmptyResult"] == "true"
    assert gather.find("Say").text == prompt[:-1]
    assert xml.find(".//Dial") is None


def test_voice_transfer_is_explicit_and_uses_only_configured_destination():
    config = {**CONFIG, "voice_language": "en-US"}
    xml = ET.fromstring(voice_xml(config, VOICE_URL, "Connecting", "handoff"))
    assert xml.findtext("Dial/Number") == CONFIG["handoff_number"]
    assert xml.find("Say").attrib["language"] == "en-US"
    assert xml.find("Gather") is None
    for status in ("booked", "closed"):
        xml = ET.fromstring(voice_xml(config, VOICE_URL, "Done", status))
        assert [node.tag for node in xml] == ["Say", "Hangup"]
    for number in ("", "bad", CONFIG["voice_number"]):
        xml = ET.fromstring(
            voice_xml({**config, "handoff_number": number}, VOICE_URL, "Bye", "handoff")
        )
        assert [node.tag for node in xml] == ["Say", "Hangup"]


def test_audio_notes_extracted_only_from_supported_single_attachments():
    now = int(time.time())
    wa = {
        "id": "wamid.Voice",
        "type": "audio",
        "from": "12025550103",
        "timestamp": str(now),
        "audio": {"id": "606", "voice": True, "mime_type": "audio/ogg; codecs=opus"},
    }
    value = {
        "metadata": {"phone_number_id": "101"},
        "messages": [wa, {**wa, "id": "bad", "audio": {"id": "not-a-media-id"}}],
    }
    change = {"field": "messages", "value": value}
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [change]}]}
    note, other = parse_meta(CONFIG, "whatsapp", payload)
    assert note.audio_ref == "606" and note.audio_mime == "audio/ogg"
    assert not note.text and not note.unsupported
    assert not other.audio_ref and other.unsupported

    ig = {"timestamp": now * 1000, "sender": {"id": "303"}, "recipient": {"id": "102"}}
    attachment = {"type": "audio", "payload": {"url": IG_URL}}
    messages = [
        {**ig, "message": {"mid": str(n), "attachments": attachments, "text": "1"}}
        for n, attachments in enumerate(
            (
                [attachment],
                [attachment, {"type": "image"}],
                [{"type": "audio", "payload": {"url": "https://example.org/data"}}],
            )
        )
    ]
    payload = {"object": "instagram", "entry": [{"id": "102", "messaging": messages}]}
    note, mixed, unknown = parse_meta(CONFIG, "instagram", payload)
    assert not note.unsupported and note.audio_ref == IG_URL and not note.text
    assert IG_URL not in repr(note)
    assert all(m.unsupported and not m.text and not m.audio_ref for m in (mixed, unknown))


async def test_audio_scoped_graph_and_signed_instagram_urls(monkeypatch):
    received = []
    content = b"OggS" + bytes(32) + b"OpusHead"

    async def media(transport, request):
        received.append(request)
        if request.url.host == "graph.facebook.com":
            return httpx.Response(
                200,
                json={
                    "id": "606",
                    "file_size": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "url": WA_URL,
                    "mime_type": "audio/ogg",
                },
            )
        return httpx.Response(
            200, content=content, headers={"content-type": "application/octet-stream"}
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", media)
    assert await fetch_audio(CONFIG, "whatsapp", "606", "audio/ogg; codecs=opus") == (
        content,
        "audio/ogg",
    )
    assert await fetch_audio(CONFIG, "instagram", IG_URL) == (content, "audio/ogg")
    graph, wa, ig = received
    assert str(graph.url) == "https://graph.facebook.com/v24.0/606?phone_number_id=101"
    assert str(wa.url) == WA_URL
    assert str(ig.url) == IG_URL
    assert graph.headers["authorization"] == wa.headers["authorization"] == "Bearer wa-token"
    assert "authorization" not in ig.headers
    assert all(r.method == "GET" and "token" not in str(r.url) for r in received)


async def test_audio_rejects_untrusted_urls_and_never_follows_redirects(monkeypatch):
    requests = []

    async def invalid(transport, request):
        requests.append(request)
        if request.url.host == "graph.facebook.com":
            return httpx.Response(200, json={"id": "606", "url": "https://example.org/media"})
        return httpx.Response(302, headers={"Location": "https://example.org/private"})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", invalid)
    for channel, ref in [
        ("whatsapp", "../606"),
        ("whatsapp", "606"),
        ("instagram", "https://lookaside.fbsbx.com@other.test/ig_messaging_cdn/?q=1"),
        ("instagram", "https://s.fbcdn.net.other.test/a.m4a"),
        ("instagram", "http://ig.cdninstagram.com/a.m4a"),
        ("instagram", "https://127.0.0.1/a.mp3"),
        ("instagram", IG_URL),
    ]:
        with pytest.raises(ChannelError) as error:
            await fetch_audio(CONFIG, channel, ref)
        assert ref not in str(error.value)
    assert [r.url.host for r in requests] == ["graph.facebook.com", "lookaside.fbsbx.com"]
    assert "authorization" not in requests[-1].headers


async def test_audio_limits_stream_before_buffering_and_verifies_contents(monkeypatch):
    class HugeStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(9):
                yield bytes(1024 * 1024)
            pytest.fail("stream consumed past 8 MiB")

    responses = iter(
        [
            httpx.Response(200, stream=HugeStream()),
            httpx.Response(200, content=b"not audio", headers={"content-type": "audio/ogg"}),
            httpx.Response(200, content=b"OggS", headers={"content-type": "audio/mp4"}),
            httpx.Response(200, json={"id": "606", "url": WA_URL, "sha256": "invalid"}),
            httpx.Response(200, content=b"OggS"),
            httpx.Response(200, json={"id": "607", "url": WA_URL}),
        ]
    )

    async def media(transport, request):
        return next(responses)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", media)
    for error in ["too_large", "unsupported_audio", "unsupported_audio"]:
        with pytest.raises(ChannelError, match=error):
            await fetch_audio(CONFIG, "instagram", IG_URL)
    for _ in range(2):
        with pytest.raises(ChannelError, match="invalid_media"):
            await fetch_audio(CONFIG, "whatsapp", "606")
