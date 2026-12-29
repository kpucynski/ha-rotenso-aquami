"""Tests for the Rotenso Aquami sensor and binary sensor platforms."""

from datetime import timedelta
from unittest.mock import MagicMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.rotenso_aquami.api import AquamiError
from custom_components.rotenso_aquami.const import DOMAIN

from .conftest import UNIQUE_ID, make_status


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


@pytest.fixture
async def setup_integration(
    hass: HomeAssistant,
    mock_client_class: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Set up the integration with the mocked heat pump."""
    await _setup(hass, mock_config_entry)


@pytest.mark.usefixtures("setup_integration")
@pytest.mark.parametrize(
    ("entity_id", "state", "unit"),
    [
        ("sensor.aquami_outdoor_temperature", "1", "°C"),
        ("sensor.aquami_water_inlet_temperature", "28", "°C"),
        ("sensor.aquami_water_outlet_temperature", "33", "°C"),
        ("sensor.aquami_hot_water_tank_temperature", "47", "°C"),
        ("sensor.aquami_hot_water_tank_set_point", "50", "°C"),
        ("sensor.aquami_zone_1_water_set_point", "35", "°C"),
        ("sensor.aquami_zone_1_curve_water_target", "33", "°C"),
        ("sensor.aquami_zone_1_climate_curve", "9", None),
        ("sensor.aquami_operating_mode", "heating", None),
        ("sensor.aquami_mode_setting", "heat", None),
        ("sensor.aquami_fast_hot_water", "none", None),
        ("sensor.aquami_electricity_price_signal", "normal", None),
        ("sensor.aquami_compressor_frequency", "79", "Hz"),
        ("sensor.aquami_fan_speed", "570", "rpm"),
        ("sensor.aquami_water_flow", "1.55", "m³/h"),
        ("sensor.aquami_heat_output", "8.37", "kW"),
        ("sensor.aquami_outdoor_unit_apparent_power", "1920", "VA"),
        ("sensor.aquami_compressor_operating_time", "18429", "h"),
        ("sensor.aquami_electricity_consumption", "30563", "kWh"),
        ("sensor.aquami_heat_produced", "91049", "kWh"),
        ("sensor.aquami_cop", "4.36", None),
        ("sensor.aquami_lifetime_cop", "2.98", None),
        ("sensor.aquami_fault", "none", None),
        ("binary_sensor.aquami_zone_1", STATE_ON, None),
        ("binary_sensor.aquami_hot_water", STATE_ON, None),
        ("binary_sensor.aquami_running", STATE_ON, None),
        ("binary_sensor.aquami_compressor", STATE_ON, None),
        ("binary_sensor.aquami_defrost", STATE_OFF, None),
        ("binary_sensor.aquami_backup_heater_1", STATE_OFF, None),
        ("binary_sensor.aquami_internal_pump", STATE_ON, None),
        ("binary_sensor.aquami_zone_1_climate_curve_active", STATE_ON, None),
        ("binary_sensor.aquami_problem", STATE_OFF, None),
    ],
)
async def test_states(
    hass: HomeAssistant, entity_id: str, state: str, unit: str | None
) -> None:
    """Test states and units of entities enabled by default."""
    assert (entity := hass.states.get(entity_id))
    assert entity.state == state
    assert entity.attributes.get(ATTR_UNIT_OF_MEASUREMENT) == unit


@pytest.mark.usefixtures("setup_integration")
async def test_device(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test the device created for the heat pump."""
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, UNIQUE_ID), mock_config_entry.entry_id
    )
    assert device.name == "Aquami"
    assert device.manufacturer == "Rotenso"
    assert device.sw_version == "6 (controller 71)"


