"""Config flow for the Rotenso Aquami Modbus integration."""

import logging
from typing import Any, override

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)
import probatio

from . import api
from .api import AquamiError
from .const import (
    CONF_DEVICE_ID,
    DEFAULT_DEVICE_ID,
    DEFAULT_PORT,
    DEFAULT_TIMEOUT,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): str,
        probatio.Optional(CONF_PORT, default=DEFAULT_PORT): probatio.Port(),
        probatio.Optional(CONF_DEVICE_ID, default=DEFAULT_DEVICE_ID): probatio.All(
            NumberSelector(
                NumberSelectorConfig(
                    min=1, max=247, step=1, mode=NumberSelectorMode.BOX
                )
            ),
            probatio.Coerce(int),
        ),
    }
)


class AquamiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for an Aquami heat pump."""

    VERSION = 1

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            client = api.AquamiClient(
                user_input[CONF_HOST],
                user_input[CONF_PORT],
                user_input[CONF_DEVICE_ID],
                DEFAULT_TIMEOUT,
            )
            try:
                identity = await client.async_get_identity()
            except AquamiError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                if not identity.is_heat_pump:
                    errors["base"] = "not_heat_pump"
            finally:
                await client.close()

            if not errors:
                # The unit reports no serial number, so its address identifies it.
                await self.async_set_unique_id(
                    f"{user_input[CONF_HOST]}_{user_input[CONF_DEVICE_ID]}"
                )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Aquami {user_input[CONF_HOST]}", data=user_input
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, user_input),
            errors=errors,
        )
