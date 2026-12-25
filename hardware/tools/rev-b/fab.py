import sys, os, csv, collections
sys.path.insert(0, "/home/claude/switch/gen_b")
import pcbnew
import design as D
PCB = "/home/claude/switch/smart_switch_b/smart_switch.kicad_pcb"
FAB = "/home/claude/switch/fab_b"
os.makedirs(FAB + "/gerbers", exist_ok=True)
b = pcbnew.LoadBoard(PCB)
# set aux origin at board top-left so gerbers/positions are relative to the board
b.GetDesignSettings().SetAuxOrigin(pcbnew.VECTOR2I(pcbnew.FromMM(100), pcbnew.FromMM(100)))

pc = pcbnew.PLOT_CONTROLLER(b)
po = pc.GetPlotOptions()
po.SetOutputDirectory(FAB + "/gerbers"); po.SetPlotFrameRef(False); po.SetUseAuxOrigin(True)
po.SetUseGerberProtelExtensions(False); po.SetCreateGerberJobFile(True); po.SetUseGerberX2format(True)
po.SetIncludeGerberNetlistInfo(True); po.SetSubtractMaskFromSilk(True); po.SetPlotReference(True)
po.SetPlotValue(False); po.SetScale(1); po.SetMirror(False); po.SetDrillMarksType(pcbnew.DRILL_MARKS_NO_DRILL_SHAPE)
layers = [("F_Cu", pcbnew.F_Cu), ("B_Cu", pcbnew.B_Cu), ("F_Paste", pcbnew.F_Paste), ("B_Paste", pcbnew.B_Paste),
          ("F_Silkscreen", pcbnew.F_SilkS), ("B_Silkscreen", pcbnew.B_SilkS), ("F_Mask", pcbnew.F_Mask),
          ("B_Mask", pcbnew.B_Mask), ("Edge_Cuts", pcbnew.Edge_Cuts)]
for name, l in layers:
    pc.SetLayer(l); pc.OpenPlotfile(name, pcbnew.PLOT_FORMAT_GERBER, name); pc.PlotLayer()
pc.ClosePlot()
dw = pcbnew.EXCELLON_WRITER(b)
dw.SetOptions(False, False, b.GetDesignSettings().GetAuxOrigin(), False)
dw.SetFormat(True)
dw.CreateDrillandMapFilesSet(FAB + "/gerbers", True, False)

# pick and place (centroid) — both sides, mm, relative to board top-left; Y up as assemblers expect
rows = []
for f in b.GetFootprints():
    if f.GetAttributes() & pcbnew.FP_EXCLUDE_FROM_POS_FILES:
        continue
    smd = any(p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD for p in f.Pads())
    pos = f.GetPosition()
    x = pcbnew.ToMM(pos.x) - 100; y = -(pcbnew.ToMM(pos.y) - 100)
    rows.append([f.GetReference(), f.GetValue(), f.GetFPID().GetLibItemName().wx_str(), "%.4f" % x, "%.4f" % y,
                 "%.1f" % f.GetOrientationDegrees(), "bottom" if f.IsFlipped() else "top", "SMD" if smd else "THT"])
rows.sort(key=lambda r: (r[0][0], int(''.join(c for c in r[0] if c.isdigit()) or 0)))
with open(FAB + "/smart_switch-pick_and_place.csv", "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["Designator", "Value", "Package", "Mid X (mm)", "Mid Y (mm)", "Rotation", "Layer", "Type"]); w.writerows(rows)

# BOM grouped by MPN
side = {p["ref"]: p["pcb"][3] for p in D.PARTS}
groups = collections.OrderedDict()
for p in D.PARTS:
    key = (p["mpn"], p["value"], p["fp"])
    groups.setdefault(key, []).append(p)
def refkey(r): return (r.rstrip("0123456789"), int(''.join(c for c in r if c.isdigit())))
with open(FAB + "/smart_switch-BOM.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["Line", "Qty", "Designator", "Manufacturer", "Manufacturer Part Number", "Description", "Value",
                "Package/Footprint", "Mount", "Side", "Populate"])
    for i, ((mpn, val, fp), ps) in enumerate(sorted(groups.items(), key=lambda kv: refkey(sorted(p["ref"] for p in kv[1])[0])), 1):
        refs = sorted((p["ref"] for p in ps), key=refkey)
        fpo = b.FindFootprintByReference(refs[0])
        smd = any(pd.GetAttribute() == pcbnew.PAD_ATTRIB_SMD for pd in fpo.Pads())
        dnp = ps[0].get("dnp", False)
        w.writerow([i, len(ps), ",".join(refs), ps[0]["mfr"], mpn, ps[0]["desc"], val, fp.split(":")[1],
                    "SMD" if smd else "Through-hole", "Bottom" if side[refs[0]] == "B" else "Top", "DNP" if dnp else "Yes"])
print("fab ok", len(rows), "placements", len(groups), "BOM lines")
print(sorted(os.listdir(FAB + "/gerbers")))
