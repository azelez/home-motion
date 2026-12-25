import sys
sys.path.insert(0, "/home/claude/switch/gen")
import pcbnew
PCB = "/home/claude/switch/smart_switch/smart_switch.kicad_pcb"
b = pcbnew.LoadBoard(PCB)
for z in list(b.Zones()):
    b.Remove(z)
OX = OY = 100.0
P = lambda x, y: pcbnew.VECTOR2I(pcbnew.FromMM(OX + x), pcbnew.FromMM(OY + y))
gnd = b.FindNet("GND")
for f in b.GetFootprints():
    for pad in f.Pads():
        if pad.GetNetname() == "GND" and pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
            pad.SetZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
for layer in (pcbnew.B_Cu, pcbnew.F_Cu):
    z = pcbnew.ZONE(b)
    z.SetLayer(layer); z.SetNet(gnd)
    z.SetLocalClearance(pcbnew.FromMM(0.3)); z.SetMinThickness(pcbnew.FromMM(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetThermalReliefGap(pcbnew.FromMM(0.3)); z.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.4))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    ol = z.Outline(); ol.NewOutline()
    for (x, y) in [(0.5, 32.0), (45.5, 32.0), (45.5, 69.5), (0.5, 69.5)]:
        ol.Append(P(x, y))
    z.SetZoneName("GND_" + ("B" if layer == pcbnew.B_Cu else "F"))
    b.Add(z)
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
b.Save(PCB)
ok = pcbnew.WriteDRCReport(b, "/home/claude/switch/out/drc.rpt", pcbnew.EDA_UNITS_MILLIMETRES, True)
print("drc written", ok)
