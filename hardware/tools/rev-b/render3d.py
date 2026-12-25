"""Simple 3D render of rev A board + Decora rocker + wall plate, from real part positions."""
import math, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import pcbnew

b = pcbnew.LoadBoard("/home/claude/switch/smart_switch_b/smart_switch.kicad_pcb")
O = 100.0
LIGHT = np.array([-0.4, 0.5, -0.75]); LIGHT /= np.linalg.norm(LIGHT)

# world: X = board x (right), Y = up (= -board y), Z = toward the back of the wall box (+), room is -Z
def W(x, y, z):
    return (x, -y, z)

faces = []   # (polygon, rgb, alpha, object id)
OBJ = [0]


def add_poly(pts, color, alpha=1.0):
    faces.append((pts, color, alpha, OBJ[0]))


def box(x0, y0, z0, x1, y1, z1, color, alpha=1.0):
    OBJ[0] += 1
    X = [x0, x1]; Y = [y0, y1]; Z = [z0, z1]
    c = lambda i, j, k: W(X[i], Y[j], Z[k])
    quads = [[c(0,0,0), c(1,0,0), c(1,1,0), c(0,1,0)], [c(0,0,1), c(1,0,1), c(1,1,1), c(0,1,1)],
             [c(0,0,0), c(1,0,0), c(1,0,1), c(0,0,1)], [c(0,1,0), c(1,1,0), c(1,1,1), c(0,1,1)],
             [c(0,0,0), c(0,1,0), c(0,1,1), c(0,0,1)], [c(1,0,0), c(1,1,0), c(1,1,1), c(1,0,1)]]
    for q in quads:
        add_poly(q, color, alpha)


def cyl_z(cx, cy, r, z0, z1, color, n=20):
    OBJ[0] += 1
    pts0 = [W(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n), z0) for i in range(n)]
    pts1 = [W(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n), z1) for i in range(n)]
    for i in range(n):
        add_poly([pts0[i], pts0[(i + 1) % n], pts1[(i + 1) % n], pts1[i]], color)
    add_poly(pts0, color); add_poly(pts1, color)


