"""Rev B - compact 40 x 40 x 20 mm WiFi-sensing smart light switch.

Same circuit as rev A with compact parts:
  - Omron G5NB-1A-E slim relay (5 A 250 VAC, UL) instead of G5LE
  - ESP32-C3-MINI-1U (external antenna via U.FL) - antenna sits behind the faceplate
  - SMD Nano2 fuse (125 VAC, US only) and SMD varistor instead of radial parts
  - Tag-Connect pogo pads instead of a pin header
Placement: (x, y, rot, side) from the board's top-left corner; "F" faces into the wall box, "B" faces the room.
"""

PROJECT = "smart_switch"

MAINS_HI = {"LINE", "LOAD"}
MAINS_LO = {"LINE_F", "NEUTRAL"}
MAINS = MAINS_HI | MAINS_LO

BOARD_W = 40.0
BOARD_H = 40.0

ESP_GND = [1, 2, 11, 14] + list(range(36, 54))
ESP_NC_PINS = [4, 7, 9, 10, 15, 17, 24, 25, 28, 29, 32, 33, 34, 35]
ESP_UNUSED_GPIO = {12: "GPIO0", 13: "GPIO1", 16: "GPIO10", 20: "GPIO6", 21: "GPIO7",
                   30: "GPIO20/U0RXD", 31: "GPIO21/U0TXD"}

R0603 = "Resistor_SMD:R_0603_1608Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
PTS = "Button_Switch_SMD:SW_SPST_PTS810"

