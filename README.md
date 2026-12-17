# openmediavault-fancontrol

A generic PWM fan control plugin for **OpenMediaVault 8**. It discovers fans
and temperature sensors through the standard Linux **hwmon** and **thermal**
sysfs interfaces, so it works on a Raspberry Pi 5 with the Active Cooler as
well as on other boards that expose PWM fan channels via hwmon.

It replaces the earlier `openmediavault-fanctl` plugin and automatically
migrates its OMV configuration to the new plugin namespace.

## Features

- **Services → Fan Control** page:
  - Manual: fixed fan speed (0–100 %).
  - Automatic: temperature curve with interpolation and 2 °C hysteresis.
  - Select which discovered PWM fan channel and temperature sensor to use,
    or leave both on auto-detect.
  - Live readout: temperature, RPM, PWM, active mode, selected hardware and
    active sensor.
- **Dashboard widget "CPU Fan"**: temperature, RPM, PWM and mode.
- **Generic hardware discovery**:
  - Fans: any `/sys/class/hwmon/hwmon*/pwmN` channel (prefers `pwmfan`).
  - Temperatures: thermal zones and hwmon `tempN_input` sensors (prefers a
    CPU/SOC sensor).
- **`/usr/sbin/fanctl` CLI** (`status`, `discover`, `set`, `auto`, `reset`).
- **`fanctl.service`**: applies the saved setting at boot and runs the
  selected control mode.
- **Safety**:
  - If the temperature sensor cannot be read in automatic mode, the fan goes
    to 100 %.
  - If the selected fan is controlled by a kernel thermal cooling device (for
    example the Pi 5 `pwm-fan`), the active trip points are moved to a 95 °C
    safety backstop while fanctl runs; the critical shutdown trip is left
    untouched. Original trip points are restored on stop/reset/reboot.
  - PWM is re-applied if the kernel or firmware changes it behind fanctl's
    back.
- **Tested backend** with unit tests for discovery, curve calculation, config
  handling and thermal trip handling.

## Supported hardware

- Any hwmon PWM channel exposing writable `pwmN` (and optional
  `pwmN_enable`, `fanN_input`).
- Temperature sensors exposed through `/sys/class/thermal/thermal_zone*` or
  hwmon `tempN_input`.
- The Raspberry Pi 5 `pwmfan` channel (Active Cooler / fan header) is
  supported including its kernel thermal governor handling.
- Boards that only expose fans through `/sys/class/pwm` (raw PWM chip
  interface) are not handled by this plugin.

## Build and test

```sh
# run unit tests and build the .deb into dist/
./build.sh

# run tests only
python3 -m unittest discover -s tests -p 'test_*.py' -v

# build without running tests
./build.sh --skip-tests
```

Output: `dist/openmediavault-fancontrol_<version>_all.deb`.

## Install

```sh
sudo apt install ./dist/openmediavault-fancontrol_1.0.0-1_all.deb
```

Then reload the browser and open **Services → Fan Control**. On a fresh
install the default mode is automatic (30 % at ≤ 50 °C up to 100 % at
≥ 80 °C, 5 s interval) with auto-detected hardware.

### Replacing openmediavault-fanctl

The package declares `Conflicts`, `Replaces` and `Provides:
openmediavault-fanctl`. The config database migration copies the old
`/config/services/fanctl` values into `/config/services/fancontrol`
(`mode`, `percent`, temperature thresholds, speeds and interval), so the
existing curve is preserved. The new `fan` and `temp_source` fields default
to `auto`.

## Configuration

| Key | Default | Description |
| --- | --- | --- |
| `MODE` | `auto` | `manual` or `auto` |
| `PERCENT` | `50` | Manual fan speed in % (0–100) |
| `TEMP_LOW` | `50` | Temperature (°C) for minimum speed |
| `TEMP_HIGH` | `80` | Temperature (°C) for maximum speed |
| `SPEED_LOW` | `30` | Minimum speed (%) |
| `SPEED_HIGH` | `100` | Maximum speed (%) |
| `INTERVAL` | `5` | Update interval (seconds) |
| `FAN` | `auto` | Fan selector, e.g. `pwmfan/pwm1` |
| `TEMP_SOURCE` | `auto` | Sensor selector, e.g. `thermal:cpu-thermal` |

With the default automatic curve the fan stays at 30 % up to 50 °C, ramps
linearly to 100 % at 80 °C, and only reduces speed after temperature drops by
2 °C.

Runtime config lives at `/etc/fanctl.conf`. The OMV UI and the CLI both write
this file.

## Command line

```sh
sudo fanctl status              # human-readable status
sudo fanctl status --json       # JSON status (used by the OMV RPC service)
sudo fanctl discover            # list detected PWM fans and sensors
sudo fanctl discover --json     # machine-readable discovery
sudo fanctl 40                  # manual, fixed 40 %
sudo fanctl set 40              # same as above
sudo fanctl auto                # automatic temperature curve
sudo fanctl reset               # clear config and stop the service
sudo fanctl restore-thermal     # restore kernel thermal trip points
```

## Remove

```sh
sudo apt purge openmediavault-fancontrol
sudo reboot   # returns the fan to the kernel/firmware default curve
```

## Notes

- 0 % stops the fan. Keep the minimum at 20 % or more under sustained load.
- The Pi 5 pwm-fan driver also registers the fan as a kernel thermal cooling
  device. fanctl raises active trip points for that fan to a 95 °C safety
  backstop while running and restores them when stopped; the critical 110 °C
  thermal shutdown trip is never modified.
- On boards where the kernel thermal governor is not tied to the hwmon fan
  channel, only the `pwmN_enable=1` manual mode request and PWM re-assertion
  are applied.
- If the configured fan selector is not found at startup, the service exits
  without controlling anything; use `auto` or select a detected fan in the UI.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