@pytest.mark.usefixtures("setup_integration")
async def test_absent_hardware_has_no_entity(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """Test that sensors the installer settings mark as absent get no entity."""
    for key in (
        "room_temperature",
        "room_setpoint",
        "zone2_water_setpoint",
        "zone2_water_temperature",
        "buffer_tank_upper_temperature",
        "buffer_tank_lower_temperature",
    ):
        assert (
            entity_registry.async_get_entity_id("sensor", DOMAIN, f"{UNIQUE_ID}_{key}")
            is None
        )
    assert hass.states.get("binary_sensor.aquami_zone_2") is None


async def test_older_controller_has_no_energy_entities(
    hass: HomeAssistant,
    mock_client_class: MagicMock,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that a controller without energy counters gets no energy sensors."""
    status = make_status()
    status.energy_consumption = status.heat_energy = None
    mock_client.async_get_status.return_value = status
    await _setup(hass, mock_config_entry)
    assert hass.states.get("sensor.aquami_electricity_consumption") is None
    assert hass.states.get("sensor.aquami_lifetime_cop") is None
    assert hass.states.get("sensor.aquami_outdoor_temperature")


@pytest.mark.parametrize(
    "changes",
    [
        {"compressor_frequency": 0},
        {"outdoor_current": 0},
        {"backup_heater_1": True},
        {"backup_heater_2": True},
    ],
)
async def test_cop_unknown(
    hass: HomeAssistant,
    mock_client_class: MagicMock,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    changes: dict[str, int | bool],
) -> None:
    """Test that COP is unknown when output and input do not match."""
    status = make_status()
    for name, value in changes.items():
        setattr(status, name, value)
    mock_client.async_get_status.return_value = status
    await _setup(hass, mock_config_entry)
    assert hass.states.get("sensor.aquami_cop").state == "unknown"
    assert hass.states.get("sensor.aquami_lifetime_cop").state == "2.98"


async def test_fitted_hardware_has_entities(
    hass: HomeAssistant,
    mock_client_class: MagicMock,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that a room sensor and a second zone get entities when configured."""
    mock_client.async_get_status.return_value = make_status(
        {210: 0xA091, 211: 0x0088, 114: 21}
    )
    await _setup(hass, mock_config_entry)
    assert hass.states.get("sensor.aquami_room_temperature").state == "21"
    assert hass.states.get("sensor.aquami_room_set_point").state == "24.0"
    assert hass.states.get("sensor.aquami_zone_2_water_set_point").state == "30"
    assert hass.states.get("sensor.aquami_zone_2_curve_water_target").state == "unknown"


@pytest.mark.parametrize(
    ("registers", "upper", "lower"),
    [
        # Tbt1 enabled on the controller, Tbt2 absent (255 or 0)
        ({211: 0x0082, 120: 36, 121: 255}, "36", None),
        ({211: 0x0082, 120: 36, 121: 0}, "36", None),
        # Tbt2 locked on the controller, but the unit reports it
        ({211: 0x0082, 120: 36, 121: 31}, "36", "31"),
        # both enabled
        ({211: 0x1082, 120: 36, 121: 31}, "36", "31"),
        ({211: 0x1082, 120: 36, 121: 255}, "36", "unknown"),
    ],
)
async def test_buffer_tank_sensors(
    hass: HomeAssistant,
    mock_client_class: MagicMock,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    registers: dict[int, int],
    upper: str,
    lower: str | None,
) -> None:
    """Test which buffer tank sensors get entities."""
    mock_client.async_get_status.return_value = make_status(registers)
    await _setup(hass, mock_config_entry)
    state = hass.states.get("sensor.aquami_buffer_tank_upper_temperature")
    assert state.state == upper
    state = hass.states.get("sensor.aquami_buffer_tank_lower_temperature")
    assert (state.state if state else None) == lower


@pytest.mark.usefixtures("setup_integration")
async def test_disabled_by_default(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """Test that secondary entities are registered but disabled."""
    for entity_id in (
        "sensor.aquami_condenser_temperature",
        "sensor.aquami_previous_fault_1",
        "sensor.aquami_backup_heater_1_power",
        "sensor.aquami_curve_9_water_temperature_cold",
        "binary_sensor.aquami_mixing_pump",
        "binary_sensor.aquami_smart_grid_enabled",
    ):
        assert (entry := entity_registry.async_get(entity_id))
        assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
        assert hass.states.get(entity_id) is None


async def test_disabled_sensor_values(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_client_class: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test values of entities disabled by default once enabled."""
    expected = {
        "sensor.aquami_condenser_temperature": "-4",
        "sensor.aquami_backup_heater_1_power": "9.0",
        "sensor.aquami_backup_heater_outdoor_temperature": "-8",
        "sensor.aquami_curve_9_outdoor_temperature_cold": "-10",
        "sensor.aquami_hot_water_heat_pump_maximum_time": "90",
        "binary_sensor.aquami_smart_grid_enabled": STATE_ON,
        "binary_sensor.aquami_cooling_enabled": STATE_OFF,
    }
    await _setup(hass, mock_config_entry)
    for entity_id in expected:
        entity_registry.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    for entity_id, state in expected.items():
        assert hass.states.get(entity_id).state == state


async def test_fault(
    hass: HomeAssistant,
    mock_client_class: MagicMock,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test an active fault with an unlisted value in the history."""
    mock_client.async_get_status.return_value = make_status(
        {124: 9, 125: 9, 126: 16, 129: 8296 | 1 << 12}
    )
    await _setup(hass, mock_config_entry)
    assert hass.states.get("sensor.aquami_fault").state == "e8"
    problem = hass.states.get("binary_sensor.aquami_problem")
    assert problem.state == STATE_ON
    assert problem.attributes["code"] == "E8"
    assert problem.attributes["raw"] == 9
    assert problem.attributes["history"] == ["E8", 16]


async def test_setup_retry(
    hass: HomeAssistant,
    mock_client_class: MagicMock,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that setup is retried while the unit does not answer."""
    mock_client.async_get_identity.side_effect = AquamiError("timeout")
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_update_failed_and_unload(
    hass: HomeAssistant,
    mock_client_class: MagicMock,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test entities go unavailable on a failed poll and the connection closes on unload."""
    await _setup(hass, mock_config_entry)
    mock_client.async_get_status.side_effect = AquamiError("timeout")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.aquami_outdoor_temperature").state == STATE_UNAVAILABLE
    )

    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED
    mock_client.close.assert_awaited()
