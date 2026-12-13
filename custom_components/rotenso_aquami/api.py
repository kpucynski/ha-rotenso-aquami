"""Async read-only Modbus TCP client for Rotenso Aquami heat pumps."""

import asyncio
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
import logging

from pymodbus.client import AsyncModbusTcpClient
from pymodbus.exceptions import ModbusException
from pymodbus.pdu import ExceptionResponse

_LOGGER = logging.getLogger(__name__)

ILLEGAL_DATA_ADDRESS = 2
HEAT_PUMP_APPLIANCE_TYPE = 0x07
R32_SUBTYPE = 0x2
# Temperature registers of absent sensors and an unused zone 2 read 255.
NO_SENSOR = 255

# (start, count) holding register reads. Registers 123, 236 and 239 are reserved and left out;
# no block is longer than the 20 registers read from the unit during development.
STATUS_BLOCKS = ((0, 11), (100, 20), (120, 3), (124, 17))
SETTINGS_BLOCKS = ((200, 20), (220, 16), (240, 7), (265, 4))
# Energy counters and heater powers exist in the newer controller edition only; older
# ones reject 143-146 and 247-254. The counters are 32-bit, so their words come in one read.
OPTIONAL_STATUS_BLOCKS = ((143, 4),)
OPTIONAL_SETTINGS_BLOCKS = ((247, 8),)
# Settings are static; read them on the first poll and on every tenth after it.
SETTINGS_EVERY = 10


class ModeSetting(IntEnum):
    """Mode selected on the controller (register 1)."""

    AUTO = 1
    COOL = 2
    HEAT = 3


class OperatingMode(IntEnum):
    """Mode the unit runs in (register 101)."""

    OFF = 0
    COOLING = 2
    HEATING = 3


class Forcing(IntEnum):
    """State of a forced function: fast hot water, tank heater, backup heater (7-9)."""

    NONE = 0
    ON = 1
    OFF = 2


class Electricity(StrEnum):
    """Electricity price signalled on the SG and EVU inputs (register 128)."""

    FREE = "free"
    NORMAL = "normal"
    HIGH_PRICE = "high_price"


# Register 124-127 value -> code shown on the controller (Aquami Modbus list, 8.1.3).
FAULT_CODES: dict[int, str] = {
    1: "E0",
    2: "E1",
    3: "E2",
    4: "E3",
    5: "E4",
    6: "E5",
    7: "E6",
    8: "E7",
    9: "E8",
    10: "E9",
    11: "EA",
    12: "Eb",
    13: "Ec",
    14: "Ed",
    15: "EE",
    20: "P0",
    21: "P1",
    23: "P3",
    24: "P4",
    25: "P5",
    26: "P6",
    31: "Pb",
    33: "Pd",
    38: "PP",
    39: "H0",
    40: "H1",
    41: "H2",
    42: "H3",
    43: "H4",
    44: "H5",
    45: "H6",
    46: "H7",
    47: "H8",
    48: "H9",
    49: "HA",
    50: "Hb",
    52: "Hd",
    53: "HE",
    54: "HF",
    55: "HH",
    57: "HP",
    65: "C7",
    112: "bH",
    116: "F1",
    134: "L0",
    135: "L1",
    136: "L2",
    138: "L4",
    139: "L5",
    141: "L7",
    142: "L8",
    143: "L9",
}


class AquamiError(Exception):
    """Raised when the unit cannot be reached or rejects a request."""


class AquamiUnsupportedError(AquamiError):
    """Raised when the unit rejects a register address."""


def decode_signed(raw: int) -> int:
    """Decode a two's complement 16-bit register."""
    return raw - 0x10000 if raw > 0x7FFF else raw


def decode_temperature(raw: int) -> int | None:
    """Decode a whole °C register; 255 means no sensor."""
    return None if raw == NO_SENSOR else decode_signed(raw)


def fault_code(raw: int) -> str | None:
    """Return the display code of a fault register value, None for 0 or an unlisted value."""
    return FAULT_CODES.get(raw)


def _bit(value: int, bit: int) -> bool:
    return bool(value >> bit & 1)


def _enum[E: IntEnum](enum: type[E], raw: int) -> E | None:
    try:
        return enum(raw)
    except ValueError:
        return None


