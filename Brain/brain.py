#!/usr/bin/env python3
"""
brain.py — the estimating "brain" for VDE Takeoff.

Consumes the .takeoff.json exported by the canvas (symbols with room tags,
room boxes, per-page calibration), applies NEC-based assembly selection,
explodes assemblies into a BOM, splits rough-in vs trim, prices materials,
computes labor with project factors, and writes:

  out/bom_complete.csv        full project BOM
  out/rough_in_order.csv      rough-in material order (package-rounded)
  out/trim_order.csv          trim material order (package-rounded)
  out/service_order.csv       service & panel order
  out/nec_findings.txt        completeness findings with citations
  out/estimate_summary.json   totals for the CRM one-pager

Usage:
  python3 brain.py project.takeoff.json [--out out] [--config config.json]

Stdlib only. Pricing/labor values in assemblies.json are placeholders.
"""
import argparse, csv, json, math, os, sys
from collections import defaultdict

import nec_knowledge as nec
import neca_labor

# ---------------------------------------------------------------------------
DEFAULT_CONFIG = {
    "labor_rate_cost": 54.00,          # internal cost per hour (25-138 Schuster actual blended: $12,920.97 / 237.75 h = $54.35)
    "labor_rate_sell": 95.00,          # hourly rate (legacy markup pricing only)
    "pricing_method": "margin",        # "margin": price = total cost / (1 - profit_margin)
    "profit_margin": 0.125,            # 12.5% profit margin on the selling price
    "material_markup": 0.30,           # legacy markup pricing only
    "waste_factor_wire": 0.10,
    "waste_factor_other": 0.05,
    # phase adders as % of (rough+trim+service) base hours
    "labor_adders": {"layout": 0.05, "testing": 0.04, "punch": 0.03, "project_mgmt": 0.06},
    # project-level labor factors (multiplied together over base hours)
    "labor_factors": {},               # e.g. {"two_story": 1.08, "difficult_attic": 1.15}
    "overhead_pct": 0.12,
    "permit_allowance": 450.00,
    "room_snap_ft": 8.0,               # snap symbols to nearest room box within this range
    "labor_method": "assembly",        # "assembly" (per-drop hours) or "neca" (per-material units)
    "neca_column": 1,                  # NECA MLU difficulty column 1-3
}

PHASES = ("rough", "trim", "service")


def load_json(path):
    with open(path) as f:
        return json.load(f)


def room_dims_ft(room, calib):
    fpp = calib.get(str(room["page"])) or calib.get(room["page"])
    if not fpp:
        return None, None
    return room["w"] * fpp, room["h"] * fpp


def assign_rooms(symbols, rooms, calib=None, snap_ft=8.0):
    """Room classification: point-in-bounding-box, smallest room wins (mirrors
    the canvas assignRooms). OCR-detected boxes undershoot the real room, so a
    symbol inside no box snaps to the nearest room edge within snap_ft (using
    page calibration; ~60 pt when uncalibrated). Stamps a geometric _room_id on
    every locatable symbol so first-device tracking distinguishes same-named
    rooms; only fills room/roomType on symbols the canvas left untagged, so
    re-running the brain never overrides canvas tags."""
    calib = calib or {}
    n = 0
    for s in symbols:
        best, best_a = None, float("inf")
        for r in rooms:
            if r.get("page") != s.get("page"):
                continue
            if r["x"] <= s["x"] <= r["x"] + r["w"] and r["y"] <= s["y"] <= r["y"] + r["h"]:
                a = r["w"] * r["h"]
                if a < best_a:
                    best, best_a = r, a
        if not best:
            fpp = calib.get(str(s.get("page"))) or calib.get(s.get("page"))
            tol = (snap_ft / fpp) if fpp else 60.0
            best_d = float("inf")
            for r in rooms:
                if r.get("page") != s.get("page"):
                    continue
                dx = max(r["x"] - s["x"], 0, s["x"] - (r["x"] + r["w"]))
                dy = max(r["y"] - s["y"], 0, s["y"] - (r["y"] + r["h"]))
                d = math.hypot(dx, dy)
                if d <= tol and (d < best_d or (d == best_d and r["w"] * r["h"] < best_a)):
                    best, best_d, best_a = r, d, r["w"] * r["h"]
        if best:
            s["_room_id"] = best.get("id")
        if not s.get("roomType") and best:
            s["room"], s["roomType"] = best["name"], best.get("roomType")
            n += 1
    return n