def disc_vertical(cx, cy, r, zc, t, color, n=20):
    """disc standing up on the board: axis along board y"""
    OBJ[0] += 1
    def ring(yy):
        return [W(cx + r * math.cos(2 * math.pi * i / n), yy, zc + r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    a, c = ring(cy - t / 2), ring(cy + t / 2)
    for i in range(n):
        add_poly([a[i], a[(i + 1) % n], c[(i + 1) % n], c[i]], color)
    add_poly(a, color); add_poly(c, color)


hex2rgb = lambda h: tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
GREEN = hex2rgb("#1f6f43"); COPPER = hex2rgb("#c8a24a"); BLACK = hex2rgb("#262626"); DBLUE = hex2rgb("#1d2b4a")
WHITE = hex2rgb("#f2f1ec"); IVORY = hex2rgb("#e9e6dc"); GREY = hex2rgb("#9a9a9a"); SILVER = hex2rgb("#c9ccd0")
TBGREEN = hex2rgb("#2f8a4a"); MOVBLUE = hex2rgb("#2d5fa8"); BEIGE = hex2rgb("#c9b48a"); LEDG = hex2rgb("#39d353")

T = 1.6   # board thickness; board spans z = 0 (front/room side) .. 1.6 (box side)
# board, split into tiles so parts sort correctly against it
NOEDGE = set()
box(0, 0, 0, 40, 40, T, GREEN)

TOP_H = {"J1": (10.0, TBGREEN), "PS1": (15.0, DBLUE), "K1": (15.3, BLACK)}
BOT_H = {"F1": 2.7, "U1": 2.4, "SW1": 2.5, "SW2": 2.5, "SW3": 2.5, "U2": 1.1, "Q1": 1.1, "D1": 1.2, "D2": 1.2, "D3": 0.8}
for f in b.GetFootprints():
    r = f.GetReference()
    cy = f.GetCourtyard(pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd).BBox()
    x0, y0, x1, y1 = [pcbnew.ToMM(v) - O for v in (cy.GetLeft(), cy.GetTop(), cy.GetRight(), cy.GetBottom())]
    s = 0.35
    x0, y0, x1, y1 = x0 + s, y0 + s, x1 - s, y1 - s
    if r == "J2":
        continue
    if not f.IsFlipped():
        if r in TOP_H:
            h, col = TOP_H[r]
            box(x0, y0, T, x1, y1, T + h, col)
            if r == "J1":   # screw heads
                for k in range(3):
                    cx = x0 + 3.0 + k * 5.08
                    box(cx - 1.4, y0 + 0.6, T + h, cx + 1.4, y0 + 3.4, T + h + 0.3, SILVER)
        elif r == "F1":
            cyl_z((x0 + x1) / 2, (y0 + y1) / 2, 4.25, T, T + 8.0, BLACK)
        elif r == "RV1":
            disc_vertical((x0 + x1) / 2, (y0 + y1) / 2, 4.5, T + 6.5, 4.0, MOVBLUE)
    else:
        h = BOT_H.get(r, 0.7)
        if r == "U1":
            box(x0, y0, -0.8, x1, y1, 0, hex2rgb("#2c4d3a"))           # module PCB (antenna end visible)
            box(x0 + 0.6, y0 + 0.4, -h, x1 - 0.6, y1 - (6.0 if x1 - x0 > 30 else 0.6), -0.8, SILVER)  # shield can
        elif r.startswith("SW"):
            box(x0 + 0.8, y0 + 0.6, -1.6, x1 - 0.8, y1 - 0.6, 0, GREY)
            box((x0 + x1) / 2 - 1.2, (y0 + y1) / 2 - 1.2, -h, (x0 + x1) / 2 + 1.2, (y0 + y1) / 2 + 1.2, -1.6, BLACK)
        elif r == "D3":
            box(x0 + 0.6, y0 + 0.3, -h, x1 - 0.6, y1 - 0.3, 0, LEDG)
        elif r[0] in "RC":
            box(x0 + 0.5, y0 + 0.3, -h, x1 - 0.5, y1 - 0.3, 0, BEIGE if r[0] == "C" else BLACK)
        else:
            box(x0 + 0.3, y0 + 0.3, -h, x1 - 0.3, y1 - 0.3, 0, BLACK)

# Decora rocker paddle (33.3 x 66.7 mm), centred on the board, in front of the board
cxr, cyr = 20.0, 20.0
box(cxr - 16.75, cyr - 33.45, -9.0, cxr + 16.75, cyr + 33.45, -3.2, WHITE)
# plunger from rocker to SW3
box(20.5 - 1.0, 17.4 - 1.0, -3.2, 20.5 + 1.0, 17.4 + 1.0, -2.6, IVORY)
# wall plate (Decora single gang 70 x 114 mm, opening 33.6 x 67 mm), front at z = -10
px0, px1, py0, py1 = cxr - 35, cxr + 35, cyr - 57, cyr + 57
ox0, ox1, oy0, oy1 = cxr - 16.8, cxr + 16.8, cyr - 33.5, cyr + 33.5
zf, zb = -10.0, -6.5
for (a, bb_, c, d) in [(px0, py0, px1, oy0), (px0, oy1, px1, py1), (px0, oy0, ox0, oy1), (ox1, oy0, px1, oy1)]:
    box(a, bb_, zf, c, d, zb, IVORY)


from PIL import Image, ImageDraw, ImageFont


def raster(elev, azim, W_=760, H_=860, ss=2, dist=380.0, fov=24.0):
    w, h = W_ * ss, H_ * ss
    tgt = np.array([20.0, -20.0, 5.0])
    e, a = math.radians(elev), math.radians(azim)
    # camera position: azim measured around the vertical (Y) axis from +Z
    cam = tgt + dist * np.array([math.cos(e) * math.sin(a), math.sin(e), math.cos(e) * math.cos(a)])
    fwd = tgt - cam; fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, [0, 1, 0]); right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    f = 0.5 * h / math.tan(math.radians(fov / 2))
    zbuf = np.full((h, w), np.inf); img = np.ones((h, w, 3)); fid = np.full((h, w), -1, int)
    for k, (pts, col, alpha, oid) in enumerate(faces):
        P = np.array(pts, float)
        n = np.cross(P[1] - P[0], P[2] - P[0]); nn = np.linalg.norm(n)
        if nn < 1e-9:
            continue
        n /= nn
        shade = 0.5 + 0.5 * abs(np.dot(n, -LIGHT))
        c = np.array(col) * shade
        rel = P - cam
        X, Y, Z = rel @ right, rel @ up, rel @ fwd
        sx = w / 2 + f * X / Z; sy = h / 2 - f * Y / Z
        for i in range(1, len(P) - 1):
            tri = [0, i, i + 1]
            xs, ys, zs = sx[tri], sy[tri], Z[tri]
            x0, x1 = int(max(0, math.floor(xs.min()))), int(min(w - 1, math.ceil(xs.max())))
            y0, y1 = int(max(0, math.floor(ys.min()))), int(min(h - 1, math.ceil(ys.max())))
            if x0 > x1 or y0 > y1:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            d = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
            if abs(d) < 1e-12:
                continue
            l0 = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / d
            l1 = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / d
            l2 = 1 - l0 - l1
            m = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
            if not m.any():
                continue
            zi = 1.0 / (l0 / zs[0] + l1 / zs[1] + l2 / zs[2])
            sub = zbuf[y0:y1 + 1, x0:x1 + 1]
            upd = m & (zi < sub - 1e-4)
            sub[upd] = zi[upd]
            img[y0:y1 + 1, x0:x1 + 1][upd] = c
            fid[y0:y1 + 1, x0:x1 + 1][upd] = k
    # outlines where the visible face changes
    edge = np.zeros((h, w), bool)
    edge[:, 1:] |= fid[:, 1:] != fid[:, :-1]
    edge[1:, :] |= fid[1:, :] != fid[:-1, :]
    img[edge] *= 0.55
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).resize((W_, H_), Image.LANCZOS)
    return im


views = [(14, 205, "Front (room side): rocker + wall plate"),
         (4, 92, "Side: about 19.5 mm deep behind the plate"),
         (22, 35, "Back (wall-box side): mains parts")]
panels = [raster(e, a) for e, a, _ in views]
W_, H_ = panels[0].size
sheet = Image.new("RGB", (W_ * 3, H_ + 60), "white")
dr = ImageDraw.Draw(sheet)
try:
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 24)
except Exception:
    font = ImageFont.load_default()
for i, (p, (_, _, t)) in enumerate(zip(panels, views)):
    sheet.paste(p, (i * W_, 60))
    tw = dr.textlength(t, font=font)
    dr.text((i * W_ + (W_ - tw) / 2, 18), t, fill=(30, 30, 30), font=font)
out = "/home/claude/switch/out_b/render3d.png"
sheet.save(out)
print(out)
