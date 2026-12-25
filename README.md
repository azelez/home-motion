# Home motion

Detects movement in each room from changes in ordinary Wi-Fi signals. There are no cameras
or microphones, and nothing to wear. Small ESP32 boards measure the signal from your Wi-Fi
access point, a Python app on a Mac turns those measurements into "movement" or "no
movement", and an optional bridge shows the rooms in Google Home.

![The dashboard, showing occupancy, last movement, a timeline and the threshold for two rooms](docs/images/dashboard.png)

*The dashboard, with simulated rooms.*

## Contents

1. [How the detection works](#1-how-the-detection-works)
   - [White paper](docs/whitepaper.md)
2. [How the software runs](#2-how-the-software-runs)
3. [What's in each folder](#3-whats-in-each-folder)
4. [Install, compile and flash](#4-install-compile-and-flash)
5. [Using it](#5-using-it)
6. [Safety protections](#6-safety-protections)
7. [Design decisions and lessons](#7-design-decisions-and-lessons)
8. [If something is wrong](#8-if-something-is-wrong)

---

## 1. How the detection works

Wi-Fi signals bounce around a room. When someone moves, the bounces change, and so does the signal
each board receives. The app measures how much that signal wobbles and compares it with the room's
normal quiet level. Well above normal means movement.

![Wi-Fi reaches the board directly, off a wall, and off a moving person](docs/images/paths.svg)

It detects **movement**, not presence: someone sitting very still is usually missed. It doesn't measure
position, count people, or recognise who is there.

**Read the [white paper](docs/whitepaper.md)** for the full explanation: an introduction to Wi-Fi and
subcarriers, the formulas, the automatic threshold, a real recording, and the limits.

---

## 2. How the software runs

### 2.1 The parts

```mermaid
flowchart LR
    AP["Wi-Fi access point"]
    subgraph Rooms
        B1["ESP32 board, room 1"]
        B2["ESP32 board, room 2"]
    end
    subgraph Mac
        APP["Python app"]
        DATA[("data folder")]
        BR["Google Home bridge (Node.js)"]
    end
    WEB["Dashboard in a browser"]
    GH["Google speaker"]
    AP -- "packets to measure" --> B1
    AP -- "packets to measure" --> B2
    B1 -- "CSI over UDP 5566" --> APP
    B2 -- "CSI over UDP 5566" --> APP
    APP --> DATA
    APP -- "HTTP 8080, this Mac only" --> WEB
    APP -- "room status" --> BR
    BR -- "Matter, UDP 5540" --> GH
```

For simplicity the diagram shows board data going straight to the app. In reality it also
travels through the access point.

### 2.2 From packet to result

```mermaid
sequenceDiagram
    participant App as Python app
    participant AP as Access point
    participant Board as ESP32 board
    App->>Board: "I'm here" broadcast, every 2 s
    loop 25 times a second
        App->>AP: Small packet for the board
        AP->>Board: Delivers it over Wi-Fi
        Note over Board: Measures the CSI of that delivery
        Board->>App: 128 bytes of CSI
    end
    Note over App: Scores 4 times a second and updates the dashboard
```

The board measures the **access point's** transmission, not the Mac's, so the Mac's position
doesn't matter. Each board also pings the router as a second source of packets.

### 2.3 Inside the firmware

The firmware has layers, so the same features (sensing, light control, overheating protection) run on
different hardware. **[Hardware guide](docs/hardware.md)** explains the layers, the supported boards and how
to add your own.

[`motion_node.c`](firmware/main/motion_node.c) does the sensing and runs these parts side by side:

| Part | Job |
|---|---|
| `on_csi` | Called by the Wi-Fi driver for each measured packet. Keeps only packets sent by this access point to this board, then queues them. It never waits, because it runs inside the Wi-Fi task. |
| `sender_task` | Sends queued CSI to the app, plus a status packet once a second |
| `discovery_task` | Listens for the app's broadcast, so the Mac's address can change |
| `check_health` | Reconnects after 15 s without CSI, restarts after 45 s, and slows down after 3 failed restarts. While the light is on, it doesn't restart to fix sensing. |
| `control_task` | Accepts signed restart, update and light commands |

### 2.4 Inside the app

The app uses only Python's standard library. [`server.py`](app/server.py) runs these threads:

| Thread | Job |
|---|---|
| `receive_loop` | Reads board packets and passes them to that board's detector |
| `tick_loop` | Every 0.25 s: updates scores and decisions, and writes logs |
| `traffic_loop` | Sends each online board 25 small packets a second to measure |
| `beacon_loop` | Announces the app to the boards every 2 s |
| Web server | Serves the dashboard and its data, to this Mac only |

### 2.5 Protocol

When a board turns on, it announces itself, so the app finds it within seconds. The app also asks "who's
there?" every minute. Boards send measurements and status over UDP. The app sends signed commands over TCP:
restart, update, switch the light, and read or save the settings stored on the board.

**[Board protocol](docs/protocol.md)** describes every packet and command, and the ports they use.

### 2.6 Security and privacy

- Detection runs entirely on your network. If you add Google Home, Google can see when rooms have movement.
- Restart, update, light and settings commands are signed with a secret key (HMAC-SHA256) and a one-time number, so
  other devices can't send or replay them. A board that can't get online with new firmware
  returns to the previous version, and a board refuses firmware built for other hardware.
- CSI packets are **not** encrypted or signed beyond your Wi-Fi's own protection, so a device on
  the same network could read or fake them.
- `data/` shows when people are home. It stays on the Mac and is excluded from git.

---

## 3. What's in each folder

There are three main folders, one for each program:

| Folder | Runs on | Written in | Job |
|---|---|---|---|
| [`firmware/`](firmware) | ESP32 boards | C | Measures the Wi-Fi signal |
| [`app/`](app) | Mac | Python | Detects movement and shows the dashboard |
| [`google-home/`](google-home) | Mac | JavaScript | Shows the rooms in Google Home |

### `firmware/`: the program on each board

| File | What it does |
|---|---|
| `main/motion_node.c` | Wi-Fi, sensing and remote commands |
| `main/light_control.c`, `thermal_guard.c`, `device.c` | Light, overheating protection, and the task that runs them |
| `main/board.c`, `board.h` | Adaptation layer between features and hardware |
| `main/bsp.h` | What each board's `bsp.c` may provide |
| `main/settings.c`, `schedule.c` | Name, time zone and light schedule stored on the board; its clock |
| `main/Kconfig.projbuild` | Wall switch type: normal switch or push button |
| `boards/<name>/` | One folder per hardware: `bsp.c`, chip settings and optional memory layout |
| `boards/common/` | Code several boards can share, such as temperature sensor maths |
| `main/secrets.example.h` | Template for your Wi-Fi name and password |
| `main/secrets.h` | Your real Wi-Fi details. You create it; never in git. |
| `main/ota_key.h` | Secret key for remote commands. Created by `flash.sh`; never in git. |
| `main/CMakeLists.txt`, `CMakeLists.txt` | Build instructions |
| `sdkconfig.defaults` | Settings shared by all boards: turns on CSI and safe Wi-Fi updates |

### `app/`: detection and dashboard

| File | What it does |
|---|---|
| `detector.py` | The detection described in the [white paper](docs/whitepaper.md), with its tuning values at the top |
| `protocol.py` | Decodes board packets and calculates the normalised strengths |
| `server.py` | Network threads, saved settings, logs, statistics and web server |
| `dashboard.html` | The web page |
| `remote.py` | Sends signed commands: restart, light, settings and firmware updates |
| `simulator.py` | Two fake rooms, for trying the app without boards |
| `__main__.py`, `__init__.py` | Make `python3 -m app` work |

### `google-home/`: the Matter bridge

| File | What it does |
|---|---|
| `bridge.js` | Reads room status from the app and publishes Matter sensors |
| `package.json`, `package-lock.json` | The Matter library and its exact versions |
| `node_modules/` | Installed library; not in git |

### Everything else

| Item | What it is |
|---|---|
| `flash.sh` | Builds the firmware and installs it by USB or Wi-Fi |
| `tests/` | Automatic tests for detection, packets, statistics and signing |
| `docs/whitepaper.md` | How the detection works, in detail |
| `docs/protocol.md` | How boards and the app find each other and talk |
| `docs/hardware.md` | Firmware layers, supported boards, the Shelly, and adding your own hardware |
| `docs/images/` | Pictures used in the README and white paper |
| [`hardware/`](hardware/README.md) | Smart switch PCB design (KiCad), renders, BOM and JLCPCB order files. Prototype, not reviewed or built |
| `data/` | Created by the app: settings, events, scores and Google pairing. Private; not in git. |
| `esp-tools.sparsebundle` | Disk image with the ESP32 compiler. You create it once; not in git. |

---

## 4. Install, compile and flash

### What you need

- A Mac. The app is plain Python, but `flash.sh` and these steps are written for macOS.
- One ESP32 board per room. This was built with the original ESP32 (ESP32-WROOM-32).
- A USB cable that carries **data**. Many charging cables don't.
- Wi-Fi with 2.4 GHz turned on. These boards can't use 5 GHz.
- [Homebrew](https://brew.sh), then: `brew install python git`
- For Google Home only: Node.js 22.13 or newer (`brew install node`)

### 4.1 Python app

There is nothing to compile or install. Try it with fake rooms:

    git clone https://github.com/azelez/home-motion.git
    cd home-motion
    python3 -m app --simulate

Open http://localhost:8080. After about a minute of learning, the rooms take turns showing
movement. Press Ctrl+C to stop it.

Run the tests with `python3 -m unittest tests.test_app`.

### 4.2 ESP32 tools (once)

The firmware is built with Espressif's ESP-IDF 5.5.7. It can't handle spaces in folder names, so
it lives in a disk image that always opens at `/Volumes/esp-tools`. The image grows as needed;
expect a few GB. From the project folder:

    hdiutil create -type SPARSEBUNDLE -size 20g -fs APFS -volname esp-tools esp-tools.sparsebundle
    hdiutil attach esp-tools.sparsebundle -nobrowse
    git clone -b v5.5.7 --depth 1 --recursive --shallow-submodules https://github.com/espressif/esp-idf.git /Volumes/esp-tools/esp-idf
    export PATH="/opt/homebrew/bin:$PATH" IDF_TOOLS_PATH=/Volumes/esp-tools/espressif
    /Volumes/esp-tools/esp-idf/install.sh esp32,esp32c3
    python3 /Volumes/esp-tools/esp-idf/tools/idf_tools.py install cmake ninja

### 4.3 Wi-Fi details (once)

    cp firmware/main/secrets.example.h firmware/main/secrets.h

Open `firmware/main/secrets.h` and enter your Wi-Fi name and password.

### 4.4 Compile and flash the firmware

| Command | What it does |
|---|---|
| `./flash.sh build` | Compiles only |
| `./flash.sh` | Compiles, installs on the connected board, then shows its log |
| `./flash.sh /dev/cu.usbserial-XXXX` | Same, for one board when several are connected |
| `./flash.sh wifi` | Compiles, then updates online boards of that type over Wi-Fi |

Choose the hardware by putting `BOARD=<name>` first, for example
`BOARD=devkit-esp32c3 ./flash.sh build`. Without it, you get `devkit-esp32`, the original ESP32 board. The
[hardware guide](docs/hardware.md) lists the boards. Our own switch PCB is `smart-switch`. **Read [the safety section](#6-safety-protections) before using a Shelly or the switch PCB.**

For each new board:

1. Connect it by USB and run `./flash.sh`. If it stays on `Connecting...`, hold the board's
   **BOOT** button until writing starts.
2. Wait for about 25 `CSI samples/s` in the log. If it shows 0, start the app; the boards rely
   on its packets if the router doesn't answer their pings.
3. Press Ctrl+] to leave the log. Label the board so you don't mix them up.

Boards of the same type use the same firmware. After the first USB flash, update over Wi-Fi with
`./flash.sh wifi` while the app is running. This has worked on both original ESP32 boards. A board that can't
get online with new firmware returns to the previous version by itself.

Keep `firmware/main/ota_key.h`. Without it, boards need a USB flash before they accept commands again.

### 4.5 Google Home bridge (optional, trial)

Install it once, then run it alongside the app:

    cd google-home
    npm ci --ignore-scripts
    node bridge.js

To add it to Google Home:

1. In the [Google Home Developer Console](https://console.home.google.com/projects), signed in with the
   same account as your Google Home app, create a project with a Matter integration. Use Test VID
   `0xFFF1` and product ID `0x8000`.
2. Unplug your Google speaker for 10 seconds so it picks up the registration.
3. In the Google Home app, add a Matter device and **scan the QR code** that the bridge prints.
   Typing the setup code failed when this was set up.

The bridge announces itself on the `en0` network connection. If your Mac's Wi-Fi has another name,
run `BRIDGE_INTERFACE=en1 node bridge.js`. To show only some rooms, add their names:
`node bridge.js "Kitchen"`.

Each room appears as a motion sensor, a contact sensor (open means movement) and a read-only plug
(on means movement), because it isn't certain yet which one Google answers questions about.

---

## 5. Using it

1. Place each board 1 to 1.5 m off the floor, so people walk **between it and the access point**.
   Keep it away from fans. Any USB charger can power it.
2. Run `python3 -m app` and open http://localhost:8080. If macOS asks, allow local network access.
3. Click a room's name to change it. Boards with newer firmware store the name themselves, so it survives a
   new Mac or a reinstall. The last 4 characters of the board's address are shown
   beside it. To see which board is which, unplug one.
4. Let it learn for about a minute, ideally with nobody moving. If you move a board or large
   furniture, allow up to 25 minutes.

| On the page | Meaning |
|---|---|
| Green or red light | Whether the board is connected and sending usable data |
| Occupied, last 30 min | Share of the time with movement in the previous 30 s; time without data is left out |
| Timeline | The same, in 30-second bars. Striped means no data. |
| Signal now, Threshold | The live score and the level it must pass |
| Automatic threshold | Untick it to set your own. Lower is more sensitive. |
| Light, Turn on/off | Only for boards with a light. On the original ESP32 boards, the light is their blue LED. Disabled while the overheating protection keeps the light off. |
| Light schedule | Only for boards with a light. Opening it reads the schedule from the board; **Save to board** stores it there. |

The app and bridge stop when you close them or the Mac sleeps. The logs in `data/` aren't cleaned
up automatically. Before unplugging an external drive that holds the tools, run
`hdiutil detach /Volumes/esp-tools`.

---

## 6. Safety protections

These matter most for boards that switch a light, such as the Shelly.

> **Mostly not proven yet:** signed commands, refused updates and the light's own task have worked on the
> original ESP32 boards, using their LED as the light. Overheating protection, the wall switch and crash
> handling have only passed checks on a Mac, and nothing has been tested on a real relay board. This isn't safety-certified firmware and
> doesn't replace a fuse, a circuit breaker or an electrician.

**Heat and hardware faults**

| Risk | Protection |
|---|---|
| The device overheats | The light goes off after 3 readings in a row, one per second, at 80 °C or more. It can be switched on again at 65 °C or less. |
| The temperature sensor fails | Treated as overheating: the light goes off after 5 failed readings in a row |
| The pins or sensor can't be set up at start | The light is kept off |
| The light comes back on unexpectedly | After a protection trips, the light stays off until someone turns it on, or the schedule does once the protection allows it |
| The schedule switches on while unsafe | The board refuses, as it does for any request |

**Software faults and power cuts**

| Risk | Protection |
|---|---|
| Wi-Fi, the Mac or the app stops working | The light has its own task, so the wall switch keeps working |
| The light's task hangs | A watchdog restarts the board after 10 seconds |
| The firmware keeps crashing | After 3 crashes, only the light and its overheating protection run |
| Power returns after a cut | The light stays off |
| A restart disturbs the light | Its state is remembered, the relay is held during planned restarts, and the board won't restart to fix sensing while the light is on |
| Electrical noise from the wall switch | A change counts only after 50 ms without another change |

**Commands and updates**

| Risk | Protection |
|---|---|
| Another device on the network sends commands | Commands need a secret key and can't be replayed |
| An update is damaged or built for other hardware | The board checks it and refuses it |
| An update can't get online | The board returns to the previous version |
| Settings are damaged or out of range | The board refuses them, and ignores stored settings that fail the same check |
| A Shelly is flashed by mistake | `flash.sh` requires a backup of that exact device and asks you to type the board name |

**What isn't covered**

- Current isn't measured, so there is no overload or short-circuit protection.
- The firmware can't tell if the relay is stuck on. In that case, overheating protection can't cut the power.
- The temperature limits are estimates, and the sensor measures the device, not the wiring or the lamp.
- While a board's light is on, it doesn't restart itself to fix sensing, so sensing can stay down until the
  light is off.
- The original ESP32 boards use their LED as a stand-in light. They have no temperature sensor, so there is no overheating protection; never connect a relay to them.
- Anyone using the Mac can switch the light or change its schedule from the dashboard.
- A schedule can switch the light on when nobody is home.
- Announcements, status and measurements aren't signed, so a device on the network could fake them. Commands are signed.

Details are in the [hardware guide](docs/hardware.md), including the steps for
[working on a Shelly safely](docs/hardware.md#5-shelly-1-mini-gen3-experimental).

---

## 7. Design decisions and lessons

| Decision | Why |
|---|---|
| Separate ESP32 boards | Home routers rarely give access to CSI. The router acts only as the transmitter. |
| Custom firmware | The project that inspired this, [RuView](https://github.com/ruvnet/ruview), didn't support the original ESP32. |
| Detection on the Mac, not the boards | The method can change without reflashing, and recordings can be replayed to compare ideas. |
| The app sends the packets to measure | One board stopped receiving any answers to its pings from the router, so it had nothing to measure. Sending packets from the Mac fixed it. |
| Start CSI after Wi-Fi | Turning CSI on before `esp_wifi_start()` made the first firmware crash and restart in a loop. |
| Learn per access point | Boards on a mesh network switch access points, which made a single calibration invalid. |
| Quiet level, not average | See [the white paper](docs/whitepaper.md#5-the-automatic-threshold). |

---

## 8. If something is wrong

| You see | Try |
|---|---|
| `No board found` when flashing | Use another USB cable or port. If that fails, the board's CP210x or CH340 driver may be missing. |
| `port is busy` when flashing | Another terminal is showing that board's log. Press Ctrl+] there. |
| `Wi-Fi disconnected (reason 201)` | The network wasn't found on 2.4 GHz |
| Reason 15, 202 or 204 | Usually a wrong password |
| Log says the app is not found | Start the app on the same network, not a guest network or VPN. Otherwise set `SERVER_IP` in `secrets.h` and flash again. |
| "No usable signal" | Check the app is running, then move the board closer to the access point. |
| "Learning" | The board is new or joined another access point. Wait a minute. |
| False alarms | Move the board away from fans and appliances, or raise the threshold. |
| Movement is missed | Put the board where people cross its path to the access point, or lower the threshold. |
| Google Home shows a new room as offline | Unplug the Google speaker for 10 seconds. |

## Further reading

- [ESP-IDF Wi-Fi guide, including CSI](https://docs.espressif.com/projects/esp-idf/en/v5.5.7/esp32/api-guides/wifi.html)
- [matter.js](https://github.com/matter-js/matter.js), the library behind the Google Home bridge
