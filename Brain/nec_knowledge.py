"""
NEC knowledge module — 2023 NEC (residential dwelling units) + IRC smoke/CO.

This is the code-driven ruleset the brain applies to takeoff data.
It is an ESTIMATING AID for takeoff completeness and assembly selection,
not a compliance guarantee. Local amendments vary; set CODE_CYCLE per project.
"""

CODE_CYCLE = "2023"

# ---------------------------------------------------------------------------
# 210.8(A) — GFCI protection required for 125V 15/20A receptacles in these
# dwelling locations (room types as tagged by the takeoff canvas).
# ---------------------------------------------------------------------------
GFCI_ROOMTYPES = {
    "bathroom":  "210.8(A)(1)",
    "garage":    "210.8(A)(2)",
    "exterior":  "210.8(A)(3)",
    "crawl":     "210.8(A)(4)",
    "basement":  "210.8(A)(5)",
    "kitchen":   "210.8(A)(6)",
    "laundry":   "210.8(A)(10)",   # laundry areas (2020+)
    "utility":   "210.8(A)(7)",    # sink-area/utility conservative default
}

# 210.11(C) rooms whose receptacles ride required 20A circuits -> 12/2 + 20A GFCI
# first device (assemblies gfci20 / recep20 instead of gfci / receptacle).
CIRCUIT_20A_ROOMTYPES = {
    "kitchen":  "210.11(C)(1)",   # small-appliance circuits
    "laundry":  "210.11(C)(2)",
    "bathroom": "210.11(C)(3)",
    "garage":   "210.11(C)(4)",   # 2023
}

# Unfinished/utility spaces where a decorative-fixture allowance is replaced by
# a keyless lampholder (210.70(A)(3) illumination, builder-grade practice).
KEYLESS_ROOMTYPES = {"garage", "basement", "crawl", "utility", "attic"}

# Size/voltage variants chosen in the canvas dropdown: (symbolType, variant)
# -> assembly id. Room-based NEC upgrades take precedence over variants.
VARIANT_ASSEMBLIES = {
    ("receptacle", "20a"):     "recep20",
    ("gfci", "20a"):           "gfci20",
    ("appliance", "dryer30"):  "appliance.dryer30",
    ("appliance", "range50"):  "appliance.range50",
    ("can", "4in"):            "can.4in",
    ("can", "slope"):          "can.slope",
    ("panel", "100a"):         "panel.100a",
    ("panel", "sub225"):       "panel.sub225",
    ("service", "100a"):       "service.100a",
}

# ---------------------------------------------------------------------------
# 210.12(A) — AFCI protection: virtually all 120V 15/20A branch circuits
# supplying outlets/devices in dwelling habitable + most other areas.
# Practical breaker selection: where BOTH AFCI and GFCI apply -> dual-function.
# ---------------------------------------------------------------------------
AFCI_ROOMTYPES = {
    "bedroom", "living", "dining", "office", "hallway", "foyer", "closet",
    "kitchen", "laundry", "stairway", "pantry", "utility", "basement", "other",
}
AFCI_CITATION = "210.12(A)"

# 406.12 — tamper-resistant receptacles required in essentially all dwelling
# locations. Handled by making TR the BASE assembly, not a per-symbol check.
TR_CITATION = "406.12"
# 406.9(A)/(B) — damp/wet locations: WR receptacles + in-use covers.
WR_CITATION = "406.9"

# ---------------------------------------------------------------------------
# 210.70(A) — required lighting outlets (wall-switch-controlled) in every
# habitable room + bathrooms, hallways, stairways, garages, exterior entrances.
# ---------------------------------------------------------------------------
LIGHTING_REQUIRED_ROOMTYPES = {
    "bedroom", "living", "dining", "office", "kitchen", "bathroom",
    "hallway", "stairway", "garage", "foyer", "laundry", "basement",
}
LIGHTING_CITATION = "210.70(A)"
LIGHT_SYMBOLS = {"can", "fixture", "wafer", "keyless", "ceiling_fan", "undercab"}
SWITCH_SYMBOLS = {"switch", "switch3", "switch4", "dimmer", "occ_sensor"}
RECEP_SYMBOLS = {"receptacle", "gfci", "wr", "floor_recep", "usb_recep"}

# ---------------------------------------------------------------------------
# 210.11(C) — required branch circuits for dwellings.
# ---------------------------------------------------------------------------
REQUIRED_CIRCUITS = [
    {"key": "small_appliance", "count": 2, "amps": 20, "citation": "210.11(C)(1)",
     "desc": "Small-appliance circuits (kitchen/dining)", "needs_roomtype": "kitchen",
     "breaker": "BKR_20_DF"},
    {"key": "laundry", "count": 1, "amps": 20, "citation": "210.11(C)(2)",
     "desc": "Laundry circuit", "needs_roomtype": "laundry", "breaker": "BKR_20_DF"},
    {"key": "bathroom", "count": 1, "amps": 20, "citation": "210.11(C)(3)",
     "desc": "Bathroom receptacle circuit", "needs_roomtype": "bathroom",
     "breaker": "BKR_20_GFCI"},
    {"key": "garage", "count": 1, "amps": 20, "citation": "210.11(C)(4)",
     "desc": "Garage receptacle circuit (2023)", "needs_roomtype": "garage",
     "breaker": "BKR_20_GFCI"},
]

