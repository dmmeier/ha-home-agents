"""The conversation agent: passes text to the router and returns its answer."""

from __future__ import annotations

import dataclasses
import json
import logging
from collections.abc import AsyncGenerator
from typing import Literal

import aiohttp

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_TOKEN, CONF_URL, DOMAIN, SORRY, STREAM_PATH, TIMEOUT_S

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([HomeAgentsConversationEntity(entry)])


class HomeAgentsConversationEntity(
    conversation.ConversationEntity, conversation.AbstractConversationAgent
):
    """Looks like a normal conversation agent to HA; really just a messenger."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_supports_streaming = True   # HA may start speaking before the answer is complete

    def __init__(self, entry: ConfigEntry) -> None:
        self.entry = entry
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = dr.DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Home Agents router",
            entry_type=dr.DeviceEntryType.SERVICE,
        )

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        return MATCH_ALL

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        conversation.async_set_agent(self.hass, self.entry, self)

    async def async_will_remove_from_hass(self) -> None:
        conversation.async_unset_agent(self.hass, self.entry)
        await super().async_will_remove_from_hass()

    def _where(self, device_id: str | None) -> tuple[str | None, str | None]:
        """Name and room of the speaker the request came from (for the router)."""
        if not device_id or not (device := dr.async_get(self.hass).async_get(device_id)):
            return None, None
        area = ar.async_get(self.hass).async_get_area(device.area_id) if device.area_id else None
        return device.name_by_user or device.name, area.name if area else None

    async def _async_handle_message(
        self, user_input: conversation.ConversationInput, chat_log: conversation.ChatLog
    ) -> conversation.ConversationResult:
        device_name, area = self._where(user_input.device_id)
        payload = {
            "query": user_input.text,
            "conversation_id": chat_log.conversation_id,
            "device_id": user_input.device_id,
            "device_name": device_name,
            "area": area,
            "language": user_input.language,
        }
        state: dict = {"spoken": False, "continue": None}

        async def pieces() -> AsyncGenerator[conversation.AssistantContentDeltaDict]:
            """The router's answer, piece by piece as it is written.

            HA starts speaking once the first ~60 characters are in, instead of waiting for
            the whole answer. Last line from the router: the full text + "continue".
            """
            yield {"role": "assistant"}
            try:
                async with async_get_clientsession(self.hass).post(
                    self.entry.data[CONF_URL] + STREAM_PATH,
                    json=payload,
                    headers={"Authorization": f"Bearer {self.entry.data[CONF_TOKEN]}"},
                    timeout=aiohttp.ClientTimeout(total=TIMEOUT_S),
                ) as response:
                    if response.status != 200:
                        _LOGGER.warning("Router answered HTTP %s", response.status)
                    else:
                        async for raw in response.content:   # one JSON object per line
                            try:
                                data = json.loads(raw)
                            except ValueError:
                                continue
                            if not isinstance(data, dict):
                                continue
                            if isinstance(data.get("delta"), str) and data["delta"]:
                                state["spoken"] = True
                                yield {"content": data["delta"]}
                            elif isinstance(data.get("output"), str):
                                if not state["spoken"] and data["output"]:
                                    state["spoken"] = True        # answer came in one piece
                                    yield {"content": data["output"]}
                                if isinstance(data.get("continue"), bool):
                                    state["continue"] = data["continue"]
            except (aiohttp.ClientError, TimeoutError) as err:
                _LOGGER.warning("Could not reach the router: %s", err)
            if not state["spoken"]:
                yield {"content": SORRY}

        async for _content in chat_log.async_add_delta_content_stream(
            user_input.agent_id, pieces()
        ):
            pass

        result = conversation.async_get_result_from_chat_log(user_input, chat_log)
        if state["continue"] is not None:
            # The router decides whether the speaker keeps listening for a follow-up.
            result = dataclasses.replace(result, continue_conversation=state["continue"])
        return result
