import json, sys
sys.path.insert(0, "/home/claude/switch/gen_b")
import design as D
PRJ = "/home/claude/switch/smart_switch_b"
def nc(name, clr, w, via=0.6, drill=0.3):
    return {"bus_width": 12, "clearance": clr, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
            "diff_pair_width": 0.2, "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
            "name": name, "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)",
            "track_width": w, "via_diameter": via, "via_drill": drill, "wire_width": 6}
pats = [{"netclass": "MAINS_HI", "pattern": n} for n in sorted(D.MAINS_HI)] + \
       [{"netclass": "MAINS_LO", "pattern": n} for n in sorted(D.MAINS_LO)] + \
       [{"netclass": "POWER", "pattern": n} for n in ("+5V", "+5V_PSU", "+3V3", "GND", "COIL_N")]
pro = {
  "board": {"design_settings": {
      "defaults": {"board_outline_line_width": 0.1, "copper_line_width": 0.2, "copper_text_size_h": 1.5,
                   "copper_text_size_v": 1.5, "copper_text_thickness": 0.3, "silk_line_width": 0.12,
                   "silk_text_size_h": 1.0, "silk_text_size_v": 1.0, "silk_text_thickness": 0.15},
      "rules": {"min_clearance": 0.2, "min_copper_edge_clearance": 0.4, "min_track_width": 0.2,
                "min_via_annular_width": 0.13, "min_via_diameter": 0.6, "min_through_hole_diameter": 0.3,
                "min_hole_clearance": 0.25, "min_hole_to_hole": 0.25, "min_silk_clearance": 0.0,
                "solder_mask_clearance": 0.0, "solder_mask_min_width": 0.0},
      "track_widths": [0.0, 0.25, 0.6, 1.0, 2.5], "via_dimensions": [{"diameter": 0.0, "drill": 0.0}]}},
  "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
  "meta": {"filename": "smart_switch.kicad_pro", "version": 1},
  "net_settings": {"classes": [nc("Default", 0.2, 0.25), nc("POWER", 0.2, 0.6),
                               nc("MAINS_LO", 2.4, 1.0, 2.4, 1.0), nc("MAINS_HI", 2.4, 2.5, 3.0, 1.2)],
                   "meta": {"version": 3}, "net_colors": None, "netclass_assignments": None,
                   "netclass_patterns": pats},
  "pcbnew": {"last_paths": {}, "page_layout_descr_file": ""},
  "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
  "sheets": [], "text_variables": {}}
json.dump(pro, open(PRJ + "/smart_switch.kicad_pro", "w"), indent=2)
open(PRJ + "/fp-lib-table", "w").write('(fp_lib_table\n  (version 7)\n  (lib (name "Project")(type "KiCad")(uri "${KIPRJMOD}/Project.pretty")(options "")(descr "ESP32-C3-MINI-1 from Espressif official KiCad library"))\n)\n')
open(PRJ + "/sym-lib-table", "w").write('(sym_lib_table\n  (version 7)\n  (lib (name "Project")(type "KiCad")(uri "${KIPRJMOD}/Project.kicad_sym")(options "")(descr "Project symbols"))\n)\n')
print("ok")
