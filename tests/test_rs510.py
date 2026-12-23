"""Tests against a simulated inverter (needs pytest-homeassistant-custom-component)."""

from unittest.mock import patch

import pytest

from custom_components.rs510 import modbus_client
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

FAN = "fan.rs510_test"
NUMBER = "number.rs510_test_sollfrequenz"
SWITCH = "switch.rs510_test_betrieb"
DATA = {
    "serial_port": "/dev/ttyACM1", "baudrate": 19200, "slave_address": 1,
    "min_frequency": 5.0, "max_frequency": 50.0, "poll_interval": 30,
}


class Response:
    def __init__(self, registers=None, error=False):
        self.registers, self._error = registers or [], error

    def isError(self):
        return self._error


class FakeInverter:
    instances: list = []
    fail_read = fail_write = False

    def __init__(self, **kwargs):
        self.port, self.closed, self.writes = kwargs["port"], False, []
        self.regs = [0] * 19
        self.regs[0] = 0x0004
        FakeInverter.instances.append(self)

    async def connect(self):
        return True

    def close(self):
        self.closed = True

    async def read_holding_registers(self, address, *, count=1, device_id=1):
        return Response(self.regs[:count], self.fail_read)

    async def write_register(self, address, value, *, device_id=1):
        if self.fail_write:
            return Response(error=True)
        self.writes.append((address, value))
        if address == 0x2502:
            self.regs[3] = value
        else:
            self.regs[0] = 0x0004 | (value & 1)
        return Response()


@pytest.fixture(autouse=True)
def inverter(enable_custom_integrations):
    FakeInverter.instances, FakeInverter.fail_read, FakeInverter.fail_write = [], False, False
    with patch.object(modbus_client, "AsyncModbusSerialClient", FakeInverter):
        yield FakeInverter


async def setup(hass, options=None):
    entry = MockConfigEntry(domain="rs510", title="RS510 test", data=DATA, options=options or {}, unique_id="/dev/ttyACM1_1")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def call(hass, domain, service, entity, **data):
    await hass.services.async_call(domain, service, {"entity_id": entity, **data}, blocking=True)


async def test_percentage_and_stop(hass, inverter):
    await setup(hass)
    await call(hass, "fan", "turn_on", FAN, percentage=10)
    assert inverter.instances[0].writes == [(0x2502, 950), (0x2501, 1)]
    assert hass.states.get(FAN).attributes["percentage"] == 10
    await call(hass, "fan", "turn_off", FAN)
    assert inverter.instances[0].writes[-1] == (0x2501, 0)
    assert hass.states.get(FAN).state == "off"


async def test_percentage_uses_setpoint_while_ramping(hass, inverter):
    entry = await setup(hass)
    inverter.instances[0].regs[0:5] = [0x0005, 0, 0, 3425, 700]
    await hass.data["rs510"][entry.entry_id]["coordinator"].async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(FAN).attributes["percentage"] == 65


async def test_turn_on_restores_last_speed(hass, inverter):
    await setup(hass)
    await call(hass, "fan", "turn_on", FAN)
    assert inverter.instances[0].writes[0] == (0x2502, 3000)
    await call(hass, "fan", "turn_on", FAN, percentage=20)
    await call(hass, "fan", "turn_off", FAN)
    await call(hass, "fan", "turn_on", FAN)
    assert inverter.instances[0].writes[-2:] == [(0x2502, 1400), (0x2501, 1)]


async def test_number_does_not_start_motor(hass, inverter):
    await setup(hass)
    await call(hass, "number", "set_value", NUMBER, value=20)
    assert inverter.instances[0].writes == [(0x2502, 2000)]
    assert float(hass.states.get(NUMBER).state) == 20
    assert hass.states.get(FAN).state == "off"


async def test_options_override_data(hass, inverter):
    entry = await setup(hass, {"min_frequency": 10.0, "max_frequency": 40.0, "poll_interval": 60})
    assert hass.states.get(NUMBER).attributes["max"] == 40
    assert hass.data["rs510"][entry.entry_id]["coordinator"].update_interval.total_seconds() == 60
    await call(hass, "fan", "set_preset_mode", FAN, preset_mode="Hoch")
    assert inverter.instances[0].writes[0] == (0x2502, 4000)


@pytest.mark.parametrize(("domain", "service", "entity", "data"), [
    ("fan", "turn_off", FAN, {}), ("fan", "turn_on", FAN, {"percentage": 30}),
    ("switch", "turn_on", SWITCH, {}), ("switch", "turn_off", SWITCH, {}),
    ("number", "set_value", NUMBER, {"value": 20}),
])
async def test_failed_write_raises(hass, inverter, domain, service, entity, data):
    await setup(hass)
    inverter.fail_write = True
    with pytest.raises(HomeAssistantError):
        await call(hass, domain, service, entity, **data)


async def test_failed_setup_closes_port(hass, inverter):
    inverter.fail_read = True
    entry = await setup(hass)
    assert entry.state.name == "SETUP_RETRY"
    assert inverter.instances[0].closed


async def test_reconfigure_changes_port(hass, inverter):
    entry = await setup(hass)
    flow = await hass.config_entries.flow.async_init("rs510", context={"source": "reconfigure", "entry_id": entry.entry_id})
    assert flow["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"serial_port": "/dev/serial/by-id/x", "baudrate": 19200, "slave_address": 1})
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert inverter.instances[0].closed and inverter.instances[-1].port == "/dev/serial/by-id/x"
    assert entry.data["max_frequency"] == 50.0 and entry.state.name == "LOADED"
