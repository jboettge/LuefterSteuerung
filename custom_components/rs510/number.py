"""Number platform for the RSPro RS510 integration (frequency setpoint)."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfFrequency
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import RS510DataUpdateCoordinator, entry_config
from .const import (
    CONF_MAX_FREQUENCY,
    CONF_MIN_FREQUENCY,
    DEFAULT_MAX_FREQUENCY,
    DEFAULT_MIN_FREQUENCY,
    DOMAIN,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator: RS510DataUpdateCoordinator = data["coordinator"]
    async_add_entities([RS510FrequencyNumber(coordinator, entry)])


class RS510FrequencyNumber(CoordinatorEntity[RS510DataUpdateCoordinator], NumberEntity):
    """Number entity to set the inverter output frequency in Hz.

    Setting a value only writes REG_FREQ_SETPOINT (0x2502); it does not start
    the motor. The displayed value is the last known setpoint.
    """

    _attr_has_entity_name = True
    _attr_name = "Sollfrequenz"
    _attr_translation_key = "frequency_setpoint"
    _attr_device_class = NumberDeviceClass.FREQUENCY
    _attr_native_unit_of_measurement = UnitOfFrequency.HERTZ
    _attr_native_step = 0.5
    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        coordinator: RS510DataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_frequency"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="RSPro",
            model="RS510-2P7-SH1",
        )
        config = entry_config(entry)
        self._attr_native_min_value = float(
            config.get(CONF_MIN_FREQUENCY, DEFAULT_MIN_FREQUENCY)
        )
        self._attr_native_max_value = float(
            config.get(CONF_MAX_FREQUENCY, DEFAULT_MAX_FREQUENCY)
        )
        self._client = coordinator.client
        self._optimistic_value: float | None = None

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and self._client.available

    @property
    def native_value(self) -> float | None:
        if self._optimistic_value is not None:
            return self._optimistic_value
        if self.coordinator.data is None:
            return None
        frequency = self._client.last_frequency_hz
        return None if frequency is None else round(frequency, 2)

    async def async_set_native_value(self, value: float) -> None:
        if not await self._client.async_set_frequency(value):
            raise HomeAssistantError("RS510: Sollfrequenz konnte nicht gesetzt werden")
        self._optimistic_value = round(value, 2)
        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._optimistic_value = None
        super()._handle_coordinator_update()
