import math, uuid, copy, sys
sys.path.insert(0, "/home/claude/switch/gen_b")
from sexpr import parse, dump, Q, find, findall
import design as D

SYMDIR = "/usr/share/kicad/symbols/"
ROOT_UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, "smart_switch_b_root"))


def U(*k):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "ssb/" + "/".join(map(str, k))))


_libcache = {}


def libsym(lib, name):
    if lib not in _libcache:
        _libcache[lib] = parse(open(SYMDIR + lib + ".kicad_sym").read())[0]
    L = _libcache[lib]
    for s in findall(L, "symbol"):
        if s[1] == name:
            ext = find(s, "extends")
            if ext:
                base = copy.deepcopy(libsym(lib, ext[1]))
                base[1] = Q(name)
                # child's properties replace base properties
                props = {p[1]: p for p in findall(s, "property")}
                for i, e in enumerate(base):
                    if isinstance(e, list) and e and e[0] == "property" and e[1] in props:
                        base[i] = copy.deepcopy(props[e[1]])
                for e in base:
                    if isinstance(e, list) and e and e[0] == "symbol":
                        e[1] = Q(e[1].replace(ext[1] + "_", name + "_", 1))
                return base
            return copy.deepcopy(s)
    raise KeyError(lib + ":" + name)


def esp_symbol():
    """ESP32-C3-MINI-1 symbol, pin positions as in Espressif's official library."""
    left = {8: ("EN/CHIP_PU", 22.86, "input"), 12: ("GPIO0/XTAL_32K_P", 17.78, "bidirectional"),
            13: ("GPIO1/XTAL_32K_N", 15.24, "bidirectional")}
    nc_y = [10.16, 7.62, 5.08, 2.54, 0, -2.54, -5.08, -7.62, -10.16, -12.7, -15.24, -17.78, -20.32, -22.86]
    right = {5: ("GPIO2/ADC1_CH2", -2.54), 6: ("GPIO3/ADC1_CH3", -5.08), 18: ("GPIO4/ADC1_CH4", -7.62),
             19: ("GPIO5", -10.16), 20: ("GPIO6", -12.7), 21: ("GPIO7", -15.24), 22: ("GPIO8", -17.78),
             23: ("GPIO9/BOOT", -20.32), 16: ("GPIO10", -22.86), 26: ("GPIO18/USB_D-", 7.62),
             27: ("GPIO19/USB_D+", 10.16), 30: ("GPIO20/U0RXD", 15.24), 31: ("GPIO21/U0TXD", 17.78)}
    eff = ["effects", ["font", ["size", 1.27, 1.27]]]

    def pin(t, x, y, a, name, num, hide=False):
        p = ["pin", t, "line", ["at", x, y, a], ["length", 2.54]]
        if hide:
            p.append("hide")
        p += [["name", Q(name), eff], ["number", Q(str(num)), eff]]
        return p

    body = ["symbol", Q("ESP32-C3-MINI-1U_0_1"),
            ["rectangle", ["start", -25.4, 25.4], ["end", 25.4, -25.4],
             ["stroke", ["width", 0.254], ["type", "default"]], ["fill", ["type", "background"]]]]
    pins = ["symbol", Q("ESP32-C3-MINI-1U_1_1")]
    for n, (nm, y, t) in left.items():
        pins.append(pin(t, -27.94, y, 0, nm, n))
    for n, y in zip(D.ESP_NC_PINS, nc_y):
        pins.append(pin("no_connect", -27.94, y, 0, "NC", n))
    for n, (nm, y) in right.items():
        pins.append(pin("bidirectional", 27.94, y, 180, nm, n))
    pins.append(pin("power_in", 0, 27.94, 270, "3V3", 3))
    for i, n in enumerate(D.ESP_GND):
        pins.append(pin("power_in", 0, -27.94, 90, "GND", n, hide=i > 0))

    def prop(k, v, x, y, hide=False):
        e = ["effects", ["font", ["size", 1.27, 1.27]]]
        if hide:
            e.append("hide")
        return ["property", Q(k), Q(v), ["at", x, y, 0], e]

    return ["symbol", Q("ESP32-C3-MINI-1U"), ["in_bom", "yes"], ["on_board", "yes"],
            prop("Reference", "U", -25.4, 27.94), prop("Value", "ESP32-C3-MINI-1U", 10.16, 27.94),
            prop("Footprint", "Project:ESP32-C3-MINI-1U", 0, -33.02, True),
            prop("Datasheet", "https://www.espressif.com/sites/default/files/documentation/esp32-c3-mini-1_datasheet_en.pdf", 0, -35.56, True),
            body, pins]


