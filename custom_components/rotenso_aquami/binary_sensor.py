"""Binary sensors for Rotenso Aquami heat pumps."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import AquamiStatus, fault_code
from .coordinator import AquamiConfigEntry
from .entity import AquamiEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class AquamiBinarySensorDescription(BinarySensorEntityDescription):
    """Describes a binary sensor of an Aquami heat pump."""

    is_on_fn: Callable[[AquamiStatus], bool]
    attributes_fn: Callable[[AquamiStatus], dict[str, Any]] | None = None
    exists_fn: Callable[[AquamiStatus], bool] = lambda data: True


def _attribute(key: str, **kwargs: Any) -> AquamiBinarySensorDescription:
    """Describe a binary sensor showing the status attribute named like its key."""
    return AquamiBinarySensorDescription(
        key=key,
        translation_key=key,
        is_on_fn=lambda data: getattr(data, key),
        **kwargs,
    )


def _setting(key: str) -> AquamiBinarySensorDescription:
    return AquamiBinarySensorDescription(
        key=key,
        translation_key=key,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        is_on_fn=lambda data: getattr(data.settings, key),
    )


def _problem_attributes(data: AquamiStatus) -> dict[str, Any]:
    return {
        "code": data.fault_code,
        "raw": data.fault,
        "history": [fault_code(raw) or raw for raw in data.fault_history if raw],
    }


POWER = BinarySensorDeviceClass.POWER
RUNNING = BinarySensorDeviceClass.RUNNING
HEAT = BinarySensorDeviceClass.HEAT

BINARY_SENSORS: tuple[AquamiBinarySensorDescription, ...] = (
    _attribute("zone1", device_class=POWER),
    _attribute("hot_water", device_class=POWER),
    _attribute(
        "zone1_room_control", device_class=POWER, entity_registry_enabled_default=False
    ),
    _attribute(
        "zone2", device_class=POWER, exists_fn=lambda data: data.settings.double_zone
    ),
    _attribute("running", device_class=RUNNING),
    AquamiBinarySensorDescription(
        key="compressor",
        translation_key="compressor",
        device_class=RUNNING,
        is_on_fn=lambda data: data.compressor_frequency > 0,
    ),
    _attribute("defrost", device_class=RUNNING),
    AquamiBinarySensorDescription(
        key="problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda data: data.problem,
        attributes_fn=_problem_attributes,
    ),
    _attribute("backup_heater_1", device_class=HEAT),
    _attribute(
        "backup_heater_2", device_class=HEAT, entity_registry_enabled_default=False
    ),
    _attribute("tank_heater", device_class=HEAT),
    _attribute(
        "auxiliary_heat_source",
        device_class=HEAT,
        entity_registry_enabled_default=False,
    ),
    _attribute("internal_pump", device_class=RUNNING),
    _attribute("external_pump", device_class=RUNNING),
    _attribute("return_pump", device_class=RUNNING),
    _attribute(
        "mixing_pump", device_class=RUNNING, entity_registry_enabled_default=False
    ),
    _attribute(
        "solar_pump", device_class=RUNNING, entity_registry_enabled_default=False
    ),
    _attribute("three_way_valve"),
    _attribute("zone1_curve_enabled"),
    _attribute("zone2_curve_enabled", exists_fn=lambda data: data.settings.double_zone),
    _attribute("silent_mode"),
    _attribute("eco"),
    _attribute("disinfection", device_class=RUNNING),
    _attribute("dhw_recirculation"),
    _attribute("holiday_away", entity_registry_enabled_default=False),
    _attribute("holiday_home", entity_registry_enabled_default=False),
    _attribute(
        "anti_freeze", device_class=RUNNING, entity_category=EntityCategory.DIAGNOSTIC
    ),
    _attribute(
        "tank_anti_freeze",
        device_class=RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    _attribute(
        "oil_return",
        device_class=RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    _attribute(
        "thermostat_heating",
        exists_fn=lambda data: data.settings.room_thermostat,
    ),
    _attribute(
        "thermostat_cooling",
        exists_fn=lambda data: data.settings.room_thermostat,
    ),
    _setting("water_heating_enabled"),
    _setting("heating_enabled"),
    _setting("cooling_enabled"),
    _setting("smart_grid"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: AquamiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up binary sensors for the heat pump."""
    coordinator = config_entry.runtime_data
    async_add_entities(
        AquamiBinarySensor(coordinator, description)
        for description in BINARY_SENSORS
        if description.exists_fn(coordinator.data)
    )


class AquamiBinarySensor(AquamiEntity, BinarySensorEntity):
    """A binary sensor of an Aquami heat pump."""

    entity_description: AquamiBinarySensorDescription

    @property
    def is_on(self) -> bool:
        """Return the state."""
        return self.entity_description.is_on_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the fault codes."""
        if (attributes_fn := self.entity_description.attributes_fn) is None:
            return None
        return attributes_fn(self.coordinator.data)
