"""Small 2-layer grid router (A*) for the smart-switch board, run inside KiCad's Python.

Obstacles are rasterised per net with that net class's track width + clearance,
so every track it lays respects the same rules KiCad's DRC checks.
"""
import sys, math, heapq, itertools
import numpy as np
sys.path.insert(0, "/home/claude/switch/gen_b")
import pcbnew
import design as D

PCB = "/home/claude/switch/smart_switch_b/smart_switch.kicad_pcb"
OX, OY = 100.0, 100.0
G = 0.15                     # grid pitch, mm
W, H = D.BOARD_W, D.BOARD_H
NX, NY = int(W / G) + 1, int(H / G) + 1
EDGE = 0.45                  # copper-to-edge
MARGIN = 0.12                # rasterisation safety margin
VIA_COST = 25.0

CLS = {"MAINS_HI": (2.5, 2.4, 3.0, 1.2), "MAINS_LO": (1.0, 2.4, 2.4, 1.0),
       "POWER": (0.6, 0.2, 0.6, 0.3), "Default": (0.25, 0.2, 0.6, 0.3)}   # width, clearance, via dia, via drill


def cls_of(net):
    if net in D.MAINS_HI: return "MAINS_HI"
    if net in D.MAINS_LO: return "MAINS_LO"
    if net in ("+5V", "+5V_PSU", "+3V3", "GND", "COIL_N"): return "POWER"
    return "Default"


board = pcbnew.LoadBoard(PCB)
for t in list(board.GetTracks()):
    board.Remove(t)
mm = pcbnew.ToMM

XS = np.arange(NX) * G
YS = np.arange(NY) * G
GX, GY = np.meshgrid(XS, YS, indexing="xy")     # shape (NY, NX)

# --- obstacle shapes: (layers, net, kind, params, clearance)
shapes = []
pads_by_net = {}
for f in board.GetFootprints():
    for p in f.Pads():
        net = p.GetNetname()
        pos = p.GetPosition(); x, y = mm(pos.x) - OX, mm(pos.y) - OY
        bb = p.GetBoundingBox()
        x0, y0, x1, y1 = mm(bb.GetLeft()) - OX, mm(bb.GetTop()) - OY, mm(bb.GetRight()) - OX, mm(bb.GetBottom()) - OY
        lay = []
        if p.IsOnLayer(pcbnew.F_Cu): lay.append(0)
        if p.IsOnLayer(pcbnew.B_Cu): lay.append(1)
        if p.GetShape() == pcbnew.PAD_SHAPE_CIRCLE:
            kind, par = "circle", (x, y, (x1 - x0) / 2)
        else:
            kind, par = "rect", (x0, y0, x1, y1)
        clr = CLS[cls_of(net)][1] if net else 0.2
        if not net and f.GetReference() in ("PS1", "K1"):     # unconnected pins of mains parts
            clr = 2.4
        shapes.append(dict(lay=lay, net=net, kind=kind, par=par, clr=clr, ref=f.GetReference(), pad=p.GetNumber()))
        if net:
            pads_by_net.setdefault(net, []).append(dict(lay=lay, kind=kind, par=par, x=x, y=y, ref=f.GetReference(), obj=p, bb=(x0, y0, x1, y1)))
        # drilled holes need hole clearance on both layers
        if p.GetDrillSize().x > 0:
            shapes.append(dict(lay=[0, 1], net=net, kind="circle", par=(x, y, mm(p.GetDrillSize().x) / 2), clr=max(clr, 0.25), ref="hole", pad=""))

keepout = np.zeros((2, NY, NX), bool)
via_keepout = np.zeros((NY, NX), bool)
for f in board.GetFootprints():
    for z in f.Zones():
        if z.GetIsRuleArea() and z.GetDoNotAllowVias():
            bb = z.GetBoundingBox()
            x0, y0, x1, y1 = mm(bb.GetLeft()) - OX, mm(bb.GetTop()) - OY, mm(bb.GetRight()) - OX, mm(bb.GetBottom()) - OY
            via_keepout |= (GX >= x0 - 0.5) & (GX <= x1 + 0.5) & (GY >= y0 - 0.5) & (GY <= y1 + 0.5)
        if z.GetIsRuleArea() and z.GetDoNotAllowTracks():
            bb = z.GetBoundingBox()
            x0, y0, x1, y1 = mm(bb.GetLeft()) - OX, mm(bb.GetTop()) - OY, mm(bb.GetRight()) - OX, mm(bb.GetBottom()) - OY
            m = (GX >= x0 - 0.3) & (GX <= x1 + 0.3) & (GY >= y0 - 0.3) & (GY <= y1 + 0.3)
            keepout[0] |= m; keepout[1] |= m


