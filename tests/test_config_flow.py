"""Tests for the Rotenso Aquami config flow."""

import dataclasses
from unittest.mock import MagicMock

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.rotenso_aquami.api import AquamiError
from custom_components.rotenso_aquami.const import CONF_DEVICE_ID, DOMAIN

from .conftest import IDENTITY, UNIQUE_ID

USER_INPUT = {CONF_HOST: "10.0.1.41", CONF_DEVICE_ID: 7}


async def _start(hass: HomeAssistant) -> dict:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


@pytest.mark.usefixtures("mock_client_class")
async def test_user_flow(hass: HomeAssistant) -> None:
    """Test adding a heat pump."""
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Aquami 10.0.1.41"
    assert result["data"] == {CONF_HOST: "10.0.1.41", CONF_PORT: 502, CONF_DEVICE_ID: 7}
    assert result["result"].unique_id == UNIQUE_ID


async def test_device_id_from_number_box(
    hass: HomeAssistant, mock_client_class: MagicMock
) -> None:
    """Test that the number box value is stored as an integer device ID."""
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "10.0.1.41", CONF_DEVICE_ID: 7.0}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_DEVICE_ID] == 7
    assert isinstance(result["data"][CONF_DEVICE_ID], int)
    mock_client_class.assert_called_with("10.0.1.41", 502, 7, 5)


@pytest.mark.parametrize(
    ("side_effect", "return_value", "error"),
    [
        (AquamiError("timeout"), None, "cannot_connect"),
        (RuntimeError("boom"), None, "unknown"),
        (None, dataclasses.replace(IDENTITY, appliance_type=0x0100), "not_heat_pump"),
    ],
)
@pytest.mark.usefixtures("mock_client_class")
async def test_user_flow_errors(
    hass: HomeAssistant,
    mock_client: MagicMock,
    side_effect: Exception | None,
    return_value: object,
    error: str,
) -> None:
    """Test errors shown by the flow, and recovery afterwards."""
    mock_client.async_get_identity.side_effect = side_effect
    mock_client.async_get_identity.return_value = return_value
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    mock_client.close.assert_awaited()

    mock_client.async_get_identity.side_effect = None
    mock_client.async_get_identity.return_value = IDENTITY
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.usefixtures("mock_client_class")
async def test_already_configured(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test that the same unit cannot be added twice."""
    mock_config_entry.add_to_hass(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
