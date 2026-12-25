# Hardware guide: one firmware, different boards

How the firmware supports different hardware, which boards it supports, and how to add your own.
Installation and everyday use are in the [README](../README.md).
All protections, and what they don't cover, are listed in its [safety section](../README.md#6-safety-protections).

> **Status (2026-12-17):** tested on the two original ESP32 boards: sensing, Wi-Fi updates, announcements,
> names stored on the board, the light button and a schedule switching the LED on by itself.
> **Not tested on real hardware:** the ESP32-C3 and Shelly builds, the wall switch and overheating protection.
> Those passed checks on a Mac only.

## 1. The layers

The firmware has layers, so the same features run on different hardware:

```mermaid
flowchart TB
    F["Features: motion_node.c, light_control.c, thermal_guard.c, device.c"]
    A["Adaptation layer: board.h, board.c"]
    B["Board support package (BSP): boards/NAME/bsp.c"]
    H["Pins, relay, switch, temperature sensor"]
    F -- "switch the relay, read the switch" --> A
    A -- "uses what this board has" --> B
    B --> H
```

Features never mention pins. If a board has no relay or sensor, the adaptation layer handles it.

| File | Job |
|---|---|
| [`light_control.c`](../firmware/main/light_control.c) | Relay, wall switch, device button and remote requests |
| [`thermal_guard.c`](../firmware/main/thermal_guard.c) | Keeps the light off if the device is too hot or its sensor fails. It never switches the light back on by itself. |
| [`device.c`](../firmware/main/device.c) | Runs both in their own task, started before Wi-Fi, so the wall switch works without Wi-Fi or the app. Keeps the light's state through restarts, but not power cuts. After 3 crashes, only the light runs. |

The contract between the two lower layers is [`bsp.h`](../firmware/main/bsp.h): a list of functions, such as
"switch the relay" and "read the temperature", that a board fills in or leaves out. Features call
[`board.h`](../firmware/main/board.h) instead.

## 2. Choosing the board

Each folder in [`firmware/boards/`](../firmware/boards) is one type of hardware. Put its name in `BOARD`:

    BOARD=shelly-1-mini-gen3 ./flash.sh build