def sym_def(lib_id):
    lib, name = lib_id.split(":")
    s = esp_symbol() if lib == "Project" else libsym(lib, name)
    s = copy.deepcopy(s)
    s[1] = Q(lib_id)
    return s


def sym_pins(sdef):
    out = {}

    def walk(n):
        for e in n:
            if isinstance(e, list) and e:
                if e[0] == "pin":
                    at = find(e, "at")
                    num = find(e, "number")[1]
                    out.setdefault(str(num), (float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0, e[1]))
                elif e[0] == "symbol":
                    walk(e)
    walk(sdef)
    return out


def sym_bbox(sdef):
    ys = [p[1] for p in sym_pins(sdef).values()]
    xs = [p[0] for p in sym_pins(sdef).values()]
    def walk(n):
        for e in n:
            if isinstance(e, list) and e:
                if e[0] in ("start", "end", "xy", "center") and len(e) >= 3:
                    try:
                        xs.append(float(e[1])); ys.append(float(e[2]))
                    except ValueError:
                        pass
                walk(e)
    walk(sdef)
    return min(xs), max(xs), min(ys), max(ys)


def xf(sx, sy, rot, px, py):
    r = math.radians(rot)
    qx = px * math.cos(r) - py * math.sin(r)
    qy = px * math.sin(r) + py * math.cos(r)
    return round(sx + qx, 2), round(sy - qy, 2)


def g(v):
    return round(round(v / 1.27) * 1.27, 2)


items, libs = [], {}
STUB = 2.54


def label_at(net, x, y, ang):
    j = {0: ["justify", "left", "bottom"], 90: ["justify", "left", "bottom"],
         180: ["justify", "right", "bottom"], 270: ["justify", "right", "bottom"]}[ang]
    return ["label", Q(net), ["at", x, y, ang], ["fields_autoplaced"],
            ["effects", ["font", ["size", 1.27, 1.27]], j], ["uuid", U("lbl", net, x, y)]]


def place(ref, lib_id, value, sx, sy, rot, pins, nc=(), fields=None, fp="", dnp=False, power=False):
    if lib_id not in libs:
        libs[lib_id] = sym_def(lib_id)
    sdef = libs[lib_id]
    sp = sym_pins(sdef)
    x0, x1, y0, y1 = sym_bbox(sdef)
    _, top = xf(sx, sy, rot, 0, max(y1, y0) if rot in (0, 180) else 0)
    ext = max(abs(x0), abs(x1), abs(y0), abs(y1))
    hide = ["hide"] if power else []
    eff = lambda h=False: ["effects", ["font", ["size", 1.27, 1.27]]] + (["hide"] if h else [])
    if rot in (0, 180):
        rpos = (sx, sy - (y1 if rot == 0 else -y0) - 2.54)
        vpos = (sx, sy + (-y0 if rot == 0 else y1) + 2.54)
    else:
        rpos = (sx + ext + 1.27, sy - 1.27)
        vpos = (sx + ext + 1.27, sy + 1.27)
    s = ["symbol", ["lib_id", Q(lib_id)], ["at", sx, sy, rot], ["unit", 1],
         ["in_bom", "no" if power else "yes"], ["on_board", "no" if power else "yes"],
         ["dnp", "yes" if dnp else "no"], ["uuid", U("sym", ref)],
         ["property", Q("Reference"), Q(ref), ["at", rpos[0], rpos[1], 0], eff(power)],
         ["property", Q("Value"), Q(value), ["at", vpos[0], vpos[1], 0], eff()],
         ["property", Q("Footprint"), Q(fp), ["at", sx, sy, 0], eff(True)],
         ["property", Q("Datasheet"), Q("~"), ["at", sx, sy, 0], eff(True)]]
    for k, v in (fields or {}).items():
        s.append(["property", Q(k), Q(v), ["at", sx, sy, 0], eff(True)])
    for num in sp:
        s.append(["pin", Q(num), ["uuid", U("pin", ref, num)]])
    s.append(["instances", ["project", Q(D.PROJECT),
                            ["path", Q("/" + ROOT_UUID), ["reference", Q(ref)], ["unit", 1]]]])
    items.append(s)
    done = set()
    for num, net in pins.items():
        px, py, pa, _ = sp[str(num)]
        x, y = xf(sx, sy, rot, px, py)
        if (x, y) in done:
            continue
        done.add((x, y))
        o = (pa + rot + 180) % 360
        dx, dy = round(math.cos(math.radians(o)) * STUB, 2), round(-math.sin(math.radians(o)) * STUB, 2)
        items.append(["wire", ["pts", ["xy", x, y], ["xy", x + dx, y + dy]],
                      ["stroke", ["width", 0], ["type", "default"]], ["uuid", U("w", ref, num)]])
        items.append(label_at(net, round(x + dx, 2), round(y + dy, 2), int(o)))
    for num in nc:
        px, py, pa, _ = sp[str(num)]
        x, y = xf(sx, sy, rot, px, py)
        items.append(["no_connect", ["at", x, y], ["uuid", U("nc", ref, num)]])


