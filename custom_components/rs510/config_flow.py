"""Config flow for the RSPro RS510 integration."""

from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult

from .const import (
    CONF_BAUDRATE,
    CONF_MAX_FREQUENCY,
    CONF_MIN_FREQUENCY,
    CONF_POLL_INTERVAL,
    CONF_SERIAL_PORT,
    CONF_SLAVE_ADDRESS,
    DEFAULT_BAUDRATE,
    DEFAULT_MAX_FREQUENCY,
    DEFAULT_MIN_FREQUENCY,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_SLAVE_ADDRESS,
    DOMAIN,
)
from .modbus_client import RS510ModbusClient

_BAUDRATES = [4800, 9600, 19200, 38400]

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SERIAL_PORT, default="/dev/ttyUSB0"): str,
        vol.Required(CONF_BAUDRATE, default=DEFAULT_BAUDRATE): vol.In(_BAUDRATES),
        vol.Required(CONF_SLAVE_ADDRESS, default=DEFAULT_SLAVE_ADDRESS): vol.All(
            int, vol.Range(min=1, max=32)
        ),
        vol.Required(CONF_MIN_FREQUENCY, default=DEFAULT_MIN_FREQUENCY): vol.All(
            vol.Coerce(float), vol.Range(min=0.0, max=599.0)
        ),
        vol.Required(CONF_MAX_FREQUENCY, default=DEFAULT_MAX_FREQUENCY): vol.All(
            vol.Coerce(float), vol.Range(min=1.0, max=599.0)
        ),
        vol.Required(CONF_POLL_INTERVAL, default=DEFAULT_POLL_INTERVAL): vol.All(
            int, vol.Range(min=5, max=300)
        ),
    }
)


class RS510ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for RS510."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            if user_input[CONF_MIN_FREQUENCY] >= user_input[CONF_MAX_FREQUENCY]:
                errors["base"] = "freq_range_invalid"
            else:
                client = RS510ModbusClient(
                    port=user_input[CONF_SERIAL_PORT],
                    baudrate=user_input[CONF_BAUDRATE],
                    slave_address=user_input[CONF_SLAVE_ADDRESS],
                    timeout=3.0,
                )
                connected = await client.async_connect()
                if not connected:
                    errors["base"] = "cannot_connect"
                else:
                    # Verify the inverter responds by reading P00-00 (0x0000),
                    # which is always present on L510/RS510 devices.
                    val = await client.async_read_parameter(0x0000)
                    await client.async_disconnect()
                    if val is None:
                        errors["base"] = "cannot_read"

            if not errors:
                unique_id = (
                    f"{user_input[CONF_SERIAL_PORT]}_"
                    f"{user_input[CONF_SLAVE_ADDRESS]}"
                )
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"RS510 ({user_input[CONF_SERIAL_PORT]})",
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_SCHEMA,
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict | None = None
    ) -> FlowResult:
        """Change the connection settings, e.g. to a stable /dev/serial/by-id path.

        The port is in use by the running entry, so it is not probed here; the
        update listener reloads the entry with the new settings.
        """
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        if user_input is not None:
            unique_id = (
                f"{user_input[CONF_SERIAL_PORT]}_{user_input[CONF_SLAVE_ADDRESS]}"
            )
            for other in self._async_current_entries():
                if other.entry_id != entry.entry_id and other.unique_id == unique_id:
                    return self.async_abort(reason="already_configured")
            self.hass.config_entries.async_update_entry(
                entry, unique_id=unique_id, data={**entry.data, **user_input}
            )
            return self.async_abort(reason="reconfigure_successful")

        data = entry.data
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SERIAL_PORT, default=data[CONF_SERIAL_PORT]): str,
                    vol.Required(CONF_BAUDRATE, default=data[CONF_BAUDRATE]): vol.In(
                        _BAUDRATES
                    ),
                    vol.Required(
                        CONF_SLAVE_ADDRESS, default=data[CONF_SLAVE_ADDRESS]
                    ): vol.All(int, vol.Range(min=1, max=32)),
                }
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> RS510OptionsFlow:
        return RS510OptionsFlow()


class RS510OptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(
        self, user_input: dict | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        data = {**self.config_entry.data, **self.config_entry.options}

        if user_input is not None:
            if user_input[CONF_MIN_FREQUENCY] >= user_input[CONF_MAX_FREQUENCY]:
                errors["base"] = "freq_range_invalid"
            else:
                return self.async_create_entry(title="", data=user_input)

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_MIN_FREQUENCY,
                    default=data.get(CONF_MIN_FREQUENCY, DEFAULT_MIN_FREQUENCY),
                ): vol.All(vol.Coerce(float), vol.Range(min=0.0, max=599.0)),
                vol.Required(
                    CONF_MAX_FREQUENCY,
                    default=data.get(CONF_MAX_FREQUENCY, DEFAULT_MAX_FREQUENCY),
                ): vol.All(vol.Coerce(float), vol.Range(min=1.0, max=599.0)),
                vol.Required(
                    CONF_POLL_INTERVAL,
                    default=data.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
                ): vol.All(int, vol.Range(min=5, max=300)),
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=schema, errors=errors
        )