@dataclass
class Identity:
    """Appliance type and software versions of a unit."""

    appliance_type: int
    hydraulic_module_version: int
    controller_version: int

    @property
    def is_heat_pump(self) -> bool:
        """Return True for an air to water heat pump."""
        return self.appliance_type >> 8 == HEAT_PUMP_APPLIANCE_TYPE

    @property
    def refrigerant(self) -> str | None:
        """Return the refrigerant coded in the appliance subtype."""
        return "R32" if self.appliance_type & 0x0F == R32_SUBTYPE else None


@dataclass
class Settings:
    """Installer settings (registers 210-268)."""

    water_heating_enabled: bool
    cooling_enabled: bool
    heating_enabled: bool
    room_sensor: bool
    room_thermostat: bool
    smart_grid: bool
    double_zone: bool
    tw2_sensor: bool
    tbt1_sensor: bool
    tbt2_sensor: bool
    dhw_restart_difference: int
    tank_heater_delay: int
    tank_heater_outdoor_on: int
    disinfection_temperature: int
    heating_outdoor_max: int
    heating_outdoor_min: int
    backup_heater_outdoor_on: int
    backup_heater_delay: int
    dhw_heat_pump_max_time: int
    curve9_cold_water: int
    curve9_warm_water: int
    curve9_cold_outdoor: int
    curve9_warm_outdoor: int
    backup_heater_1_power: float | None = None
    backup_heater_2_power: float | None = None
    tank_heater_power: float | None = None


@dataclass
class AquamiStatus:
    """State of the heat pump."""

    zone1_room_control: bool
    zone1: bool
    hot_water: bool
    zone2: bool
    mode_setting: ModeSetting | None
    zone1_water_setpoint: int
    zone2_water_setpoint: int
    room_setpoint: float
    tank_setpoint: int
    disinfection: bool
    holiday_away: bool
    silent_mode: bool
    silent_level: int
    holiday_home: bool
    eco: bool
    dhw_recirculation: bool
    zone1_curve_enabled: bool
    zone2_curve_enabled: bool
    zone1_curve: int
    zone2_curve: int
    fast_dhw: Forcing | None
    forced_tank_heater: Forcing | None
    forced_backup_heater: Forcing | None
    sg_max_hours: int
    compressor_frequency: int
    operating_mode: OperatingMode | None
    fan_speed: int
    expansion_valve: int
    water_inlet_temperature: int | None
    water_outlet_temperature: int | None
    condenser_temperature: int | None
    outdoor_temperature: int | None
    discharge_temperature: int | None
    suction_temperature: int | None
    total_water_outlet_temperature: int | None
    zone2_water_temperature: int | None
    refrigerant_liquid_temperature: int | None
    refrigerant_gas_temperature: int | None
    room_temperature: int | None
    tank_temperature: int | None
    outdoor_current: int
    outdoor_voltage: int
    buffer_tank_upper_temperature: int | None
    buffer_tank_lower_temperature: int | None
    compressor_hours: int
    fault: int
    defrost: bool
    anti_freeze: bool
    oil_return: bool
    thermostat_heating: bool
    thermostat_cooling: bool
    tank_anti_freeze: bool
    sg: bool
    evu: bool
    backup_heater_1: bool
    backup_heater_2: bool
    tank_heater: bool
    internal_pump: bool
    three_way_valve: bool
    external_pump: bool
    return_pump: bool
    mixing_pump: bool
    solar_pump: bool
    alarm: bool
    running: bool
    auxiliary_heat_source: bool
    target_frequency: int
    module_temperature: int | None
    zone1_curve_target: int | None
    zone2_curve_target: int | None
    water_flow: float
    heat_output: float
    settings: Settings
    fault_history: list[int] = field(default_factory=list)
    energy_consumption: int | None = None
    heat_energy: int | None = None

    @property
    def fault_code(self) -> str | None:
        """Return the display code of the current fault."""
        return fault_code(self.fault)

    @property
    def problem(self) -> bool:
        """Return True while a fault is active."""
        return bool(self.fault) or self.alarm

    @property
    def electricity(self) -> Electricity:
        """Return the price signal: EVU overrides SG (register 128)."""
        if self.evu:
            return Electricity.FREE
        return Electricity.NORMAL if self.sg else Electricity.HIGH_PRICE

    @property
    def outdoor_apparent_power(self) -> int:
        """Return outdoor unit voltage x current in VA."""
        return self.outdoor_voltage * self.outdoor_current

    @property
    def cop(self) -> float | None:
        """Return heat output over outdoor unit apparent power.

        None while the compressor stands, no current is measured or a backup
        heater runs: its heat counts in the output but its power does not.
        """
        if (
            not self.compressor_frequency
            or not self.outdoor_apparent_power
            or self.backup_heater_1
            or self.backup_heater_2
        ):
            return None
        return round(self.heat_output * 1000 / self.outdoor_apparent_power, 2)

    @property
    def lifetime_cop(self) -> float | None:
        """Return heat produced over electricity consumed since commissioning."""
        if not self.energy_consumption or self.heat_energy is None:
            return None
        return round(self.heat_energy / self.energy_consumption, 2)