for p in D.PARTS:
    fields = {"Manufacturer": p["mfr"], "MPN": p["mpn"], "Description": p["desc"]}
    x, y, r = p["sch"]
    place(p["ref"], p["sym"], p["value"], g(x), g(y), r, p["pins"], p.get("nc_pins", ()), fields, p["fp"], p.get("dnp", False))

for i, (net, (x, y)) in enumerate(D.PWR_FLAGS):
    place("#FLG0%d" % (i + 1), "power:PWR_FLAG", "PWR_FLAG", g(x), g(y), 0, {1: net}, power=True)


def text(t, x, y, size=2.0, bold=False):
    f = ["font", ["size", size, size]] + (["bold"] if bold else [])
    items.append(["text", Q(t), ["at", x, y, 0], ["effects", f, ["justify", "left", "bottom"]], ["uuid", U("txt", t[:20], x, y)]])


text("DANGER - MAINS VOLTAGE (120 VAC): J1, F1, RV1, PS1 input, K1 contacts. Isolated from SELV by PS1 (3000 VAC) and K1 coil/contact barrier.", 20.32, 25.4, 2.0, True)
text("Relay contacts switch the lamp: LINE -> K1 -> LOAD. Neutral is required (feeds PS1). F1 is 125 VAC rated: US 120 V only.", 20.32, 30.48, 1.6)
text("SELV 5 V / 3.3 V - power, relay driver", 20.32, 111.76, 2.0, True)
text("ESP32-C3-MINI-1U (external antenna on U.FL): WiFi CSI motion sensing + relay control. GPIO4 = relay, GPIO5 = light button, GPIO3 = status LED.", 20.32, 180.34, 2.0, True)
text("Program over native USB through J2 Tag-Connect pads (5V, D+, D-, GND). NEVER connect J2 while mains is connected.", 20.32, 185.42, 1.6)
text("Strapping: GPIO8 and GPIO2 pulled high, GPIO9 high (BOOT button pulls low).", 20.32, 274.32, 1.6)

sch = ["kicad_sch", ["version", 20230121], ["generator", "eeschema"], ["uuid", ROOT_UUID], ["paper", "A3"],
       ["title_block", ["title", Q("WiFi-sensing smart light switch")], ["date", Q("2026-12-17")], ["rev", Q("B (compact prototype)")],
        ["company", Q("")], ["comment", 1, Q("Rev B compact: ESP32-C3-MINI-1U + Mean Well IRM-03-5 + Omron G5NB relay")],
        ["comment", 2, Q("Unreviewed prototype design - requires mains-safety review before use")]],
       ["lib_symbols"] + list(libs.values())] + items + [["sheet_instances", ["path", Q("/"), ["page", Q("1")]]]]

out = sys.argv[1] if len(sys.argv) > 1 else "/home/claude/switch/smart_switch_b/smart_switch.kicad_sch"
open(out, "w").write(dump(sch) + "\n")
print("wrote", out, len(items), "items")
