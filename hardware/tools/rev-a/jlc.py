"""JLCPCB BOM + CPL (placement) export, with LCSC part numbers."""
import sys, csv, os, zipfile, collections
sys.path.insert(0, "/home/claude/switch/gen")
import pcbnew
import design as D

PCB = "/home/claude/switch/smart_switch/smart_switch.kicad_pcb"
OUT = "/home/claude/switch/jlc"
os.makedirs(OUT, exist_ok=True)

# ref -> (comment/value, LCSC#, note). Substitutes are marked "SUB".
LCSC = {
    "U1": ("ESP32-C3-MINI-1-H4X", "C41349510", "SUB for -N4 (same footprint, in stock)"),
    "U2": ("AP2112K-3.3TRG1", "C51118", ""),
    "PS1": ("IRM-03-5 Mean Well", "C6969425", "wave/hand solder"),
    "K1": ("G5LE-1A-ASI DC5 Omron", "C1564791", "SUB: SPST-NO version of G5LE-1 (G5LE-1 DC5 C152704 out of stock); pin 4 unused"),
    "J1": ("KF128-5.08-3P-AA", "C474953", "SUB for Phoenix 1935174 (same 5.08 mm pitch, 250 V)"),
    "F1": ("MRT 500 Bel Fuse 500mA T", "C3158469", "SUB for Littelfuse 37205000411 (TR5-size, 5.08 mm)"),
    "RV1": ("FTR07D241KJ 150VAC MOV", "C5380806", "SUB for V150LA2P (7 mm, P=5 mm)"),
    "Q1": ("MMBT2222A", "C8512", "basic part"),
    "D1": ("1N4148W", "C81598", "basic part"),
    "D2": ("B5819W", "C8598", "SUB basic part for MBR0530 (1 A 40 V Schottky)"),
    "D3": ("Green LED 0603", "C72043", "basic part"),
    "SW1": ("PTS810SJM250SMTRLFS", "C116501", ""),
    "SW2": ("PTS810SJM250SMTRLFS", "C116501", ""),
    "SW3": ("PTS810SJM250SMTRLFS", "C116501", ""),
}
VAL_LCSC = {  # basic passives by value/footprint
    ("1k", "R_0603_1608Metric"): "C21190",
    ("10k", "R_0603_1608Metric"): "C25804",
    ("100nF", "C_0603_1608Metric"): "C14663",
    ("1uF", "C_0603_1608Metric"): "C15849",
    ("10uF", "C_0805_2012Metric"): "C15850",
    ("22uF", "C_0805_2012Metric"): "C45783",
}

b = pcbnew.LoadBoard(PCB)
parts = {p["ref"]: p for p in D.PARTS}
rows_bom = collections.OrderedDict()
cpl = []
for f in sorted(b.GetFootprints(), key=lambda f: f.GetReference()):
    ref = f.GetReference()
    if parts[ref].get("dnp"):
        continue
    fp = parts[ref]["fp"].split(":")[1]
    if ref in LCSC:
        comment, lc, note = LCSC[ref]
    else:
        comment, lc, note = parts[ref]["value"], VAL_LCSC[(parts[ref]["value"], fp)], "basic part"
    rows_bom.setdefault((comment, fp, lc), []).append(ref)
    pos = f.GetPosition()
    x = pcbnew.ToMM(pos.x) - 100.0
    y = -(pcbnew.ToMM(pos.y) - 100.0)
    cpl.append([ref, "%.4fmm" % x, "%.4fmm" % y, "Bottom" if f.IsFlipped() else "Top", "%.0f" % (f.GetOrientationDegrees() % 360)])

with open(OUT + "/smart_switch-BOM-JLCPCB.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
    for (comment, fp, lc), refs in rows_bom.items():
        w.writerow([comment, ",".join(refs), fp, lc])
with open(OUT + "/smart_switch-CPL-JLCPCB.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
    w.writerows(cpl)

g = "/home/claude/switch/fab/gerbers"
with zipfile.ZipFile(OUT + "/smart_switch-Gerbers-JLCPCB.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for fn in sorted(os.listdir(g)):
        if fn.endswith((".gbr", ".drl")):
            z.write(os.path.join(g, fn), fn)
print(len(rows_bom), "BOM lines,", len(cpl), "placements")
for (c, fp, lc), refs in rows_bom.items():
    print(f"{','.join(refs):24} {lc:10} {c}")