# ---------------------------------------------------------------------------
def run(takeoff_path, out_dir, config):
    here = os.path.dirname(os.path.abspath(__file__))
    data = load_json(takeoff_path)
    lib = load_json(os.path.join(here, "assemblies.json"))
    materials, assemblies = lib["materials"], lib["assemblies"]

    symbols = data.get("symbols", [])
    rooms = data.get("rooms", [])
    calib = data.get("calibration", {})

    # ---- room areas / sqft (interior only) --------------------------------
    total_sqft = 0.0
    room_len_ft = {}
    for r in rooms:
        w, h = room_dims_ft(r, calib)
        if w and h:
            room_len_ft[r["id"]] = max(w, h)
            if r.get("roomType") != "exterior":
                total_sqft += w * h
        else:
            room_len_ft[r["id"]] = None

    # ---- NEC transform pass: pick effective assembly per symbol -----------
    notes = []
    n_assigned = assign_rooms(symbols, rooms, calib, config.get("room_snap_ft", 8.0))
    if n_assigned:
        notes.append(f"room classification: {n_assigned} symbol(s) tagged by x-y bounding box (brain fallback)")
    seen_first_recep = set()
    placed = []                      # (symbol, assembly_id)
    for s in symbols:
        key = (s.get("page"), s.get("_room_id") or s.get("room"))
        first = False
        if s.get("symbolType") == "receptacle" and s.get("roomType") in nec.GFCI_ROOMTYPES:
            if key not in seen_first_recep:
                seen_first_recep.add(key)
                first = True
        asm_id, note = nec.effective_assembly(s, first)
        if asm_id not in assemblies:
            notes.append(f"! no assembly defined for '{asm_id}' ({s.get('id','?')[:8]}) — skipped")
            continue
        if note:
            notes.append(f"{s.get('room') or 'untagged'}: {note}")
        placed.append((s, asm_id))

    # ---- explode assemblies -> BOM + labor --------------------------------
    finish_subs = lib.get("finish_subs", {})
    bom = defaultdict(float)         # (item, phase) -> qty
    labor = defaultdict(float)       # phase -> hours (assembly method)
    for s, asm_id in placed:
        asm = assemblies[asm_id]
        subs = finish_subs.get(s.get("finish") or "", {})
        for comp in asm["materials"]:
            item = subs.get(comp["item"], comp["item"])
            if item not in materials:
                item = comp["item"]
            bom[(item, comp["phase"])] += comp["qty"]
        for ph, hrs in asm.get("labor_hours", {}).items():
            labor[ph] += hrs

    # ---- counted site items (no canvas position; see takeoff.html siteBox) --
    n_site = 0
    for aid, n in (data.get("site_items") or {}).items():
        if not n:
            continue
        if aid not in assemblies:
            notes.append(f"! no assembly for site item '{aid}' — skipped")
            continue
        a = assemblies[aid]
        for comp in a["materials"]:
            bom[(comp["item"], comp["phase"])] += comp["qty"] * n
        for ph, hrs in a.get("labor_hours", {}).items():
            labor[ph] += hrs * n
        n_site += n
        notes.append(f"site: {n} × {aid}")

    # ---- panel schedule from NEC required circuits -------------------------
    for item, qty, desc in nec.breaker_schedule(rooms, symbols, total_sqft):
        bom[(item, "service")] += qty
        notes.append(f"panel: +{qty} × {materials[item]['desc']} — {desc}")

    # ---- NECA-style labor units from installed quantities (pre-waste) -------
    neca_col = config.get("neca_column", 1)
    neca_hours, neca_unmapped = neca_labor.labor_for_bom(bom, neca_col)
    if config.get("labor_method", "assembly") == "neca":
        labor = defaultdict(float, neca_hours)
        notes.append(f"labor: NECA-style units, column {neca_col} "
                     f"({sum(neca_hours.values()):.1f} h from BOM)")
        if neca_unmapped:
            notes.append(f"labor: no NECA unit for {len(neca_unmapped)} item(s): "
                         + ", ".join(neca_unmapped[:8]))

    # ---- waste factors: wire + consumable fittings only; devices stay exact
    for (item, ph) in list(bom):
        cat = materials[item]["category"]
        if cat in ("wire", "low_voltage"):
            bom[(item, ph)] *= (1 + config["waste_factor_wire"])
        elif cat == "fittings":
            bom[(item, ph)] *= (1 + config["waste_factor_other"])

    # ---- price BOM ----------------------------------------------------------
    lines = []
    for (item, ph), qty in sorted(bom.items()):
        m = materials[item]
        qty_r = math.ceil(qty) if m["uom"] in ("EA", "LOT") else round(qty, 1)
        ext = qty_r * m["unit_cost"]
        pkgs = math.ceil(qty_r / m["package_qty"]) if m["package_qty"] > 1 else None
        lines.append(dict(item=item, desc=m["desc"], phase=ph, qty=qty_r, uom=m["uom"],
                          unit_cost=m["unit_cost"], ext_cost=round(ext, 2),
                          category=m["category"], package_qty=m["package_qty"],
                          order_pkgs=pkgs))
    material_cost = round(sum(l["ext_cost"] for l in lines), 2)

    # ---- labor: factors + adders -------------------------------------------
    base_hours = sum(labor.values())
    factor = 1.0
    for name, f in config.get("labor_factors", {}).items():
        factor *= f
        notes.append(f"labor factor applied: {name} ×{f}")
    adj = {ph: h * factor for ph, h in labor.items()}
    for name, pct in config["labor_adders"].items():
        adj[name] = base_hours * factor * pct
    total_hours = sum(adj.values())
    labor_cost = total_hours * config["labor_rate_cost"]
    labor_sell = total_hours * config["labor_rate_sell"]

    # ---- findings & load calc ----------------------------------------------
    findings = nec.completeness_findings(rooms, symbols, room_len_ft)
    checklist = nec.required_circuit_checklist(rooms)
    loadcalc = nec.load_calc_220_82(total_sqft)

    # ---- totals --------------------------------------------------------------
    if config.get("pricing_method", "margin") == "margin":
        # cost-plus-margin: price carries a fixed profit margin on the sell price
        base_cost = material_cost + labor_cost + config["permit_allowance"]
        overhead = round(base_cost * config["overhead_pct"], 2)
        total_cost = round(base_cost + overhead, 2)
        margin = config.get("profit_margin", 0.125)
        price = round(total_cost / (1.0 - margin), 2)
        profit = round(price - total_cost, 2)
        material_sell = material_cost          # informational — no separate markup
        labor_sell = round(labor_cost, 2)
    else:
        # legacy markup pricing
        material_sell = material_cost * (1 + config["material_markup"])
        subtotal = material_sell + labor_sell + config["permit_allowance"]
        overhead = round(subtotal * config["overhead_pct"], 2)
        total_cost = round(material_cost + labor_cost + config["permit_allowance"] + overhead, 2)
        price = round(subtotal + overhead, 2)
        margin = round((price - total_cost) / price, 4) if price else 0.0
        profit = round(price - total_cost, 2)

    summary = dict(
        source_file=os.path.basename(takeoff_path),
        code_cycle=nec.CODE_CYCLE,
        device_count=len(placed),
        rooms=len(rooms),
        approx_sqft=round(total_sqft),
        material_cost=material_cost,
        material_sell=round(material_sell, 2),
        labor_hours_by_phase={k: round(v, 1) for k, v in sorted(adj.items())},
        labor_hours_total=round(total_hours, 1),
        labor_method=config.get("labor_method", "assembly"),
        labor_hours_neca={"column": neca_col,
                          "by_phase": {k: round(v, 1) for k, v in sorted(neca_hours.items())},
                          "total": round(sum(neca_hours.values()), 1)},
        labor_cost=round(labor_cost, 2),
        labor_sell=round(labor_sell, 2),
        permit_allowance=config["permit_allowance"],
        overhead=round(overhead, 2),
        pricing_method=config.get("pricing_method", "margin"),
        total_cost=total_cost,
        profit_margin=margin,
        profit=profit,
        selling_price=price,
        load_calc=loadcalc,
        nec_findings=len(findings),
    )

    # ---- write outputs --------------------------------------------------------
    os.makedirs(out_dir, exist_ok=True)

    def write_csv(name, rows, phase=None):
        path = os.path.join(out_dir, name)
        cols = ["item", "desc", "phase", "qty", "uom", "order_pkgs", "package_qty",
                "unit_cost", "ext_cost", "category"]
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for l in rows:
                if phase is None or l["phase"] == phase:
                    w.writerow({c: l[c] for c in cols})
        return path

    write_csv("bom_complete.csv", lines)
    write_csv("rough_in_order.csv", lines, "rough")
    write_csv("trim_order.csv", lines, "trim")
    write_csv("service_order.csv", lines, "service")

    with open(os.path.join(out_dir, "nec_findings.txt"), "w") as f:
        f.write(f"NEC {nec.CODE_CYCLE} takeoff review — {os.path.basename(takeoff_path)}\n")
        f.write("(estimating aid, not a compliance guarantee)\n\n")
        f.write("— Findings —\n")
        if not findings:
            f.write("  none\n")
        for fd in findings:
            f.write(f"  [{fd['severity']}] p{fd['page']} {fd['room']}: {fd['message']} [{fd['citation']}]\n")
        f.write("\n— Required circuits (210.11(C)) —\n")
        for c in checklist:
            f.write(f"  {'[x]' if c['applicable'] else '[ ]'} {c['desc']} [{c['citation']}] — {c['note']}\n")
        f.write("\n— Assembly substitutions & panel notes —\n")
        for n in notes:
            f.write(f"  {n}\n")

    with open(os.path.join(out_dir, "estimate_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)

    # ---- console report ---------------------------------------------------------
    print(f"VDE Brain — {os.path.basename(takeoff_path)}  (NEC {nec.CODE_CYCLE})")
    print(f"  devices: {len(placed)}   rooms: {len(rooms)}   ~{round(total_sqft)} sq ft")
    print(f"  material cost   ${material_cost:>10,.2f}   sell ${material_sell:,.2f}")
    print(f"  labor hours     {total_hours:>10.1f}   " +
          " ".join(f"{k}:{v:.1f}" for k, v in sorted(adj.items())))
    print(f"  labor cost      ${labor_cost:>10,.2f}")
    print(f"  NECA check      {sum(neca_hours.values()):>10.1f} h  (col {neca_col}, "
          f"method in use: {config.get('labor_method', 'assembly')})")
    print(f"  total cost      ${total_cost:>10,.2f}   (materials + labor + permit + overhead)")
    print(f"  profit          ${profit:>10,.2f}   ({margin*100:.1f}% margin)")
    print(f"  selling price   ${price:>10,.2f}")
    if loadcalc:
        print(f"  load calc [{loadcalc['citation']}]: {loadcalc['amps']}A -> {loadcalc['service_suggestion']} ({loadcalc['note']})")
    print(f"  NEC findings: {len(findings)} (see nec_findings.txt)")
    for fd in findings[:8]:
        print(f"    [{fd['severity']}] p{fd['page']} {fd['room']}: {fd['message']} [{fd['citation']}]")
    if len(findings) > 8:
        print(f"    … {len(findings)-8} more")
    print(f"  outputs -> {out_dir}/")
    return dict(summary=summary, findings=findings, checklist=checklist, notes=notes,
                lines=lines)


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="VDE estimating brain")
    ap.add_argument("takeoff", help="path to .takeoff.json from the canvas")
    ap.add_argument("--out", default="out", help="output directory")
    ap.add_argument("--config", help="optional config.json overriding defaults")
    args = ap.parse_args()

    cfg = dict(DEFAULT_CONFIG)
    if args.config:
        cfg.update(load_json(args.config))
    if not os.path.exists(args.takeoff):
        sys.exit(f"takeoff file not found: {args.takeoff}")
    run(args.takeoff, args.out, cfg)