# General lighting circuits: rule-of-thumb 1× 15A AFCI per N sq ft.
SQFT_PER_GENERAL_CIRCUIT = 600

# ---------------------------------------------------------------------------
# IRC R314/R315 (building code, but electrician's scope): smoke alarms in each
# bedroom, outside each sleeping area, and on every level; CO outside sleeping
# areas / each level in dwellings with fuel appliances or attached garage.
# ---------------------------------------------------------------------------
SMOKE_CITATION = "IRC R314/R315"

# 210.52(H) — hallways 10 ft or more need at least one receptacle.
HALLWAY_CITATION = "210.52(H)"
HALLWAY_MIN_FT = 10.0


# ===========================================================================
# Assembly selection (the NEC transform applied per symbol)
# ===========================================================================
def effective_assembly(symbol, first_recep_in_room):
    """Return (assembly_id, note_or_None) for a placed symbol after NEC rules.

    - Receptacle in an exterior room -> WR GFCI + in-use cover (406.9, 210.8(A)(3))
    - Receptacle in a GFCI room type -> first device in that room becomes the
      GFCI device; downstream receptacles are standard (protected in-circuit).
    """
    stype = symbol.get("symbolType")
    rtype = symbol.get("roomType")

    if stype == "receptacle":
        if rtype == "exterior":
            return "wr", f"auto-upgraded to WR GFCI w/ in-use cover [{WR_CITATION}, 210.8(A)(3)]"
        if rtype in CIRCUIT_20A_ROOMTYPES:
            cite = f"{GFCI_ROOMTYPES[rtype]}, {CIRCUIT_20A_ROOMTYPES[rtype]}"
            if first_recep_in_room:
                return "gfci20", f"auto-upgraded to 20A GFCI on 12/2 ({cite}) — first device in {symbol.get('room')}"
            return "recep20", f"12/2 downstream of 20A GFCI in {symbol.get('room')} ({cite})"
        if rtype in GFCI_ROOMTYPES:
            if first_recep_in_room:
                return "gfci", f"auto-upgraded to GFCI ({GFCI_ROOMTYPES[rtype]}) — first device in {symbol.get('room')}"
            return "receptacle", f"downstream of GFCI in {symbol.get('room')} ({GFCI_ROOMTYPES[rtype]})"

    if stype == "gfci":
        if rtype == "exterior":
            return "wr", f"gfci symbol in exterior -> WR GFCI + in-use cover [{WR_CITATION}, 210.8(A)(3)]"
        if rtype in CIRCUIT_20A_ROOMTYPES:
            return "gfci20", f"gfci symbol upgraded to 20A on 12/2 ({CIRCUIT_20A_ROOMTYPES[rtype]})"

    if stype in ("usb_recep", "floor_recep") and rtype in GFCI_ROOMTYPES:
        return stype, (f"NOTE: {stype} in {symbol.get('room')} requires GFCI protection "
                       f"upstream or at breaker ({GFCI_ROOMTYPES[rtype]}) — not in assembly")

    if stype == "fixture" and rtype in KEYLESS_ROOMTYPES:
        return "keyless", f"fixture allowance -> keyless lampholder in {rtype} [{LIGHTING_CITATION}(3)]"

    # size/voltage variant chosen in the canvas (room rules above already won)
    v = symbol.get("variant")
    if v and (stype, v) in VARIANT_ASSEMBLIES:
        return VARIANT_ASSEMBLIES[(stype, v)], f"variant: {stype} -> {VARIANT_ASSEMBLIES[(stype, v)]}"

    return stype, None


