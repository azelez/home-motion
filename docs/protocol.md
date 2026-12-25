# Board protocol

How boards and the Mac app find each other and talk. Use it to write another app, or firmware for new
hardware. The C structs are in [`motion_node.c`](../firmware/main/motion_node.c),
[`schedule.h`](../firmware/main/schedule.h) and [`settings.h`](../firmware/main/settings.h); the Python side
is in [`protocol.py`](../app/protocol.py) and [`remote.py`](../app/remote.py). Both sides must match.

> **Tested** on two original ESP32 boards: announcements, reading and saving settings, light commands, a schedule
> and Wi-Fi updates. Not yet tested on an ESP32-C3 or Shelly.

All numbers are little-endian. Text fields are UTF-8, padded with zero bytes.

## 1. Ports

| Port | Direction | Use |
|---|---|---|
| UDP 5566 | Board to app | Announcements, measurements and status |
| UDP 5567 | App to boards | "Send your data here", "Who's there?", and packets to measure |
| TCP 5568 | App to board | Signed commands: restart, update, light, read and save settings |

## 2. Discovery

```mermaid
sequenceDiagram
    participant Board
    participant App
    Note over Board: Turns on, gets an IP address
    Board->>App: Announcement (broadcast, 3 times, 1 s apart)
    App->>Board: Reads its settings (TCP 5568)
    App-->>Board: "HOME-MOTION-APP" every 2 s (broadcast)
    Note over Board: Now knows where to send data
    Board->>App: Measurements and status
    App-->>Board: "HOME-MOTION-WHO" at start, then every minute
    Board->>App: Announcement
```

- **Announcement:** a board sends one three times after it gets an IP address, so the app finds it within
  seconds of being turned on, even before any measurements. It goes to the broadcast address, and also
  straight to the app if the board already knows where the app is.
- **"Who's there?":** the app broadcasts `HOME-MOTION-WHO` when it starts and every minute. Every board
  answers with an announcement, so an app started later still finds boards that are already running.
- **"Send your data here":** the app broadcasts `HOME-MOTION-APP` every 2 seconds. Boards send measurements to
  whichever address it came from, unless `SERVER_IP` is set in `secrets.h`.

### Announcement (112 bytes)

| Field | Bytes | Meaning |
|---|---|---|
| magic | 4 | `HMH1` |
| version | 1 | 1 |
| mac | 6 | The board's address |
| flags | 1 | Same as in the status packet (section 3) |
| board | 24 | Hardware type, a folder name in `firmware/boards/` |
| firmware | 32 | Firmware version |
| name | 40 | The name stored on the board; empty if none |
| uptime_ms | 4 | Time since the board started |

## 3. Measurements and status

Each packet is a 34-byte header plus a body.

| Field | Bytes | Meaning |
|---|---|---|
| magic | 4 | `HMC1` |
| mac | 6 | Which board |
| bssid | 6 | Which access point |
| rssi, channel, flags, reserved | 1 each | Radio details |
| seq | 4 | Packet counter |
| uptime_ms | 4 | Time since the board started |
| dropped | 4 | Packets it couldn't send |
| csi_len | 2 | Body size: 128 for a measurement, 38 for status (12 from older firmware) |

A **measurement** body is 128 bytes of CSI: 64 subcarriers, each a signed imaginary and real byte.

A **status** body, once a second:

| Field | Bytes | Meaning |
|---|---|---|
| frames | 4 | CSI frames received |
| replies | 4 | Ping replies from the router |
| reset_reason | 1 | Why the board last started |
| restarts | 1 | Self-restarts since sensing last worked |
| reconnects | 2 | Self-reconnects since start |
| board | 24 | Hardware type (missing from older firmware) |
| flags | 1 | 0x01 has a relay, 0x02 light on, 0x04 light kept off for safety, 0x08 temperature valid, 0x10 temperature sensor failed |
| celsius | 1 | Device temperature, signed |

## 4. Commands

Commands use TCP port 5568, one command per connection:

1. The board sends a random 16-byte number.
2. The app sends a 69-byte command, then any data the command carries.
3. The board answers `OK` or `NO`, then any reply data.

| Field | Bytes | Meaning |
|---|---|---|
| command | 1 | One letter, see below |
| size | 4 | Bytes of data that follow; for `L`, 1 = on and 0 = off |
| sha256 | 32 | SHA-256 of the data that follows |
| hmac | 32 | HMAC-SHA256, keyed with `OTA_KEY` from `ota_key.h`, of the random number followed by the 37 bytes above |

Without the key, nobody can send commands, and the random number stops a recorded command from being sent again.

| Command | Data sent | Reply after `OK` | What it does |
|---|---|---|---|
| `R` | none | none | Restart |
| `U` | firmware image | none | Update the firmware, then restart. Refused if built for other hardware. |
| `L` | none | none | Switch the light. Refused if there is no relay, or to switch on while it is kept off for safety. |
| `G` | none | settings message | Read the settings stored on the board |
| `S` | settings message | none | Save settings on the board, and set its clock if needed |

Older firmware answers `NO` to commands it doesn't know.

### Settings message (158 bytes)

| Field | Bytes | Meaning |
|---|---|---|
| unix_time | 4 | Seconds since 1970 (UTC). For `S`: the app's clock, which sets the board's clock if it is unset or more than 30 s off. For `G`: the board's clock, 0 if not set. |
| version | 1 | 1 |
| name | 40 | The board's name, at most 39 bytes |
| time zone | 48 | POSIX rule, such as `CET-1CEST,M3.5.0,M10.5.0/3`; empty means UTC. The app sends the Mac's. |
| count | 1 | Number of scheduled times, at most 16 |
| rules | 64 | 16 rules of 4 bytes; those after `count` are ignored |

Each rule:

| Field | Bytes | Meaning |
|---|---|---|
| days | 1 | Bit 0 = Sunday, bit 1 = Monday, … bit 6 = Saturday |
| minute | 2 | Minutes after midnight, local time (0 to 1439) |
| on | 1 | 1 = switch on, 0 = switch off |

The board refuses settings that break these limits. If two rules share a day and minute, the later one wins.