def dist_mask(kind, par, d):
    """cells whose centre lies within distance d of the shape"""
    if kind == "circle":
        x, y, r = par
        return (GX - x) ** 2 + (GY - y) ** 2 <= (r + d) ** 2
    if kind == "rect":
        x0, y0, x1, y1 = par
        dx = np.maximum(np.maximum(x0 - GX, GX - x1), 0)
        dy = np.maximum(np.maximum(y0 - GY, GY - y1), 0)
        return dx * dx + dy * dy <= d * d
    if kind == "seg":
        (ax, ay, bx, by, hw) = par
        vx, vy = bx - ax, by - ay
        L2 = vx * vx + vy * vy or 1e-9
        t = np.clip(((GX - ax) * vx + (GY - ay) * vy) / L2, 0, 1)
        px, py = ax + t * vx, ay + t * vy
        return (GX - px) ** 2 + (GY - py) ** 2 <= (hw + d) ** 2


edge_mask = (GX < EDGE) | (GX > W - EDGE) | (GY < EDGE) | (GY > H - EDGE)
tracks = []     # (layer, net, ax, ay, bx, by, width)
vias = []       # (net, x, y, dia, drill)


def blocked_for(net, w, clr, extra=0.0):
    blk = np.zeros((2, NY, NX), bool)
    for s in shapes:
        if s["net"] == net and s["ref"] != "hole":
            continue
        if s["net"] == net and s["ref"] == "hole":
            continue
        d = w / 2 + max(clr, s["clr"]) + MARGIN + extra
        m = dist_mask(s["kind"], s["par"], d)
        for l in s["lay"]:
            blk[l] |= m
    for (l, n, ax, ay, bx, by, tw) in tracks:
        if n == net:
            continue
        d = w / 2 + max(clr, CLS[cls_of(n)][1]) + MARGIN + extra
        blk[l] |= dist_mask("seg", (ax, ay, bx, by, tw / 2), d)
    for (n, x, y, vd, _) in vias:
        if n == net:
            continue
        d = w / 2 + max(clr, CLS[cls_of(n)][1]) + MARGIN + extra
        m = dist_mask("circle", (x, y, vd / 2), d)
        blk[0] |= m; blk[1] |= m
    e = (GX < EDGE + w / 2) | (GX > W - EDGE - w / 2) | (GY < EDGE + w / 2) | (GY > H - EDGE - w / 2)
    blk[0] |= e | keepout[0]; blk[1] |= e | keepout[1]
    return blk


def cell(x, y):
    return int(round(y / G)), int(round(x / G))


def pad_cells(pd):
    """grid cells whose centre lies inside the real pad shape (checked by KiCad itself)"""
    x0, y0, x1, y1 = pd["bb"]
    out = []
    for r in range(max(0, int(y0 / G) - 1), min(NY, int(y1 / G) + 2)):
        for c in range(max(0, int(x0 / G) - 1), min(NX, int(x1 / G) + 2)):
            pt = pcbnew.VECTOR2I(pcbnew.FromMM(float(OX + c * G)), pcbnew.FromMM(float(OY + r * G)))
            if pd["obj"].HitTest(pt, -pcbnew.FromMM(0.08)):
                for l in pd["lay"]:
                    out.append((l, r, c))
    if not out:
        r, c = cell(pd["x"], pd["y"])
        out = [(l, r, c) for l in pd["lay"]]
    return out


NB = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0), (-1, -1, 1.414), (-1, 1, 1.414), (1, -1, 1.414), (1, 1, 1.414)]


def astar(starts, goals, blk, viablk, layer_pref):
    goalset = set(goals)
    gr = np.array([g[1] for g in goals]); gc = np.array([g[2] for g in goals])

    def h(r, c):
        return float(np.min(np.abs(gr - r) + np.abs(gc - c))) * 0.95

    best = {}
    pq = []
    cnt = itertools.count()
    for s in starts:
        best[s] = 0.0
        heapq.heappush(pq, (h(s[1], s[2]), next(cnt), s, None, None))
    came = {}
    while pq:
        f, _, s, prev, pdir = heapq.heappop(pq)
        if s in came:
            continue
        came[s] = prev
        if s in goalset:
            path = [s]
            while came[path[-1]] is not None:
                path.append(came[path[-1]])
            return path[::-1]
        l, r, c = s
        g0 = best[s]
        for dr, dc, cost in NB:
            rr, cc = r + dr, c + dc
            if rr < 0 or cc < 0 or rr >= NY or cc >= NX:
                continue
            n = (l, rr, cc)
            if blk[l, rr, cc] and n not in goalset:
                continue
            step = cost * (1.0 if l == layer_pref else 1.15)
            if pdir is not None and pdir != (dr, dc):
                step += 0.4          # discourage wiggles
            g = g0 + step
            if g < best.get(n, 1e18):
                best[n] = g
                heapq.heappush(pq, (g + h(rr, cc), next(cnt), n, s, (dr, dc)))
        # layer change (via)
        n = (1 - l, r, c)
        if not viablk[r, c]:
            g = g0 + VIA_COST
            if g < best.get(n, 1e18):
                best[n] = g
                heapq.heappush(pq, (g + h(r, c), next(cnt), n, s, None))
    return None