PARTS = [
    # ---------------- mains ----------------
    dict(ref="J1", sym="Connector_Generic:Conn_01x03", value="LOAD / LINE / NEUTRAL",
         fp="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal",
         mfr="Phoenix Contact", mpn="1935174", desc="Terminal block 3-pos 5.08 mm, 250 V 13.5 A",
         pins={1: "LOAD", 2: "LINE", 3: "NEUTRAL"}, sch=(30.48, 60.96, 0), pcb=(14.5, 33.5, 180, "F")),
    dict(ref="F1", sym="Device:Fuse", value="1A 125V",
         fp="Fuse:Fuse_Littelfuse-NANO2-451_453", mfr="Littelfuse", mpn="0451001.MRL",
         desc="SMD fuse Nano2 1 A 125 VAC (power-module branch; US 120 V only)",
         pins={1: "LINE", 2: "LINE_F"}, sch=(66.04, 50.8, 90), pcb=(10.0, 27.2, 180, "B")),
    dict(ref="PS1", sym="Converter_ACDC:IRM-03-5", value="IRM-03-5",
         fp="Converter_ACDC:Converter_ACDC_MeanWell_IRM-03-xx_THT",
         mfr="Mean Well", mpn="IRM-03-5", desc="AC-DC module 5 V 0.6 A 3 W, 3000 VAC isolation",
         pins={1: "LINE_F", 3: "NEUTRAL", 14: "GND", 16: "+5V_PSU"},
         sch=(129.54, 63.5, 0), pcb=(4.35, 21.5, 90, "F")),
    dict(ref="K1", sym="Relay:G5NB", value="G5NB-1A-E DC5",
         fp="Relay_THT:Relay_SPST_Omron_G5NB", mfr="Omron", mpn="G5NB-1A-E DC5",
         desc="Slim relay SPST-NO 5 A 250 VAC, 5 VDC 200 mW coil (UL)",
         pins={"14": "LOAD", "13": "LINE", "A1": "+5V", "A2": "COIL_N"},
         sch=(213.36, 60.96, 0), pcb=(37.9, 36.0, 180, "F")),
    # ---------------- relay driver ----------------
    dict(ref="D1", sym="Device:D", value="1N4148W", fp="Diode_SMD:D_SOD-123", mfr="Diodes Inc",
         mpn="1N4148W-7-F", desc="Flyback diode", pins={1: "+5V", 2: "COIL_N"},
         sch=(243.84, 60.96, 90), pcb=(38.1, 15.2, 90, "B")),
    dict(ref="Q1", sym="Transistor_BJT:MMBT3904", value="MMBT2222A", fp="Package_TO_SOT_SMD:SOT-23",
         mfr="onsemi", mpn="MMBT2222ALT1G", desc="NPN relay driver", pins={1: "Q1_B", 2: "GND", 3: "COIL_N"},
         sch=(266.7, 78.74, 0), pcb=(32.0, 14.5, 0, "B")),
    dict(ref="R1", sym="Device:R", value="1k", fp=R0603, mfr="Yageo", mpn="RC0603FR-071KL",
         desc="Resistor 1k 1% 0603", pins={1: "RELAY", 2: "Q1_B"}, sch=(287.02, 96.52, 0), pcb=(32.0, 17.8, 0, "B")),
    dict(ref="R2", sym="Device:R", value="10k", fp=R0603, mfr="Yageo", mpn="RC0603FR-0710KL",
         desc="Resistor 10k 1% 0603", pins={1: "Q1_B", 2: "GND"}, sch=(304.8, 96.52, 0), pcb=(35.2, 14.5, 90, "B")),
    # ---------------- power ----------------
    dict(ref="D2", sym="Device:D_Schottky", value="MBR0530", fp="Diode_SMD:D_SOD-123", mfr="onsemi",
         mpn="MBR0530T1G", desc="Schottky (blocks backfeed into PSU)", pins={1: "+5V", 2: "+5V_PSU"},
         sch=(76.2, 137.16, 180), pcb=(31.5, 6.8, 0, "B")),
    dict(ref="U2", sym="Regulator_Linear:AP2112K-3.3", value="AP2112K-3.3", fp="Package_TO_SOT_SMD:SOT-23-5",
         mfr="Diodes Inc", mpn="AP2112K-3.3TRG1", desc="LDO 3.3 V 600 mA",
         pins={1: "+5V", 2: "GND", 3: "+5V", 5: "+3V3"}, nc_pins=[4], sch=(116.84, 137.16, 0), pcb=(31.5, 10.3, 0, "B")),
    dict(ref="C1", sym="Device:C", value="10uF", fp=C0805, mfr="Samsung", mpn="CL21A106KAQNNNE",
         desc="10 uF 25 V X5R 0805", pins={1: "+5V", 2: "GND"}, sch=(96.52, 154.94, 0), pcb=(37.3, 6.8, 90, "B")),
    dict(ref="C2", sym="Device:C", value="10uF", fp=C0805, mfr="Samsung", mpn="CL21A106KAQNNNE",
         desc="10 uF 25 V X5R 0805", pins={1: "+3V3", 2: "GND"}, sch=(144.78, 154.94, 0), pcb=(35.0, 10.3, 90, "B")),
    dict(ref="C4", sym="Device:C", value="100nF", fp=C0603, mfr="Samsung", mpn="CL10B104KB8NNNC",
         desc="100 nF 50 V X7R 0603", pins={1: "+3V3", 2: "GND"}, sch=(160.02, 154.94, 0), pcb=(29.3, 14.0, 90, "B")),
    dict(ref="C5", sym="Device:C", value="22uF", fp=C0805, mfr="Samsung", mpn="CL21A226MQQNNNE",
         desc="22 uF 6.3 V X5R 0805", pins={1: "+3V3", 2: "GND"}, sch=(175.26, 154.94, 0), pcb=(37.6, 10.3, 90, "B")),
    # ---------------- MCU ----------------
    dict(ref="U1", sym="Project:ESP32-C3-MINI-1U", value="ESP32-C3-MINI-1U-H4", fp="Project:ESP32-C3-MINI-1U",
         mfr="Espressif", mpn="ESP32-C3-MINI-1U-H4",
         desc="WiFi/BLE module with U.FL antenna connector (antenna behind faceplate)",
         pins={**{p: "GND" for p in ESP_GND}, 3: "+3V3", 8: "EN", 5: "IO2", 6: "LED",
               18: "RELAY", 19: "BTN", 22: "IO8", 23: "IO9_BOOT", 26: "USB_DM", 27: "USB_DP"},
         nc_pins=list(ESP_UNUSED_GPIO.keys()), sch=(137.16, 220.98, 0), pcb=(21.5, 9.0, 0, "B")),
    dict(ref="C3", sym="Device:C", value="1uF", fp=C0603, mfr="Samsung", mpn="CL10A105KB8NNNC",
         desc="1 uF 25 V X5R 0603", pins={1: "EN", 2: "GND"}, sch=(66.04, 210.82, 0), pcb=(12.4, 12.5, 90, "B")),
    dict(ref="R3", sym="Device:R", value="10k", fp=R0603, mfr="Yageo", mpn="RC0603FR-0710KL",
         desc="Resistor 10k 1% 0603", pins={1: "+3V3", 2: "EN"}, sch=(50.8, 200.66, 0), pcb=(12.4, 8.5, 90, "B")),
    dict(ref="R4", sym="Device:R", value="10k", fp=R0603, mfr="Yageo", mpn="RC0603FR-0710KL",
         desc="Resistor 10k 1% 0603", pins={1: "+3V3", 2: "IO9_BOOT"}, sch=(208.28, 205.74, 0), pcb=(3.5, 14.8, 0, "B")),
    dict(ref="R5", sym="Device:R", value="10k", fp=R0603, mfr="Yageo", mpn="RC0603FR-0710KL",
         desc="Resistor 10k 1% 0603", pins={1: "+3V3", 2: "IO8"}, sch=(223.52, 205.74, 0), pcb=(7.0, 14.8, 0, "B")),
    dict(ref="R6", sym="Device:R", value="10k", fp=R0603, mfr="Yageo", mpn="RC0603FR-0710KL",
         desc="Resistor 10k 1% 0603", pins={1: "+3V3", 2: "IO2"}, sch=(238.76, 205.74, 0), pcb=(10.5, 14.8, 0, "B")),
    dict(ref="R7", sym="Device:R", value="10k", fp=R0603, mfr="Yageo", mpn="RC0603FR-0710KL",
         desc="Resistor 10k 1% 0603", pins={1: "+3V3", 2: "BTN"}, sch=(254.0, 205.74, 0), pcb=(7.0, 17.0, 0, "B")),
    dict(ref="R8", sym="Device:R", value="1k", fp=R0603, mfr="Yageo", mpn="RC0603FR-071KL",
         desc="Resistor 1k 1% 0603", pins={1: "LED", 2: "LED_A"}, sch=(281.94, 233.68, 90), pcb=(25.5, 18.8, 0, "B")),
    dict(ref="D3", sym="Device:LED", value="Green", fp="LED_SMD:LED_0603_1608Metric", mfr="Lite-On",
         mpn="LTST-C191KGKT", desc="LED green 0603 (status, faces room)", pins={1: "GND", 2: "LED_A"},
         sch=(304.8, 233.68, 180), pcb=(25.5, 17.0, 0, "B")),
    dict(ref="SW1", sym="Switch:SW_Push", value="BOOT", fp=PTS, mfr="C&K", mpn="PTS810 SJM 250 SMTR LFS",
         desc="Tact switch 3.5x4.2 mm", pins={1: "IO9_BOOT", 2: "GND"}, sch=(320.04, 190.5, 0), pcb=(5.0, 9.5, 90, "B")),
    dict(ref="SW2", sym="Switch:SW_Push", value="RESET", fp=PTS, mfr="C&K", mpn="PTS810 SJM 250 SMTR LFS",
         desc="Tact switch 3.5x4.2 mm", pins={1: "EN", 2: "GND"}, sch=(320.04, 205.74, 0), pcb=(9.0, 9.5, 90, "B")),
    dict(ref="SW3", sym="Switch:SW_Push", value="LIGHT", fp=PTS, mfr="C&K", mpn="PTS810 SJM 250 SMTR LFS",
         desc="Tact switch pressed by the rocker (manual on/off)", pins={1: "BTN", 2: "GND"},
         sch=(320.04, 220.98, 0), pcb=(20.5, 17.4, 0, "B")),
    dict(ref="J2", sym="Connector_Generic:Conn_01x06", value="PROG (Tag-Connect)",
         fp="Connector:Tag-Connect_TC2030-IDC-NL_2x03_P1.27mm_Vertical", mfr="(no part)", mpn="DNP",
         desc="Tag-Connect TC2030-NL pogo pads: 5V, D+, D-, GND, EN, BOOT. NEVER use with mains connected.",
         pins={1: "+5V", 2: "USB_DP", 3: "USB_DM", 4: "GND", 5: "EN", 6: "IO9_BOOT"}, dnp=True,
         sch=(353.06, 223.52, 0), pcb=(6.5, 3.5, 0, "B")),
]

PWR_FLAGS = [("+5V", (60.96, 124.46)), ("GND", (152.4, 116.84)), ("LINE_F", (106.68, 40.64)),
             ("NEUTRAL", (106.68, 81.28)), ("LINE", (45.72, 40.64))]


def nets():
    s = set()
    for p in PARTS:
        s.update(p["pins"].values())
    return sorted(s)