| Board | Hardware | Status |
|---|---|---|
| `devkit-esp32` (default) | Original ESP32 USB board. Its blue LED (GPIO2) stands in for the light and its BOOT button is the device button. No wall switch or temperature sensor. | Sensing, Wi-Fi updates, board announcements and stored names work on real boards |
| `devkit-esp32c3` | ESP32-C3 USB board. An LED on GPIO4 acts as the light and a switch from GPIO5 to GND as the wall switch. | Compiled only |
| `smart-switch` | Our own in-wall switch PCB ([hardware/](../hardware/README.md), rev A and B). Relay on GPIO4, the rocker presses SW3 on GPIO5 (a push button: each press switches the light), green LED on GPIO3 follows the light, BOOT is the device button. No temperature sensor on the board: the chip's own temperature is used, with estimated limits (80/65 °C). | Compiled only. The PCB hasn't been built. Program it through the Tag-Connect pads **only with mains disconnected**. |
| `shelly-1-mini-gen3` | Shelly 1 Mini Gen3 | Compiled only. Read [the safety section](#5-shelly-1-mini-gen3-experimental) first. |

Each board type has its own build folder, so switching between them is safe.

## 3. How the light behaves

| Situation | What is meant to happen |
|---|---|
| Wall switch flipped | The light changes, even without Wi-Fi, the Mac or the app |
| Switch already closed at power-up | Nothing, until it is flipped |
| Device button pressed | The light changes |
| Dashboard button | Sends a signed command, so other devices can't switch the light |
| Software restart or update | The light keeps its state |
| Power cut | The light stays off afterwards |
| No sensing signal | The board reconnects, but won't restart to fix sensing while the light is on |
| Scheduled time | The light switches, even without the Mac (see section 3.1) |
| Three crashes in a row | Only the light runs, without Wi-Fi or sensing. After 30 minutes it tries a normal start, once the light is off. |

### 3.1 Name and schedule stored on the board

Each board stores its name, time zone and up to 16 scheduled times in its own flash memory. Any board stores
its name; only boards with a relay use the schedule.

- **Name:** when the app finds a board, the name stored on the board wins. If it has none, the app stores
  its name there. Renaming on the dashboard updates the board too.
- **Schedule:** open **Light schedule** on a board's card. The page reads what the board holds, not a copy on
  the Mac. Each time has days, a time and "turn on" or "turn off". **Save to board** stores it, then reads it
  back to show what the board now holds.
- **Clock:** the board gets the time from the internet (`pool.ntp.org`), or from the app whenever it saves
  settings. It follows the Mac's time zone, including daylight saving. After a power cut the board has no
  time until one of those is available. Until then the schedule doesn't run.
- **Missed times:** a scheduled time acts only at that minute. If the board was off or had no clock then, it
  doesn't catch up later.

The commands are described in the [board protocol](protocol.md).

For a push button instead of a normal wall switch, replace `CONFIG_LIGHT_SWITCH_ROCKER=y` with
`CONFIG_LIGHT_SWITCH_MOMENTARY=y` in the board's `sdkconfig.defaults`.

On the dashboard, boards with a relay show the light's state, an on/off button and, if they have a
sensor, the temperature.

A board refuses Wi-Fi updates built for another board type, because the wrong pins could be driven.
`./flash.sh wifi` also skips boards of other types.

## 4. Overheating protection

| Event | Result |
|---|---|
| Three readings in a row at or above the limit (one per second) | Light off |
| Five failed sensor readings in a row | Light off, because overheating could go unnoticed |
| Cooled to the lower limit, or the sensor works again | Switching on is allowed, but the light stays off until someone turns it on |

Each board sets its own limits in `bsp.c`. Both relay boards currently use 80 °C and 65 °C. These are
**estimates**, not the manufacturer's values. A board without a sensor has no overheating protection.

## 5. Shelly 1 Mini Gen3 (experimental)

> **Danger:** disconnect the device from mains completely before opening or wiring it. Its pins can
> carry mains voltage. Use a **3.3 V** USB-serial adapter. This firmware hasn't run on a real Shelly, isn't
> safety certified, and its temperature limits (off at 80 °C, allowed again at 65 °C) are estimates. Don't
> install it in a wall until it has been tested on the bench and the installation checked by an electrician.

Try `devkit-esp32c3` with an LED first; it runs the same light and protection code at low voltage.

1. Connect the adapter's TX to the Shelly's RX, RX to TX, plus 3.3 V and GND. Hold BootSEL to GND while powering it.
2. Run `BOARD=shelly-1-mini-gen3 ./flash.sh check`. It changes nothing: it shows the security settings and
   copies the original software to `data/backups/`.
3. Continue only if `SECURE_BOOT_EN` is `False` and `SPI_BOOT_CRYPT_CNT` is `Disable`.
4. Power it up in the same way again and run `BOARD=shelly-1-mini-gen3 ./flash.sh`. It stops if there is no
   backup of that device, and asks you to type the board name.
5. Still on 3.3 V, check in the log that the board name is right, then that the temperature on the dashboard is
   realistic and rises when the device is warmed.

The [pin numbers](https://devices.esphome.io/devices/Shelly-1-Mini-Gen3) are community findings, not Shelly's.

## 6. Adding your own hardware

1. Copy the closest folder in `firmware/boards/` and give it a short name (up to 23 characters: a-z, 0-9, -).
2. In `bsp.c`, change the pins and fill in only the functions your hardware has. Leave out the rest.
3. In `sdkconfig.defaults`, set the chip, flash size and switch type.
4. If it's a product whose software you're replacing, or it uses mains, add `BEFORE_FLASHING.txt`.
   `flash.sh` then requires a backup and confirmation.
5. Run `BOARD=<name> ./flash.sh build`. The features don't change.
