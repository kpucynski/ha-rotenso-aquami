"""Tests for the Aquami Modbus client."""

from unittest.mock import AsyncMock, MagicMock

from pymodbus.exceptions import ModbusIOException
from pymodbus.pdu import ExceptionResponse
import pytest

from custom_components.rotenso_aquami.api import (
    OPTIONAL_SETTINGS_BLOCKS,
    OPTIONAL_STATUS_BLOCKS,
    SETTINGS_BLOCKS,
    SETTINGS_EVERY,
    STATUS_BLOCKS,
    AquamiClient,
    AquamiError,
    AquamiUnsupportedError,
    Electricity,
    Forcing,
    ModeSetting,
    OperatingMode,
    decode_temperature,
    fault_code,
)

from .conftest import REGISTERS, make_status


def _response(registers: list[int]) -> MagicMock:
    response = MagicMock(registers=registers)
    response.isError.return_value = False
    return response


@pytest.fixture
def rejected() -> dict[int, int]:
    """Return start address -> exception code for blocks the fake unit rejects."""
    return {}


@pytest.fixture
async def client(rejected: dict[int, int]) -> tuple[AquamiClient, MagicMock]:
    """Return a client backed by a fake Modbus connection."""
    api = AquamiClient("10.0.1.41", device_id=7)
    modbus = MagicMock(connected=True)

    async def read_holding_registers(address, *, count, device_id):
        assert device_id == 7
        if address in rejected:
            return ExceptionResponse(3, rejected[address])
        return _response([REGISTERS[a] for a in range(address, address + count)])

    modbus.read_holding_registers = AsyncMock(side_effect=read_holding_registers)
    api._client = modbus
    return api, modbus


def _addresses(modbus: MagicMock) -> list[int]:
    return [call.args[0] for call in modbus.read_holding_registers.await_args_list]


def test_decode_temperature() -> None:
    """Test signed temperatures and the no-sensor value."""
    assert decode_temperature(65532) == -4
    assert decode_temperature(33) == 33
    assert decode_temperature(255) is None


def test_fault_code() -> None:
    """Test the register value to display code table."""
    assert fault_code(9) == "E8"
    assert fault_code(26) == "P6"
    assert fault_code(143) == "L9"
    assert fault_code(0) is None
    assert fault_code(16) is None


@pytest.mark.parametrize(
    ("status", "electricity"),
    [
        (0x0C00, Electricity.FREE),
        (0x0400, Electricity.NORMAL),
        (0, Electricity.HIGH_PRICE),
    ],
)
def test_electricity(status: int, electricity: Electricity) -> None:
    """Test that EVU overrides SG."""
    assert make_status({128: status}).electricity is electricity


async def test_get_identity(client: tuple[AquamiClient, MagicMock]) -> None:
    """Test reading the appliance type and versions."""
    api, _ = client
    identity = await api.async_get_identity()
    assert identity.is_heat_pump
    assert identity.refrigerant == "R32"
    assert identity.hydraulic_module_version == 6
    assert identity.controller_version == 71


