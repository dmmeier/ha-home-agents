"""The conversation agent: passes text to the router and returns its answer."""

from __future__ import annotations

import dataclasses
import logging
from typing import Literal

import aiohttp

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_TOKEN, CONF_URL, CONVERSATION_PATH, DOMAIN, SORRY, TIMEOUT_S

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
        reply = SORRY
        keep_listening: bool | None = None   # None = HA decides (it listens on after a "?")
        try:
            async with async_get_clientsession(self.hass).post(
                self.entry.data[CONF_URL] + CONVERSATION_PATH,
                json=payload,
                headers={"Authorization": f"Bearer {self.entry.data[CONF_TOKEN]}"},
                timeout=aiohttp.ClientTimeout(total=TIMEOUT_S),
            ) as response:
                if response.status == 200:
                    data = await response.json()
                    if isinstance(data, dict) and isinstance(data.get("output"), str):
                        reply = data["output"]
                        if isinstance(data.get("continue"), bool):
                            keep_listening = data["continue"]
                    else:
                        _LOGGER.warning("Router answered without an 'output' text")
                else:
                    _LOGGER.warning("Router answered HTTP %s", response.status)
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.warning("Could not reach the router: %s", err)

        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=user_input.agent_id, content=reply)
        )
        result = conversation.async_get_result_from_chat_log(user_input, chat_log)
        if keep_listening is not None:
            # The router decides whether the speaker keeps listening for a follow-up.
            result = dataclasses.replace(result, continue_conversation=keep_listening)
        return result
