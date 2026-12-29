# Rotenso Aquami Modbus for Home Assistant

Home Assistant integration for **Rotenso Aquami** air to water heat pumps, read over Modbus RTU through a Modbus TCP gateway on the hydraulic module's RS485 port (H1/H2). The heat pump becomes a device with native Home Assistant sensors: water, refrigerant, tank and outdoor temperatures, set points and climate curve, compressor frequency, water flow, heat output, outdoor unit current and voltage, pumps, heaters, defrost, smart grid signal and fault codes with their meaning.

The integration is **read-only**. It never writes a register, so it can poll the heat pump next to another Modbus master (a building automation controller, for example) that keeps control of it. This also matters for the unit itself: writing its parameter registers switches it off. The gateway must support several TCP clients and keep their requests apart.

Developed and tested with an Aquami Split (outdoor AQS100X1o, hydraulic module AQS100X13i, R32, hydraulic module software 6, wired controller 71) at 9600 8N1 behind a Waveshare RS232/485/422 TO POE ETH (B) gateway. Aquami units are built on the Midea M-thermal platform; other units with the same wired controller Modbus table may work but are untested.

## Support

If this integration helps you see your heat pump in Home Assistant, you can support further development and maintenance:

[![Buy Me A Coffee](https://buymeacoffee.com/assets/img/custom_images/orange_img.png)](https://buymeacoffee.com/kpucynski)

Every coffee helps cover the time spent reading Modbus tables, testing on real units, and keeping the integration up to date. Thank you!

## Features

- Temperatures: outdoor (T4), water inlet and outlet of the plate heat exchanger, total water outlet behind the backup heater (T1), hot water tank (T5) and compressor discharge. Suction, condenser, refrigerant liquid and gas and inverter module temperatures are disabled by default.
- Set points: zone 1 water set point, the water target the climate curve calculates now, the climate curve number and the hot water tank set point.
- Operating mode (off, cooling, heating), mode selected on the controller (auto, cool, heat) and the fast hot water state (not forced, forced on, forced off).
- Electricity consumption and heat produced (kWh), the unit's own lifetime counters, ready for the Energy dashboard.
- COP: live, heat output divided by outdoor unit apparent power, and lifetime, heat produced divided by electricity consumed.
- Compressor frequency, fan speed, water flow (m³/h), heat output (kW), compressor operating time, outdoor unit current, voltage and apparent power (voltage × current).
- Power binary sensors for zone 1 and hot water; running, compressor, defrost, backup heater, tank heater, internal, external and hot water return pumps, the 3-way valve SV1, climate curve, silent mode, ECO, disinfection, hot water recirculation and anti-freeze.
- Electricity price signal from the SG and EVU inputs (free, normal, high price) when smart grid is enabled.
- Fault: the current fault as the code shown on the controller with its meaning (for example `E8: Water flow failure`), and a problem binary sensor with the code, raw value and the last three faults as attributes.
- Disabled by default, for diagnostics: the three previous faults, forced tank and backup heater states, compressor target frequency, expansion valve opening, and installer settings (hot water restart difference and heat pump time limit, disinfection temperature, tank and backup heater delays and outdoor temperatures, heating outdoor limits, backup and tank heater powers, the four points of the custom curve 9, and whether hot water, heating, cooling and smart grid are enabled).
- Entities for hardware the installer settings mark as absent are not created: room temperature (Ta) and room set point, zone 2, Tw2 and buffer tank sensors (Tbt1, Tbt2), room thermostat requests, and the electricity signal without smart grid. The lower buffer tank sensor (Tbt2) is also created when it is not enabled on the controller but its register holds a reading.

Diagnostics download. The heat pump is polled every 30 seconds.

## Requirements

- Home Assistant 2026.11.0 or newer.
- A Modbus TCP gateway on the heat pump's RS485 bus (H1/H2 terminals of the hydraulic module, 9600 8N1), reachable from Home Assistant (port 502 by default).
- The Modbus address of the hydraulic module, set with its DIP switches.

## Installation

### HACS

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=kpucynski&repository=ha-rotenso-aquami&category=integration)

1. In HACS, open the menu in the top right and select **Custom repositories**.
2. Add `https://github.com/kpucynski/ha-rotenso-aquami` with type **Integration**.
3. Search for **Rotenso Aquami Modbus**, download it, and restart Home Assistant.

### Manual

Copy `custom_components/rotenso_aquami` into the `custom_components` folder of your Home Assistant configuration directory and restart Home Assistant.

## Configuration

[![Open your Home Assistant instance and start setting up the integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=rotenso_aquami)

Go to **Settings → Devices & services → Add integration**, search for **Rotenso Aquami Modbus**, and enter:

| Field | Default | Description |
| --- | --- | --- |
| Host | | IP address or hostname of the Modbus TCP gateway |
| Port | 502 | Modbus TCP port |
| Modbus device ID | 1 | Modbus address of the hydraulic module (DIP switches) |

Setup checks that the device reports itself as an air to water heat pump (register 200).

## Known limitations

- Read-only: modes, set points, hot water and on/off cannot be changed from Home Assistant.
- The unit reports temperatures in whole degrees Celsius.
- The unit reports no serial number, so it is identified by gateway address and Modbus device ID. After changing either, remove and add the integration again.
- Entities follow the installer settings read at setup. After enabling a room sensor, a buffer tank sensor, a second zone or smart grid on the controller, reload the integration.
- Buffer tank: the upper sensor (Tbt1, port CN24) has to be enabled on the controller under **For serviceman → Input define**. Owners of single units report that the lower one (Tbt2, port CN16) cannot be switched on or works in a cascade only. Whether such a unit still reports its temperature in register 121 is not verified; without a reading there is no entity.
- Installer settings are read on the first poll and then every 5 minutes.
- Heat output is the unit's own figure (register 140, "ability of hydraulic module"). It agrees with water flow × temperature difference on the test unit.
- Outdoor unit apparent power is voltage × current with 1 A resolution, not a measured active power; use an energy meter for consumption.
- Live COP is an estimate: apparent power is at least the active power, the indoor unit and pumps are not included, and the 1 A resolution makes it jump at low load. It is unknown while the compressor stands, no current is measured or a backup heater runs (its heat is in the output, its power is not). For trends, use the lifetime COP or a statistics helper over the live one.
- Energy counters (registers 143-146) and heater powers (247-254) exist only in newer controller editions; on older ones the integration skips them and creates no entities for them. The Aquami manual gives no unit for the counters; kWh follows the Midea MDV table of the same platform (R290 units count in 0.01 kWh and are not supported) and matches the test unit (lifetime consumption 30 563 kWh, heat 91 049 kWh after 18 510 compressor hours).
- Not exposed: high and low pressure (116/117 read a constant 2100 kPa on the test unit) and DC bus values (scaling unclear in the manual).

## Protocol

Based on chapter 8 "Modbus mapping table" of the Rotenso Aquami wired controller manual (Rotenso Reni R14 edition, with the fault code table on pages 59-60). All values are holding registers read with function 03. The integration reads five blocks every poll (0-10, 100-119, 120-122, 124-140, 143-146) and five blocks of settings every 5 minutes (200-219, 220-235, 240-246, 247-254, 265-268), never more than 20 registers per request, and skips the reserved registers 123, 236 and 239. A poll with settings took 0.8 s at 9600 baud on the test unit.

## Removal

Remove the integration under **Settings → Devices & services**, then remove the repository in HACS.