async def test_get_status(client: tuple[AquamiClient, MagicMock]) -> None:
    """Test decoding a full poll of the captured unit."""
    api, modbus = client
    status = await api.async_get_status()

    assert not status.zone1_room_control
    assert status.zone1
    assert status.hot_water
    assert status.mode_setting is ModeSetting.HEAT
    assert status.operating_mode is OperatingMode.HEATING
    assert status.zone1_water_setpoint == 35
    assert status.zone2_water_setpoint == 30
    assert status.room_setpoint == 24
    assert status.tank_setpoint == 50
    assert status.zone1_curve_enabled
    assert status.zone1_curve == 9
    assert status.fast_dhw is Forcing.NONE
    assert status.compressor_frequency == 79
    assert status.condenser_temperature == -4
    assert status.outdoor_temperature == 1
    assert status.suction_temperature == -5
    assert status.tank_temperature == 47
    assert status.buffer_tank_upper_temperature is None
    assert status.zone2_curve_target is None
    assert status.compressor_hours == 18429
    assert status.water_flow == 1.55
    assert status.heat_output == 8.37
    assert status.outdoor_apparent_power == 1920
    assert status.internal_pump
    assert status.external_pump
    assert status.running
    assert not status.backup_heater_1
    assert not status.problem
    assert status.electricity is Electricity.NORMAL

    settings = status.settings
    assert settings.water_heating_enabled
    assert settings.heating_enabled
    assert not settings.cooling_enabled
    assert not settings.room_sensor
    assert settings.smart_grid
    assert not settings.double_zone
    assert settings.heating_outdoor_min == -25
    assert settings.backup_heater_outdoor_on == -8
    assert settings.backup_heater_1_power == 9.0
    assert settings.tank_heater_power == 0
    assert settings.curve9_cold_outdoor == -10

    assert status.energy_consumption == 30563
    assert status.heat_energy == 91049
    assert status.cop == 4.36
    assert status.lifetime_cop == 2.98

    blocks = (
        SETTINGS_BLOCKS
        + OPTIONAL_SETTINGS_BLOCKS
        + STATUS_BLOCKS
        + OPTIONAL_STATUS_BLOCKS
    )
    assert _addresses(modbus) == [start for start, _ in blocks]
    assert all(count <= 20 for _, count in blocks)


async def test_settings_read_every_tenth_poll(
    client: tuple[AquamiClient, MagicMock],
) -> None:
    """Test that static settings are not read on every poll."""
    api, modbus = client
    await api.async_get_status()
    modbus.read_holding_registers.reset_mock()
    for _ in range(SETTINGS_EVERY - 1):
        await api.async_get_status()
    assert set(_addresses(modbus)) == {
        start for start, _ in STATUS_BLOCKS + OPTIONAL_STATUS_BLOCKS
    }

    modbus.read_holding_registers.reset_mock()
    await api.async_get_status()
    assert SETTINGS_BLOCKS[0][0] in _addresses(modbus)


async def test_older_controller(
    client: tuple[AquamiClient, MagicMock], rejected: dict[int, int]
) -> None:
    """Test that rejected optional blocks are skipped from then on."""
    api, modbus = client
    rejected[143] = 2
    rejected[247] = 2

    status = await api.async_get_status()
    assert status.energy_consumption is None
    assert status.heat_energy is None
    assert status.lifetime_cop is None
    assert status.settings.backup_heater_1_power is None
    assert status.settings.dhw_heat_pump_max_time == 90

    modbus.read_holding_registers.reset_mock()
    for _ in range(SETTINGS_EVERY):
        await api.async_get_status()
    assert not {143, 247} & set(_addresses(modbus))


async def test_required_block_unsupported(
    client: tuple[AquamiClient, MagicMock], rejected: dict[int, int]
) -> None:
    """Test that a rejected required block fails the poll."""
    api, _ = client
    rejected[100] = 2
    with pytest.raises(AquamiUnsupportedError):
        await api.async_get_status()


async def test_errors(
    client: tuple[AquamiClient, MagicMock], rejected: dict[int, int]
) -> None:
    """Test exception responses, transport errors and short answers."""
    api, modbus = client
    rejected[200] = 4
    with pytest.raises(AquamiError, match="failed"):
        await api.async_get_identity()

    modbus.read_holding_registers.side_effect = None
    modbus.read_holding_registers.return_value = _response([0])
    with pytest.raises(AquamiError, match="returned 1 of 2"):
        await api.async_get_identity()

    modbus.read_holding_registers.side_effect = ModbusIOException("timeout")
    with pytest.raises(AquamiError):
        await api.async_get_status()


async def test_connect_failure() -> None:
    """Test that a refused connection raises AquamiError."""
    api = AquamiClient("10.0.1.41")
    api._client = MagicMock(connected=False, connect=AsyncMock(return_value=False))
    with pytest.raises(AquamiError, match="Unable to connect"):
        await api.async_get_status()
    await api.close()
    api._client.close.assert_called_once()
