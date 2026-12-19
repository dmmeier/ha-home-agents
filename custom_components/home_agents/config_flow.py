"""Setup form: the router's address and its token. Checks both before saving."""

from __future__ import annotations

from typing import Any

import aiohttp
import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .const import CHECK_PATH, CONF_TOKEN, CONF_URL, DEFAULT_URL, DOMAIN

SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_URL, default=DEFAULT_URL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.URL)
        ),
        probatio.Required(probatio.Secret(CONF_TOKEN)): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)


class HomeAgentsConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            token = user_input[CONF_TOKEN].strip()
            self._async_abort_entries_match({CONF_URL: url})
            errors = await self._check(url, token)
            if not errors:
                return self.async_create_entry(
                    title="Home Agents router", data={CONF_URL: url, CONF_TOKEN: token}
                )
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)

    async def _check(self, url: str, token: str) -> dict[str, str]:
        """Ask the router whether it accepts this token."""
        if not url.startswith(("http://", "https://")):
            return {"base": "invalid_url"}
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                url + CHECK_PATH,
                headers={"Authorization": f"Bearer {token}"},
                timeout=aiohttp.ClientTimeout(total=10),
            ) as response:
                if response.status == 401:
                    return {"base": "invalid_auth"}
                if response.status != 200:
                    return {"base": "cannot_connect"}
        except (aiohttp.ClientError, TimeoutError):
            return {"base": "cannot_connect"}
        return {}
