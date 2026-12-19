import pytest
from homeassistant.setup import async_setup_component


@pytest.fixture(autouse=True)
async def auto_enable_custom_integrations(hass, enable_custom_integrations):
    # HA's core component must be running before "conversation" can start (as in real HA).
    assert await async_setup_component(hass, "homeassistant", {})
    yield