# ===========================================================================
# Room completeness checks (findings, not blockers)
# ===========================================================================
def completeness_findings(rooms, symbols, room_len_ft):
    """rooms: list of room dicts; symbols: list with .room/.roomType set.
    room_len_ft: {room_id: longest side in feet or None}."""
    findings = []
    by_room = {}
    for s in symbols:
        if s.get("room"):
            by_room.setdefault((s["page"], s["room"]), []).append(s)

    pages_with_rooms = set()
    for r in rooms:
        pages_with_rooms.add(r["page"])
        syms = by_room.get((r["page"], r["name"]), [])
        types = {s["symbolType"] for s in syms}
        rt = r.get("roomType")

        # 210.70 lighting outlet + switch
        if rt in LIGHTING_REQUIRED_ROOMTYPES:
            if not (types & LIGHT_SYMBOLS):
                findings.append(dict(severity="warn", room=r["name"], page=r["page"],
                    citation=LIGHTING_CITATION,
                    message="no lighting outlet found — switched light required"))
            elif not (types & SWITCH_SYMBOLS):
                findings.append(dict(severity="warn", room=r["name"], page=r["page"],
                    citation=LIGHTING_CITATION,
                    message="light present but no wall switch found"))

        # bedrooms: smoke alarm (IRC R314)
        if rt == "bedroom" and "smoke" not in types:
            findings.append(dict(severity="warn", room=r["name"], page=r["page"],
                citation=SMOKE_CITATION, message="bedroom has no smoke detector"))

        # GFCI rooms with zero receptacles at all
        if rt in ("bathroom", "kitchen", "garage", "laundry") and not (types & RECEP_SYMBOLS):
            findings.append(dict(severity="warn", room=r["name"], page=r["page"],
                citation="210.52", message=f"{rt} has no receptacle in takeoff"))

        # stairway 3-way control (210.70(A)(2))
        if rt == "stairway" and "switch3" not in types:
            findings.append(dict(severity="info", room=r["name"], page=r["page"],
                citation="210.70(A)(2)",
                message="stairway with 6+ risers requires 3-way control top and bottom"))

        # hallway >= 10 ft needs a receptacle (210.52(H))
        if rt == "hallway":
            ln = room_len_ft.get(r["id"])
            if ln and ln >= HALLWAY_MIN_FT and not (types & RECEP_SYMBOLS):
                findings.append(dict(severity="warn", room=r["name"], page=r["page"],
                    citation=HALLWAY_CITATION,
                    message=f"hallway ~{ln:.0f} ft has no receptacle (>=10 ft requires one)"))

    # smoke per level (page = level, roughly)
    smoke_pages = {s["page"] for s in symbols if s["symbolType"] == "smoke"}
    for pg in sorted(pages_with_rooms):
        if pg not in smoke_pages:
            findings.append(dict(severity="warn", room="(level)", page=pg,
                citation=SMOKE_CITATION,
                message=f"page {pg}: no smoke detector on this level"))
    return findings


# ===========================================================================
# Panel / breaker schedule heuristic
# ===========================================================================
def breaker_schedule(rooms, symbols, total_sqft):
    """Return list of (breaker_item, qty, description) for the service order."""
    roomtypes = {r.get("roomType") for r in rooms}
    sched = []

    # general lighting/receptacle circuits — 15A AFCI
    if total_sqft:
        n = max(2, round(total_sqft / SQFT_PER_GENERAL_CIRCUIT + 0.499))
    else:
        n = max(2, len([s for s in symbols if s["symbolType"] in RECEP_SYMBOLS]) // 8)
    sched.append(("BKR_15_AFCI", n, f"General circuits ({AFCI_CITATION} AFCI)"))

    # required circuits present if the room type exists in the takeoff
    for rc in REQUIRED_CIRCUITS:
        if rc["needs_roomtype"] in roomtypes:
            sched.append((rc["breaker"], rc["count"], f"{rc['desc']} [{rc['citation']}]"))

    # dedicated appliance circuits from placed symbols
    n_app = sum(1 for s in symbols if s["symbolType"] == "appliance")
    if n_app:
        sched.append(("BKR_20_DF", n_app, "Dedicated appliance circuits (as placed)"))
    if any(s["symbolType"] == "ev" for s in symbols):
        sched.append(("BKR_50_2P_GFCI", 1, "EVSE 50A [625.54 GFCI]"))
    if any(s["symbolType"] == "smoke" for s in symbols):
        sched.append(("BKR_15_AFCI", 1, "Smoke/CO interconnect circuit"))
    return sched


def required_circuit_checklist(rooms):
    roomtypes = {r.get("roomType") for r in rooms}
    out = []
    for rc in REQUIRED_CIRCUITS:
        applicable = rc["needs_roomtype"] in roomtypes
        out.append(dict(desc=rc["desc"], citation=rc["citation"],
                        applicable=applicable,
                        note="included" if applicable else "room type not in takeoff"))
    return out


# ===========================================================================
# 220.82 optional-method load calc (informative)
# ===========================================================================
def load_calc_220_82(total_sqft, appliances_va=None):
    """appliances_va: dict name->VA; defaults are typical all-electric-lite."""
    if not total_sqft:
        return None
    if appliances_va is None:
        appliances_va = {"range": 8000, "dryer": 5000, "water_heater": 4500,
                         "dishwasher": 1200, "disposal": 800, "microwave": 1500}
    general = 3 * total_sqft + 1500 * 2 + 1500        # 3VA/sqft + 2 SA + laundry
    other = general + sum(appliances_va.values())
    demand = 10000 + max(0, other - 10000) * 0.40 if other > 10000 else other
    amps = demand / 240
    return dict(citation="220.82", sqft=round(total_sqft),
                connected_va=round(other), demand_va=round(demand),
                amps=round(amps, 1),
                service_suggestion="200A" if amps > 100 else "100–150A",
                note="informative only — HVAC excluded; add largest of heat/AC per 220.82(C)")