def decode_settings(r: dict[int, int]) -> Settings:
    """Decode the settings registers."""
    p1, p2 = r[210], r[211]

    def power(address: int) -> float | None:
        return r[address] / 10 if address in r else None

    return Settings(
        water_heating_enabled=_bit(p1, 15),
        cooling_enabled=_bit(p1, 9),
        heating_enabled=_bit(p1, 7),
        room_sensor=_bit(p1, 4),
        room_thermostat=_bit(p1, 3),
        smart_grid=_bit(p2, 7),
        double_zone=_bit(p2, 3),
        tw2_sensor=_bit(p2, 6),
        tbt1_sensor=_bit(p2, 1),
        tbt2_sensor=_bit(p2, 12),
        dhw_restart_difference=r[212],
        tank_heater_delay=r[217],
        tank_heater_outdoor_on=decode_signed(r[219]),
        disinfection_temperature=r[220],
        heating_outdoor_max=decode_signed(r[231]),
        heating_outdoor_min=decode_signed(r[232]),
        backup_heater_outdoor_on=decode_signed(r[233]),
        backup_heater_delay=r[235],
        dhw_heat_pump_max_time=r[241],
        curve9_cold_water=r[265],
        curve9_warm_water=r[266],
        curve9_cold_outdoor=decode_signed(r[267]),
        curve9_warm_outdoor=decode_signed(r[268]),
        backup_heater_1_power=power(250),
        backup_heater_2_power=power(251),
        tank_heater_power=power(252),
    )


def decode_status(r: dict[int, int], settings: Settings) -> AquamiStatus:
    """Decode the status registers."""
    power, function, status, outputs = r[0], r[5], r[128], r[129]

    def counter(high: int) -> int | None:
        return r[high] << 16 | r[high + 1] if high in r else None

    return AquamiStatus(
        zone1_room_control=_bit(power, 0),
        zone1=_bit(power, 1),
        hot_water=_bit(power, 2),
        zone2=_bit(power, 3),
        mode_setting=_enum(ModeSetting, r[1]),
        zone1_water_setpoint=r[2] & 0xFF,
        zone2_water_setpoint=r[2] >> 8,
        room_setpoint=r[3] / 2,
        tank_setpoint=r[4],
        disinfection=_bit(function, 4),
        holiday_away=_bit(function, 5),
        silent_mode=_bit(function, 6),
        silent_level=2 if _bit(function, 7) else 1,
        holiday_home=_bit(function, 8),
        eco=_bit(function, 10),
        dhw_recirculation=_bit(function, 11),
        zone1_curve_enabled=_bit(function, 12),
        zone2_curve_enabled=_bit(function, 13),
        zone1_curve=r[6] & 0xFF,
        zone2_curve=r[6] >> 8,
        fast_dhw=_enum(Forcing, r[7]),
        forced_tank_heater=_enum(Forcing, r[8]),
        forced_backup_heater=_enum(Forcing, r[9]),
        sg_max_hours=r[10],
        compressor_frequency=r[100],
        operating_mode=_enum(OperatingMode, r[101]),
        fan_speed=r[102],
        expansion_valve=r[103],
        water_inlet_temperature=decode_temperature(r[104]),
        water_outlet_temperature=decode_temperature(r[105]),
        condenser_temperature=decode_temperature(r[106]),
        outdoor_temperature=decode_temperature(r[107]),
        discharge_temperature=decode_temperature(r[108]),
        suction_temperature=decode_temperature(r[109]),
        total_water_outlet_temperature=decode_temperature(r[110]),
        zone2_water_temperature=decode_temperature(r[111]),
        refrigerant_liquid_temperature=decode_temperature(r[112]),
        refrigerant_gas_temperature=decode_temperature(r[113]),
        room_temperature=decode_temperature(r[114]),
        tank_temperature=decode_temperature(r[115]),
        outdoor_current=r[118],
        outdoor_voltage=r[119],
        buffer_tank_upper_temperature=decode_temperature(r[120]),
        buffer_tank_lower_temperature=decode_temperature(r[121]),
        compressor_hours=r[122],
        fault=r[124],
        fault_history=[r[125], r[126], r[127]],
        defrost=_bit(status, 1),
        anti_freeze=_bit(status, 2),
        oil_return=_bit(status, 3),
        thermostat_heating=_bit(status, 6),
        thermostat_cooling=_bit(status, 7),
        tank_anti_freeze=_bit(status, 9),
        sg=_bit(status, 10),
        evu=_bit(status, 11),
        backup_heater_1=_bit(outputs, 0),
        backup_heater_2=_bit(outputs, 1),
        tank_heater=_bit(outputs, 2),
        internal_pump=_bit(outputs, 3),
        three_way_valve=_bit(outputs, 4),
        external_pump=_bit(outputs, 6),
        return_pump=_bit(outputs, 7),
        mixing_pump=_bit(outputs, 8),
        solar_pump=_bit(outputs, 11),
        alarm=_bit(outputs, 12),
        running=_bit(outputs, 13),
        auxiliary_heat_source=_bit(outputs, 14),
        target_frequency=r[132],
        module_temperature=decode_temperature(r[135]),
        zone1_curve_target=decode_temperature(r[136]),
        zone2_curve_target=decode_temperature(r[137]),
        water_flow=r[138] / 100,
        heat_output=r[140] / 100,
        energy_consumption=counter(143),
        heat_energy=counter(145),
        settings=settings,
    )


