"""Sensors for Rotenso Aquami heat pumps."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfApparentPower,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .api import (
    FAULT_CODES,
    AquamiStatus,
    Electricity,
    Forcing,
    ModeSetting,
    OperatingMode,
    fault_code,
)
from .coordinator import AquamiConfigEntry
from .entity import AquamiEntity

PARALLEL_UPDATES = 0

NO_FAULT = "none"
FAULT_OPTIONS = [NO_FAULT, *(code.lower() for code in FAULT_CODES.values())]


@dataclass(frozen=True, kw_only=True)
class AquamiSensorDescription(SensorEntityDescription):
    """Describes a sensor of an Aquami heat pump."""

    value_fn: Callable[[AquamiStatus], StateType]
    exists_fn: Callable[[AquamiStatus], bool] = lambda data: True


def _double_zone(data: AquamiStatus) -> bool:
    return data.settings.double_zone


def _has_lower_buffer_sensor(data: AquamiStatus) -> bool:
    # A single (non-cascade) unit can refuse to enable Tbt2 on the controller; go by its
    # register then. Units without the sensor report no sensor (255) or 0 there.
    return data.settings.tbt2_sensor or bool(data.buffer_tank_lower_temperature)


def _temperature(key: str, **kwargs: Any) -> dict[str, Any]:
    return {
        "key": key,
        "translation_key": key,
        "device_class": SensorDeviceClass.TEMPERATURE,
        "state_class": SensorStateClass.MEASUREMENT,
        "native_unit_of_measurement": UnitOfTemperature.CELSIUS,
        **kwargs,
    }


def _setting_temperature(key: str) -> AquamiSensorDescription:
    return AquamiSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: getattr(data.settings, key),
    )


def _setting_minutes(key: str) -> AquamiSensorDescription:
    return AquamiSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: getattr(data.settings, key),
    )


def _heater_power(key: str) -> AquamiSensorDescription:
    return AquamiSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: getattr(data.settings, key),
        exists_fn=lambda data: getattr(data.settings, key) is not None,
    )


def _enum_sensor(
    key: str,
    enum: type[IntEnum],
    value_fn: Callable[[AquamiStatus], IntEnum | None],
    **kwargs: Any,
) -> AquamiSensorDescription:
    return AquamiSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.ENUM,
        options=[member.name.lower() for member in enum],
        value_fn=lambda data: (
            None if (value := value_fn(data)) is None else value.name.lower()
        ),
        **kwargs,
    )


def _fault_state(raw: int) -> str | None:
    if raw == 0:
        return NO_FAULT
    code = fault_code(raw)
    return None if code is None else code.lower()


SENSORS: tuple[AquamiSensorDescription, ...] = (
    AquamiSensorDescription(
        **_temperature("outdoor_temperature"),
        value_fn=lambda data: data.outdoor_temperature,
    ),
    AquamiSensorDescription(
        **_temperature("water_inlet_temperature"),
        value_fn=lambda data: data.water_inlet_temperature,
    ),
    AquamiSensorDescription(
        **_temperature("water_outlet_temperature"),
        value_fn=lambda data: data.water_outlet_temperature,
    ),
    AquamiSensorDescription(
        **_temperature("total_water_outlet_temperature"),
        value_fn=lambda data: data.total_water_outlet_temperature,
    ),
    AquamiSensorDescription(
        **_temperature("tank_temperature"),
        value_fn=lambda data: data.tank_temperature,
    ),
    AquamiSensorDescription(
        **_temperature("room_temperature"),
        value_fn=lambda data: data.room_temperature,
        exists_fn=lambda data: data.settings.room_sensor,
    ),
    AquamiSensorDescription(
        **_temperature("zone2_water_temperature"),
        value_fn=lambda data: data.zone2_water_temperature,
        exists_fn=lambda data: data.settings.tw2_sensor,
    ),
    AquamiSensorDescription(
        **_temperature("buffer_tank_upper_temperature"),
        value_fn=lambda data: data.buffer_tank_upper_temperature,
        exists_fn=lambda data: data.settings.tbt1_sensor,
    ),
    AquamiSensorDescription(
        **_temperature("buffer_tank_lower_temperature"),
        value_fn=lambda data: data.buffer_tank_lower_temperature,
        exists_fn=_has_lower_buffer_sensor,
    ),
    AquamiSensorDescription(
        **_temperature("discharge_temperature"),
        value_fn=lambda data: data.discharge_temperature,
    ),
    AquamiSensorDescription(
        **_temperature("suction_temperature", entity_registry_enabled_default=False),
        value_fn=lambda data: data.suction_temperature,
    ),
    AquamiSensorDescription(
        **_temperature("condenser_temperature", entity_registry_enabled_default=False),
        value_fn=lambda data: data.condenser_temperature,
    ),
    AquamiSensorDescription(
        **_temperature(
            "refrigerant_liquid_temperature", entity_registry_enabled_default=False
        ),
        value_fn=lambda data: data.refrigerant_liquid_temperature,
    ),
    AquamiSensorDescription(
        **_temperature(
            "refrigerant_gas_temperature", entity_registry_enabled_default=False
        ),
        value_fn=lambda data: data.refrigerant_gas_temperature,
    ),
    AquamiSensorDescription(
        **_temperature(
            "module_temperature",
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=False,
        ),
        value_fn=lambda data: data.module_temperature,
    ),
    AquamiSensorDescription(
        **_temperature("zone1_water_setpoint"),
        value_fn=lambda data: data.zone1_water_setpoint,
    ),
    AquamiSensorDescription(
        **_temperature("zone1_curve_target"),
        value_fn=lambda data: data.zone1_curve_target,
    ),
    AquamiSensorDescription(
        **_temperature("zone2_water_setpoint"),
        value_fn=lambda data: data.zone2_water_setpoint,
        exists_fn=_double_zone,
    ),
    AquamiSensorDescription(
        **_temperature("zone2_curve_target"),
        value_fn=lambda data: data.zone2_curve_target,
        exists_fn=_double_zone,
    ),
    AquamiSensorDescription(
        **_temperature("tank_setpoint"),
        value_fn=lambda data: data.tank_setpoint,
    ),
    AquamiSensorDescription(
        **_temperature("room_setpoint"),
        value_fn=lambda data: data.room_setpoint,
        exists_fn=lambda data: data.settings.room_sensor,
    ),
    AquamiSensorDescription(
        key="zone1_curve",
        translation_key="zone1_curve",
        value_fn=lambda data: data.zone1_curve,
    ),
    AquamiSensorDescription(
        key="zone2_curve",
        translation_key="zone2_curve",
        value_fn=lambda data: data.zone2_curve,
        exists_fn=_double_zone,
    ),
    _enum_sensor("operating_mode", OperatingMode, lambda data: data.operating_mode),
    _enum_sensor("mode_setting", ModeSetting, lambda data: data.mode_setting),
    _enum_sensor("fast_dhw", Forcing, lambda data: data.fast_dhw),
    _enum_sensor(
        "forced_tank_heater",
        Forcing,
        lambda data: data.forced_tank_heater,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    _enum_sensor(
        "forced_backup_heater",
        Forcing,
        lambda data: data.forced_backup_heater,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    AquamiSensorDescription(
        key="electricity",
        translation_key="electricity",
        device_class=SensorDeviceClass.ENUM,
        options=[member.value for member in Electricity],
        value_fn=lambda data: data.electricity,
        exists_fn=lambda data: data.settings.smart_grid,
    ),
    AquamiSensorDescription(
        key="compressor_frequency",
        translation_key="compressor_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        value_fn=lambda data: data.compressor_frequency,
    ),
    AquamiSensorDescription(
        key="target_frequency",
        translation_key="target_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.target_frequency,
    ),
    AquamiSensorDescription(
        key="fan_speed",
        translation_key="fan_speed",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        value_fn=lambda data: data.fan_speed,
    ),
    AquamiSensorDescription(
        key="expansion_valve",
        translation_key="expansion_valve",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.expansion_valve,
    ),
    AquamiSensorDescription(
        key="water_flow",
        translation_key="water_flow",
        device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfVolumeFlowRate.CUBIC_METERS_PER_HOUR,
        suggested_display_precision=2,
        value_fn=lambda data: data.water_flow,
    ),
    AquamiSensorDescription(
        key="heat_output",
        translation_key="heat_output",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        suggested_display_precision=2,
        value_fn=lambda data: data.heat_output,
    ),
    *(
        AquamiSensorDescription(
            key=key,
            translation_key=key,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_fn=lambda data, key=key: getattr(data, key),
            exists_fn=lambda data, key=key: getattr(data, key) is not None,
        )
        for key in ("energy_consumption", "heat_energy")
    ),
    AquamiSensorDescription(
        key="cop",
        translation_key="cop",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda data: data.cop,
    ),
    AquamiSensorDescription(
        key="lifetime_cop",
        translation_key="lifetime_cop",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda data: data.lifetime_cop,
        exists_fn=lambda data: data.energy_consumption is not None,
    ),
    AquamiSensorDescription(
        key="outdoor_current",
        translation_key="outdoor_current",
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        value_fn=lambda data: data.outdoor_current,
    ),
    AquamiSensorDescription(
        key="outdoor_voltage",
        translation_key="outdoor_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda data: data.outdoor_voltage,
    ),
    AquamiSensorDescription(
        key="outdoor_apparent_power",
        translation_key="outdoor_apparent_power",
        device_class=SensorDeviceClass.APPARENT_POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
        value_fn=lambda data: data.outdoor_apparent_power,
    ),
    AquamiSensorDescription(
        key="compressor_hours",
        translation_key="compressor_hours",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.HOURS,
        value_fn=lambda data: data.compressor_hours,
    ),
    AquamiSensorDescription(
        key="fault",
        translation_key="fault",
        device_class=SensorDeviceClass.ENUM,
        options=FAULT_OPTIONS,
        value_fn=lambda data: _fault_state(data.fault),
    ),
    *(
        AquamiSensorDescription(
            key=f"fault_{number}",
            translation_key=f"fault_{number}",
            device_class=SensorDeviceClass.ENUM,
            options=FAULT_OPTIONS,
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=False,
            value_fn=lambda data, index=number - 1: _fault_state(
                data.fault_history[index]
            ),
        )
        for number in (1, 2, 3)
    ),
    AquamiSensorDescription(
        key="sg_max_hours",
        translation_key="sg_max_hours",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.sg_max_hours,
        exists_fn=lambda data: data.settings.smart_grid,
    ),
    _setting_temperature("dhw_restart_difference"),
    _setting_minutes("dhw_heat_pump_max_time"),
    _setting_temperature("disinfection_temperature"),
    _setting_minutes("tank_heater_delay"),
    _setting_temperature("tank_heater_outdoor_on"),
    _setting_temperature("heating_outdoor_max"),
    _setting_temperature("heating_outdoor_min"),
    _setting_temperature("backup_heater_outdoor_on"),
    _setting_minutes("backup_heater_delay"),
    _heater_power("backup_heater_1_power"),
    _heater_power("backup_heater_2_power"),
    _heater_power("tank_heater_power"),
    _setting_temperature("curve9_cold_water"),
    _setting_temperature("curve9_warm_water"),
    _setting_temperature("curve9_cold_outdoor"),
    _setting_temperature("curve9_warm_outdoor"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: AquamiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors for the heat pump."""
    coordinator = config_entry.runtime_data
    # Entities follow the installer settings at setup; a changed setting needs a reload.
    async_add_entities(
        AquamiSensor(coordinator, description)
        for description in SENSORS
        if description.exists_fn(coordinator.data)
    )


class AquamiSensor(AquamiEntity, SensorEntity):
    """A sensor of an Aquami heat pump."""

    entity_description: AquamiSensorDescription

    @property
    def native_value(self) -> StateType:
        """Return the sensor value."""
        return self.entity_description.value_fn(self.coordinator.data)