def emit(path, net, w, vd, vdr):
    segs = []
    i = 0
    pts = [(l, c * G, r * G) for (l, r, c) in path]
    # split by layer; record vias
    run = [pts[0]]
    for p in pts[1:]:
        if p[0] != run[-1][0]:
            segs.append(run); vias.append((net, p[1], p[2], vd, vdr)); run = [p]
        else:
            run.append(p)
    segs.append(run)
    for run in segs:
        if len(run) < 2:
            continue
        # merge collinear points
        simp = [run[0]]
        for k in range(1, len(run) - 1):
            a, b, c = simp[-1], run[k], run[k + 1]
            d1 = (round((b[1] - a[1]) / G), round((b[2] - a[2]) / G))
            d2 = (round((c[1] - b[1]) / G), round((c[2] - b[2]) / G))
            g1 = math.gcd(abs(d1[0]), abs(d1[1])) or 1; g2 = math.gcd(abs(d2[0]), abs(d2[1])) or 1
            if (d1[0] // g1, d1[1] // g1) != (d2[0] // g2, d2[1] // g2):
                simp.append(b)
        simp.append(run[-1])
        for a, b in zip(simp, simp[1:]):
            tracks.append((a[0], net, a[1], a[2], b[1], b[2], w))


ORDER = ["LOAD", "LINE", "LINE_F", "NEUTRAL", "+5V_PSU", "COIL_N", "+5V", "GND", "+3V3",
         "Q1_B", "RELAY", "EN", "IO9_BOOT", "BTN", "LED", "LED_A", "IO8", "IO2", "USB_DP", "USB_DM"]
PREF = {n: 0 for n in D.MAINS}
def route_all(order):
  global tracks, vias
  tracks.clear(); vias.clear()
  failed = []
  for net in order:
      pads = pads_by_net.get(net, [])
      if len(pads) < 2:
          continue
      w, clr, vd, vdr = CLS[cls_of(net)]
      blk = blocked_for(net, w, clr)
      vb = blocked_for(net, vd, clr)
      viablk = vb[0] | vb[1] | via_keepout
      if net in D.MAINS:
          viablk[:] = True                     # keep mains on outer copper without vias
      # own-net pad cells are always enterable
      pcells = [pad_cells(p) for p in pads]
      for cells_ in pcells:
          for (l, r, c) in cells_:
              blk[l, r, c] = False
      tree = list(pcells[0])
      todo = list(range(1, len(pads)))
      pref = PREF.get(net, 1)
      while todo:
          # nearest remaining pad to the tree
          tr = np.array([(t[1], t[2]) for t in tree])
          k = min(todo, key=lambda i: np.min(np.abs(tr[:, 0] - pcells[i][0][1]) + np.abs(tr[:, 1] - pcells[i][0][2])))
          path = astar(tree, pcells[k], blk, viablk, pref)
          if path is None and w > 0.3:          # retry this connection with a thinner track
              w2 = 0.3
              blk2 = blocked_for(net, w2, clr)
              for cells_ in pcells:
                  for (l, r, c) in cells_:
                      blk2[l, r, c] = False
              path = astar(tree, pcells[k], blk2, viablk, pref)
              if path is not None:
                  emit(path, net, w2, vd, vdr); tree += path + pcells[k]; todo.remove(k); continue
          if path is None:
              failed.append((net, pads[k]["ref"]))
              todo.remove(k)
              continue
          emit(path, net, w, vd, vdr)
          tree += path + pcells[k]
          todo.remove(k)
      print(f"{net:9} routed" if not any(f[0] == net for f in failed) else f"{net:9} FAILED {[f for f in failed if f[0]==net]}")


  return failed


order = list(ORDER)
for attempt in range(6):
    failed = route_all(order)
    print("attempt", attempt, "failed", failed)
    if not failed:
        break
    fn = [f[0] for f in failed]
    rest = [n for n in order if n not in fn and n not in D.MAINS]
    fn = list(dict.fromkeys(fn))
    order = [n for n in ORDER if n in D.MAINS] + [n for n in fn if n not in D.MAINS] + rest

# --- write tracks/vias into the board
P = lambda x, y: pcbnew.VECTOR2I(pcbnew.FromMM(float(OX + x)), pcbnew.FromMM(float(OY + y)))
for (l, n, ax, ay, bx, by, w) in tracks:
    if abs(ax - bx) < 1e-6 and abs(ay - by) < 1e-6:
        continue
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(P(ax, ay)); t.SetEnd(P(bx, by)); t.SetWidth(pcbnew.FromMM(float(w)))
    t.SetLayer(pcbnew.F_Cu if l == 0 else pcbnew.B_Cu); t.SetNet(board.FindNet(n))
    board.Add(t)
for (n, x, y, vd, vdr) in vias:
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(P(x, y)); v.SetWidth(pcbnew.FromMM(float(vd))); v.SetDrill(pcbnew.FromMM(float(vdr)))
    v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(board.FindNet(n))
    board.Add(v)
board.Save(PCB)
print("tracks", len(tracks), "vias", len(vias), "failed", failed)
