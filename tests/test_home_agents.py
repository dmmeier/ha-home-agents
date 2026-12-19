import pytest
"""Run the messenger inside a real (test) Home Assistant, with a fake router."""

import aiohttp
from homeassistant import config_entries
from homeassistant.components import conversation
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar, device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.home_agents.const import DOMAIN, SORRY

URL = "http://192.168.1.2:8780"
TOKEN = "t" * 32


async def _start_flow(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def test_setup_form_saves_when_router_accepts_token(hass, aioclient_mock):
    aioclient_mock.get(f"{URL}/ha/check", json={"ok": True})
    result = await _start_flow(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": URL + "/", "token": f" {TOKEN} "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"url": URL, "token": TOKEN}
    sent = aioclient_mock.mock_calls[0]
    assert sent[3]["Authorization"] == f"Bearer {TOKEN}"


async def test_setup_form_rejects_wrong_token(hass, aioclient_mock):
    aioclient_mock.get(f"{URL}/ha/check", status=401)
    result = await _start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": URL, "token": "wrong"}
    )
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "invalid_auth"}


async def test_setup_form_router_unreachable(hass, aioclient_mock):
    aioclient_mock.get(f"{URL}/ha/check", exc=aiohttp.ClientConnectionError())
    result = await _start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": URL, "token": TOKEN}
    )
    assert result["errors"] == {"base": "cannot_connect"}


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data={"url": URL, "token": TOKEN})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_messenger_passes_text_and_speaker_and_returns_answer(hass, aioclient_mock):
    entry = await _setup(hass)
    area = ar.async_get(hass).async_create("Kids room")
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "pe1")}, name="Voice PE")
    dr.async_get(hass).async_update_device(device.id, area_id=area.id)
    aioclient_mock.post(f"{URL}/ha/conversation/stream", json={"output": "Because of sunlight."})

    result = await conversation.async_converse(
        hass, "why is the sky blue", None, Context(), language="en",
        agent_id=entry.entry_id, device_id=device.id)

    assert result.response.speech["plain"]["speech"] == "Because of sunlight."
    assert result.continue_conversation is False   # no question mark, no router flag
    url, sent, headers = (aioclient_mock.mock_calls[0][1], aioclient_mock.mock_calls[0][2],
                          aioclient_mock.mock_calls[0][3])
    assert str(url) == f"{URL}/ha/conversation/stream"
    assert headers["Authorization"] == f"Bearer {TOKEN}"
    assert sent["query"] == "why is the sky blue" and sent["conversation_id"]
    assert (sent["device_id"], sent["device_name"], sent["area"]) == (
        device.id, "Voice PE", "Kids room")


@pytest.mark.parametrize(("flag", "expected"), [(True, True), (False, False)])
async def test_router_decides_whether_speaker_keeps_listening(hass, aioclient_mock, flag, expected):
    entry = await _setup(hass)
    # The flag wins over HA's own rule ("keep listening after a question").
    aioclient_mock.post(f"{URL}/ha/conversation/stream",
                        json={"output": "Do you want another one?" if not flag else "Sure.",
                              "continue": flag})
    result = await conversation.async_converse(
        hass, "tell me a joke", None, Context(), language="en", agent_id=entry.entry_id)
    assert result.continue_conversation is expected


async def test_streamed_answer_is_put_together_in_order(hass, aioclient_mock):
    entry = await _setup(hass)
    body = "\n".join([
        '{"delta": "Mozart was "}', '{"delta": "a composer."}',
        '{"output": "Mozart was a composer.", "continue": true}', ""])
    aioclient_mock.post(f"{URL}/ha/conversation/stream", text=body)
    result = await conversation.async_converse(
        hass, "tell me about mozart", None, Context(), language="en", agent_id=entry.entry_id)
    assert result.response.speech["plain"]["speech"] == "Mozart was a composer."
    assert result.continue_conversation is True


async def test_agent_says_it_can_stream(hass, aioclient_mock):
    entry = await _setup(hass)
    agent = conversation.async_get_agent(hass, entry.entry_id)
    assert agent.supports_streaming is True


async def test_router_down_gives_friendly_sorry(hass, aioclient_mock):
    entry = await _setup(hass)
    aioclient_mock.post(f"{URL}/ha/conversation/stream", exc=aiohttp.ClientConnectionError())
    result = await conversation.async_converse(
        hass, "hello", None, Context(), language="en", agent_id=entry.entry_id)
    assert result.response.speech["plain"]["speech"] == SORRY


async def test_router_bad_answer_gives_friendly_sorry(hass, aioclient_mock):
    entry = await _setup(hass)
    aioclient_mock.post(f"{URL}/ha/conversation/stream", status=500)
    result = await conversation.async_converse(
        hass, "hello", None, Context(), language="en", agent_id=entry.entry_id)
    assert result.response.speech["plain"]["speech"] == SORRY
