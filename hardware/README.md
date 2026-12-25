# Smart switch hardware (hardware/) (WiFi motion-sensing light switch)

ESP32-C3 in-wall light switch for US single-gang boxes. WiFi CSI motion sensing, relay output, and a manual button (SW3) pressed by the Decora rocker.

> **Prototype, not reviewed.** These boards switch 120 VAC mains and have only been checked in KiCad (DRC and netlist). Nothing has been built or tested. Have a qualified engineer review the mains section before powering one. The 2.4 mm mains-to-low-voltage spacing is basic insulation, not UL reinforced.

## Revisions

| | Rev A | Rev B |
|---|---|---|
| Board | 46 x 70 mm | 40 x 40 mm |
| Depth behind plate | about 23 mm | about 19.5 mm |
| Relay | Omron G5LE (5 A board limit) | Omron G5NB, 5 A |
| ESP32 | ESP32-C3-MINI-1 (PCB antenna) | ESP32-C3-MINI-1U (U.FL, external 2.4 GHz antenna) |
| Fuse | Bel MRT 500 mA, 250 V, through-hole | Littelfuse 451 1 A SMD, **125 V (US only)** |
| Surge protector (MOV) | Yes | **No.** Check the IRM-03-5 surge rating. |
| Programming | 6-pin header (not fitted) | Tag-Connect TC2030 pads |
| Checks | DRC 0 errors, 98/98 connections | DRC 0 errors, 96/96 connections |

Both revisions use the same circuit and the same firmware pins:

| GPIO | Function |
|---|---|
| GPIO4 | Relay drive |
| GPIO5 | Button SW3 |
| GPIO3 | LED |
| GPIO18/19 | USB |

Firmware: build with `BOARD=smart-switch ./flash.sh build` (board files in `firmware/boards/smart-switch/`, details in [docs/hardware.md](../docs/hardware.md)). Compiled only; never program or connect USB while mains is connected.

Power comes from a Mean Well IRM-03-5 module. A neutral wire is required.

## Folders

- `rev-a/`, `rev-b/`: schematic PDF, PCB images, 3D views, BOM, fab package for a US assembler, JLCPCB Gerbers/BOM/CPL, KiCad project (`kicad/`, open in KiCad 7 or later).
- `comparison/`: rev A vs rev B images at the same scale.
- `tools/`: Python scripts that generate each board (schematic, PCB, routing, fab outputs, renders). `design.py` is the parts and pin list for each revision.

## Ordering at JLCPCB

Upload the `*-Gerbers-JLCPCB.zip`, choose PCB Assembly, then upload the BOM and CPL CSVs. Rev B also needs a 2.4 GHz antenna with a U.FL/IPEX plug, which is not on the BOM.
