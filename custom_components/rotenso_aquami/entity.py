"""Shared entity base for the Rotenso Aquami Modbus integration."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import AquamiCoordinator


class AquamiEntity(CoordinatorEntity[AquamiCoordinator]):
    """An entity of an Aquami heat pump."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: AquamiCoordinator, description: EntityDescription
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        identity = coordinator.identity
        unique_id = coordinator.config_entry.unique_id
        self._attr_unique_id = f"{unique_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, unique_id)},
            name="Aquami",
            manufacturer="Rotenso",
            model="Aquami",
            sw_version=(
                f"{identity.hydraulic_module_version} "
                f"(controller {identity.controller_version})"
            ),
        )
