import pcbnew, sys, os
b = pcbnew.LoadBoard("/home/claude/switch/smart_switch_b/smart_switch.kicad_pcb")
out = "/home/claude/switch/out_b/render"
os.makedirs(out, exist_ok=True)
pc = pcbnew.PLOT_CONTROLLER(b)
po = pc.GetPlotOptions()
po.SetOutputDirectory(out); po.SetPlotFrameRef(False); po.SetAutoScale(False); po.SetScale(1)
po.SetMirror(False); po.SetUseGerberAttributes(False); po.SetDrillMarksType(pcbnew.DRILL_MARKS_NO_DRILL_SHAPE)
po.SetSketchPadsOnFabLayers(False); po.SetBlackAndWhite(False)
for name, layers, mirror in [("top", [pcbnew.F_Cu, pcbnew.F_SilkS, pcbnew.F_Fab, pcbnew.Edge_Cuts], False),
                             ("bottom", [pcbnew.B_Cu, pcbnew.B_SilkS, pcbnew.B_Fab, pcbnew.Edge_Cuts], True)]:
    po.SetMirror(mirror)
    seq = pcbnew.LSEQ()
    for l in layers: seq.push_back(l)
    pc.OpenPlotfile(name, pcbnew.PLOT_FORMAT_SVG, name)
    pc.PlotLayers(seq)
    pc.ClosePlot()
print(os.listdir(out))
