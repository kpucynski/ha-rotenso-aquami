"""Fixtures for the Rotenso Aquami Modbus tests."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.const import CONF_HOST, CONF_PORT
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.rotenso_aquami.api import (
    AquamiStatus,
    Identity,
    decode_settings,
    decode_status,
)
from custom_components.rotenso_aquami.const import CONF_DEVICE_ID, DOMAIN

# Holding registers of an Aquami Split AQS100X13i heating floor and hot water (2026-12-09).
# Register 5 is not in that capture; 0x1000 is the climate curve of zone 1 switched on.
REGISTERS: dict[int, int] = {
    **dict(enumerate((6, 3, 7715, 48, 50, 0x1000, 777, 0, 0, 0, 0))),
    **dict(
        zip(
            range(100, 123),
            (79, 3, 570, 144, 28, 33, 65532, 1, 57, 65531, 33, 25, 32, 50, 25, 47)
            + (2100, 2100, 8, 240, 255, 255, 18429),
            strict=True,
        )
    ),
    **dict(
        zip(
            range(124, 141),
            (0, 0, 0, 0, 1024, 8296, 6, 71, 80, 4, 37, 18, 33, 255, 155, 0, 837),
            strict=True,
        )
    ),
    **dict(
        zip(
            range(200, 236),
            (1826, 6425, 1285, 14135, 6425, 60, 34, 60, 20, 5, 41089, 128, 10, 5, 5)
            + (43, 65511, 30, 5, 65531, 65, 90, 15, 5, 5, 2, 52, 10, 5, 2, 2, 25)
            + (65511, 65528, 5, 30),
            strict=True,
        )
    ),
    **dict(
        zip(
            range(240, 255),
            (30, 90, 30, 25, 17, 25, 25, 10, 5, 15, 90, 0, 0, 65528, 5),
            strict=True,
        )
    ),
    **dict(zip(range(265, 269), (35, 31, 65526, 10), strict=True)),
    # Energy counters, read from the same unit on 2026-12-13.
    **dict(zip(range(143, 147), (0, 30563, 1, 25513), strict=True)),
}

IDENTITY = Identity(
    appliance_type=0x0722, hydraulic_module_version=6, controller_version=71
)
UNIQUE_ID = "10.0.1.41_7"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable loading custom integrations in all tests."""


def make_status(registers: dict[int, int] | None = None) -> AquamiStatus:
    """Return the decoded state of the captured unit, with registers replaced."""
    values = REGISTERS | (registers or {})
    return decode_status(values, decode_settings(values))


@pytest.fixture
def mock_client() -> MagicMock:
    """Return a mocked Aquami client."""
    client = MagicMock()
    client.async_get_identity = AsyncMock(return_value=IDENTITY)
    client.async_get_status = AsyncMock(return_value=make_status())
    client.close = AsyncMock()
    return client


@pytest.fixture
def mock_client_class(mock_client: MagicMock) -> Generator[MagicMock]:
    """Replace the client class used by the coordinator and the config flow."""
    with patch(
        "custom_components.rotenso_aquami.api.AquamiClient",
        return_value=mock_client,
    ) as client_class:
        yield client_class


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a config entry for the heat pump."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Aquami 10.0.1.41",
        unique_id=UNIQUE_ID,
        data={CONF_HOST: "10.0.1.41", CONF_PORT: 502, CONF_DEVICE_ID: 7},
    )
