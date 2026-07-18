"""
NECA-style labor units for the estimating brain.

Modeled on the structure of the NECA Manual of Labor Units (MLU): hours per
installed unit, three difficulty columns —
  column 1: normal    (new construction, good access, under 10 ft)
  column 2: difficult (renovation, occupied space, 10-25 ft heights)
  column 3: very difficult (congested/finished space, over 25 ft)

IMPORTANT: the actual MLU is licensed by NECA and updated annually. The values
below are industry-typical APPROXIMATIONS of the residential units so the brain
can price labor per material line; replace with your MLU edition's figures.

Units are hours per uom of the material (per EA, or per FT for wire/raceway).
Consumables whose labor the MLU folds into the parent unit (staples, wirenuts,
connectors, plates on devices) carry 0 where appropriate.
"""

# item -> (col1, col2, col3) hours per uom unit
LABOR_UNITS = {
    # boxes (mounting)
    "BOX_1G_NM":        (0.18, 0.23, 0.28),
    "BOX_CEIL_NM":      (0.25, 0.32, 0.40),
    "BOX_FAN_NM":       (0.40, 0.50, 0.62),
    "BOX_4SQ_2125":     (0.25, 0.32, 0.40),
    "FLOOR_BOX":        (0.75, 0.95, 1.20),
    # wiring devices (device + plate + makeup)
    "REC_15_TR":        (0.25, 0.32, 0.40),
    "REC_20_TR":        (0.25, 0.32, 0.40),
    "REC_USB":          (0.30, 0.38, 0.47),
    "REC_GFCI_15":      (0.30, 0.38, 0.47),
    "REC_GFCI_20":      (0.30, 0.38, 0.47),
    "REC_GFCI_WR":      (0.35, 0.44, 0.55),
    "REC_DRYER_30":     (0.45, 0.57, 0.70),
    "REC_RANGE_50":     (0.50, 0.63, 0.78),
    "FLOOR_RECEP":      (0.30, 0.38, 0.47),
    "FLOOR_COVER":      (0.10, 0.13, 0.16),
    "COVER_INUSE":      (0.15, 0.19, 0.24),
    "COVER_30_50A":     (0.05, 0.06, 0.08),
    "SW_SP_15":         (0.20, 0.25, 0.31),
    "SW_3W_15":         (0.25, 0.32, 0.40),
    "SW_4W_15":         (0.30, 0.38, 0.47),
    "SW_OCC":           (0.30, 0.38, 0.47),
    "SW_FAN_CTRL":      (0.30, 0.38, 0.47),
    "DIMMER_LED":       (0.30, 0.38, 0.47),
    "PLATE_1G":         (0.00, 0.00, 0.00),   # folded into device unit
    "PLATE_1G_DEC":     (0.00, 0.00, 0.00),
    # cable (per FT; MLU lists per 100 ft — NM 14/2 approx 1.75h/100ft col 1)
    "NM_14_2":          (0.0175, 0.022, 0.028),
    "NM_14_3":          (0.020,  0.025, 0.031),
    "NM_12_2":          (0.020,  0.025, 0.031),
    "NM_12_3":          (0.0225, 0.028, 0.035),
    "NM_6_3":           (0.045,  0.057, 0.070),
    "MC_10_3":          (0.030,  0.038, 0.047),
    "SER_6_3_AL":       (0.040,  0.050, 0.062),
    "TSTAT_18_2":       (0.010,  0.013, 0.016),
    "CAT6":             (0.0125, 0.016, 0.020),
    "RG6":              (0.0125, 0.016, 0.020),
    "BARE_CU_4":        (0.020,  0.025, 0.031),
    "BARE_CU_6":        (0.018,  0.023, 0.028),
    # cable accessories folded into cable units
    "STAPLE":           (0.00, 0.00, 0.00),
    "WIRENUT":          (0.00, 0.00, 0.00),
    "GND_PIGTAIL":      (0.00, 0.00, 0.00),
    "MC_CONN_38":       (0.05, 0.06, 0.08),
    "MC_STRAP":         (0.00, 0.00, 0.00),
    # lighting
    "CAN_HOUSING_6":    (0.30, 0.38, 0.47),
    "CAN_HOUSING_4":    (0.30, 0.38, 0.47),
    "CAN_HOUSING_SLOPE":(0.40, 0.50, 0.62),
    "CAN_TRIM_LED":     (0.15, 0.19, 0.24),
    "CAN_TRIM_4_LED":   (0.15, 0.19, 0.24),
    "WAFER_LED":        (0.35, 0.44, 0.55),
    "KEYLESS":          (0.20, 0.25, 0.31),
    "LAMP_A19":         (0.03, 0.04, 0.05),
    "FIXTURE_ALLOW":    (0.75, 0.95, 1.20),
    "BATH_FAN":         (1.00, 1.25, 1.55),
    "LED_TAPE":         (1.00, 1.25, 1.55),   # per run
    "LED_DRIVER":       (0.75, 0.95, 1.20),
    "TAPE_CONN":        (0.10, 0.13, 0.16),
    # safety / low voltage
    "SMOKE_COMBO":      (0.35, 0.44, 0.55),
    "CHIME_KIT":        (0.75, 0.95, 1.20),
    "CHIME_TFMR":       (0.30, 0.38, 0.47),
    "LV_RING":          (0.10, 0.13, 0.16),
    "CAT6_JACK":        (0.20, 0.25, 0.31),
    "COAX_F_JACK":      (0.15, 0.19, 0.24),
    "PLATE_KEYSTONE":   (0.05, 0.06, 0.08),
    # service & feeders
    "PANEL_200":        (8.00, 10.00, 12.50),
    "PANEL_100":        (6.00, 7.50,  9.40),
    "PANEL_SUB_225":    (5.00, 6.25,  7.80),
    "MTR_MAIN_200":     (4.00, 5.00,  6.25),
    "MTR_MAIN_100":     (3.50, 4.40,  5.50),
    "GND_BAR_KIT":      (0.25, 0.32, 0.40),
    "GND_ROD":          (0.75, 0.95, 1.20),
    "GND_ROD_CLAMP":    (0.20, 0.25, 0.31),
    "BKR_15":           (0.10, 0.13, 0.16),
    "BKR_20":           (0.10, 0.13, 0.16),
    "BKR_15_AFCI":      (0.15, 0.19, 0.24),
    "BKR_20_AFCI":      (0.15, 0.19, 0.24),
    "BKR_15_DF":        (0.15, 0.19, 0.24),
    "BKR_20_DF":        (0.15, 0.19, 0.24),
    "BKR_20_GFCI":      (0.15, 0.19, 0.24),
    "BKR_50_2P_GFCI":   (0.20, 0.25, 0.31),
    "DISC_60_NF":       (0.75, 0.95, 1.20),
    "FLEX_WHIP":        (0.50, 0.63, 0.78),
    "DUCT_SEAL":        (0.10, 0.13, 0.16),
    "EVSE_RECEP":       (1.00, 1.25, 1.55),
    "GEN_INLET_KIT":    (2.50, 3.15, 3.90),
    "SVC_MISC":         (6.00, 7.50, 9.40),
}


def labor_for_bom(bom, column=1):
    """bom: {(item, phase): qty}. Returns (hours_by_phase, unmapped_items).

    Hours accrue to the item's BOM phase, mirroring the MLU practice of
    pricing labor per installed material unit."""
    col = max(1, min(3, int(column))) - 1
    hours, unmapped = {}, set()
    for (item, phase), qty in bom.items():
        u = LABOR_UNITS.get(item)
        if u is None:
            unmapped.add(item)
            continue
        hours[phase] = hours.get(phase, 0.0) + qty * u[col]
    return hours, sorted(unmapped)
