import sys, os, json, uuid, shutil
sys.path.insert(0, "/home/claude/switch/gen")
import pcbnew
import design as D

PRJ = "/home/claude/switch/smart_switch"
FPDIR = "/usr/share/kicad/footprints/"
OX, OY = 100.0, 100.0          # board origin on the KiCad page
mm = pcbnew.FromMM


def U(*k):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "ss/" + "/".join(map(str, k))))


def P(x, y):
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


# --- project-local footprint library (ESP32-C3-MINI-1 from Espressif's official KiCad lib)
os.makedirs(PRJ + "/Project.pretty", exist_ok=True)
shutil.copy("/home/claude/libs/esp/footprints/Espressif.pretty/ESP32-C3-MINI-1.kicad_mod", PRJ + "/Project.pretty/")

board = pcbnew.BOARD()
ds = board.GetDesignSettings()
board.SetCopperLayerCount(2)
ds.SetBoardThickness(mm(1.6))

netobj = {}
for n in D.nets():
    ni = pcbnew.NETINFO_ITEM(board, n)
    board.Add(ni)
    netobj[n] = ni


def load(fp):
    lib, name = fp.split(":")
    path = PRJ + "/Project.pretty" if lib == "Project" else FPDIR + lib + ".pretty"
    f = pcbnew.FootprintLoad(path, name)
    if f is None:
        raise RuntimeError(fp)
    f.SetFPID(pcbnew.LIB_ID(lib, name))
    return f


for p in D.PARTS:
    f = load(p["fp"])
    f.SetReference(p["ref"])
    f.SetValue(p["value"])
    for k, v in (("Manufacturer", p["mfr"]), ("MPN", p["mpn"])):
        f.SetProperty(k, v)
    f.SetPath(pcbnew.KIID_PATH("/" + U("sym", p["ref"])))
    x, y, rot, side = p["pcb"]
    board.Add(f)
    f.SetOrientationDegrees(rot)
    if side == "B":
        f.Flip(f.GetPosition(), False)
    f.SetPosition(P(x, y))
    if p.get("dnp"):
        f.SetAttributes(f.GetAttributes() | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
    for pad in f.Pads():
        num = pad.GetNumber()
        net = p["pins"].get(int(num)) if num.isdigit() else None
        if net:
            pad.SetNet(netobj[net])

# --- board outline: 46 x 70 mm, 2 mm corner radius
W, H, R = D.BOARD_W, D.BOARD_H, 2.0


def seg(a, b, layer=pcbnew.Edge_Cuts, w=0.1):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(P(*a)); s.SetEnd(P(*b))
    s.SetLayer(layer); s.SetWidth(mm(w))
    board.Add(s)


def arc(c, start, ang):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_ARC)
    s.SetCenter(P(*c)); s.SetStart(P(*start))
    s.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(ang, pcbnew.DEGREES_T))
    s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1))
    board.Add(s)


seg((R, 0), (W - R, 0)); seg((W, R), (W, H - R)); seg((W - R, H), (R, H)); seg((0, H - R), (0, R))
arc((W - R, R), (W - R, 0), 90); arc((W - R, H - R), (W, H - R), 90)
arc((R, H - R), (R, H), 90); arc((R, R), (0, R), 90)


def text(t, x, y, layer, size=1.0, mirror=False):
    tx = pcbnew.PCB_TEXT(board)
    tx.SetText(t); tx.SetPosition(P(x, y)); tx.SetLayer(layer)
    tx.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size))); tx.SetTextThickness(mm(size * 0.15))
    if mirror:
        tx.SetMirrored(True)
    board.Add(tx)


# mains warning + hazard boundary on top silk
text("!! 120VAC !!", 23.0, 26.0, pcbnew.F_SilkS, 1.0)
for a, b in [((0.6, 27.5), (45.4, 27.5))]:
    pass
text("SMART SWITCH rev A", 36.0, 33.5, pcbnew.B_SilkS, 0.9, mirror=True)
text("J1: LOAD | LINE | NEUTRAL", 32.0, 13.0, pcbnew.B_SilkS, 0.9, mirror=True)

REFPOS = {"J1": (21.3, 3.0), "C3": (19.0, 37.2), "K1": (10.0, 14.0), "PS1": (25.0, 38.0)}
for f in board.GetFootprints():
    r = f.GetReference()
    rt = f.Reference()
    if r in REFPOS:
        rt.SetPosition(P(*REFPOS[r]))
    elif f.IsFlipped() and r[0] in "RCD" and r != "D2":
        rt.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8))); rt.SetTextThickness(mm(0.12))
board.Save(PRJ + "/smart_switch.kicad_pcb")
print("saved", len(D.PARTS), "footprints")