class AquamiClient:
    """Read-only client for one heat pump behind a Modbus TCP gateway."""

    def __init__(
        self, host: str, port: int = 502, device_id: int = 1, timeout: float = 5
    ) -> None:
        """Initialize the client."""
        self.host = host
        self._device_id = device_id
        self._client = AsyncModbusTcpClient(host, port=port, timeout=timeout, retries=1)
        self._lock = asyncio.Lock()
        self._settings: Settings | None = None
        self._polls = 0
        self._unsupported: set[int] = set()

    async def close(self) -> None:
        """Close the connection."""
        self._client.close()

    async def _ensure_connected(self) -> None:
        if not self._client.connected and not await self._client.connect():
            raise AquamiError(f"Unable to connect to {self.host}")

    async def _read(self, address: int, count: int) -> list[int]:
        try:
            response = await self._client.read_holding_registers(
                address, count=count, device_id=self._device_id
            )
        except ModbusException as err:
            raise AquamiError(f"Reading registers at {address} failed") from err
        if isinstance(response, ExceptionResponse) and (
            response.exception_code == ILLEGAL_DATA_ADDRESS
        ):
            raise AquamiUnsupportedError(f"Registers at {address} are not supported")
        if response.isError():
            raise AquamiError(f"Reading registers at {address} failed: {response}")
        if len(response.registers) != count:
            raise AquamiError(
                f"Reading registers at {address} returned "
                f"{len(response.registers)} of {count}"
            )
        return response.registers

    async def _read_blocks(
        self, blocks: tuple[tuple[int, int], ...], optional: bool = False
    ) -> dict[int, int]:
        values: dict[int, int] = {}
        for start, count in blocks:
            if start in self._unsupported:
                continue
            try:
                registers = await self._read(start, count)
            except AquamiUnsupportedError:
                if not optional:
                    raise
                _LOGGER.debug("Unit rejects registers %s-%s", start, start + count - 1)
                self._unsupported.add(start)
                continue
            values.update(zip(range(start, start + count), registers, strict=True))
        return values

    async def async_get_identity(self) -> Identity:
        """Return the appliance type and software versions of the unit."""
        async with self._lock:
            await self._ensure_connected()
            appliance_type = (await self._read(200, 1))[0]
            versions = await self._read(130, 2)
        return Identity(
            appliance_type=appliance_type,
            hydraulic_module_version=versions[0],
            controller_version=versions[1],
        )

    async def async_get_status(self) -> AquamiStatus:
        """Return the current state of the unit."""
        async with self._lock:
            await self._ensure_connected()
            if self._settings is None or self._polls % SETTINGS_EVERY == 0:
                registers = await self._read_blocks(SETTINGS_BLOCKS)
                registers |= await self._read_blocks(
                    OPTIONAL_SETTINGS_BLOCKS, optional=True
                )
                self._settings = decode_settings(registers)
            self._polls += 1
            registers = await self._read_blocks(STATUS_BLOCKS)
            registers |= await self._read_blocks(OPTIONAL_STATUS_BLOCKS, optional=True)
            return decode_status(registers, self._settings)
