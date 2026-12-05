"""Electrical engineering deterministic solvers for PLE-VerifyPro.

Covers:
- 3-phase balanced load current, apparent/reactive power & PF correction kVAR
- NEC voltage drop check & minimum conductor cross-section sizing (copper/aluminum)
- Transformer secondary bolted 3-phase short-circuit current & breaker AIC check
"""

from __future__ import annotations

import math
from typing import Any


# Resistivity at 75 degC in ohm*mm^2/m (NEC Chapter 9 Table 8 aligned)
RESISTIVITY_OHM_MM2_M = {
    "copper": 0.0214,
    "aluminum": 0.0352,
}


def three_phase_load(
    power_kw: float,
    voltage_ll_v: float,
    power_factor: float = 0.85,
    efficiency: float = 1.0,
    target_pf: float | None = None,
) -> dict[str, Any]:
    """3-phase line current, kVA, kVAR, and optional capacitor bank sizing."""
    if power_kw <= 0 or voltage_ll_v <= 0 or not (0.1 <= power_factor <= 1.0) or not (0.1 <= efficiency <= 1.0):
        raise ValueError("Invalid 3-phase load parameters")

    p_in_kw = power_kw / efficiency
    kva = p_in_kw / power_factor
    theta1 = math.acos(power_factor)
    kvar = p_in_kw * math.tan(theta1)
    i_line_a = (p_in_kw * 1000.0) / (math.sqrt(3.0) * voltage_ll_v * power_factor)

    out: dict[str, Any] = {
        "input_kw": round(p_in_kw, 4),
        "apparent_kva": round(kva, 4),
        "reactive_kvar": round(kvar, 4),
        "line_current_a": round(i_line_a, 4),
    }
    if target_pf is not None:
        if not (power_factor <= target_pf <= 1.0):
            raise ValueError("target_pf must be between current power_factor and 1.0")
        theta2 = math.acos(target_pf)
        q_cap = p_in_kw * (math.tan(theta1) - math.tan(theta2))
        out["capacitor_kvar_needed"] = round(q_cap, 4)
    return out


def voltage_drop_check(
    current_a: float,
    one_way_length_m: float,
    area_mm2: float,
    voltage_v: float,
    phases: int = 3,
    material: str = "copper",
    limit_pct: float = 3.0,
) -> dict[str, Any]:
    """Resistive voltage drop calculation & NEC 3%/5% compliance check."""
    mat = material.lower()
    if mat not in RESISTIVITY_OHM_MM2_M:
        raise ValueError(f"Unsupported conductor material: {material}")
    if current_a < 0 or one_way_length_m <= 0 or area_mm2 <= 0 or voltage_v <= 0:
        raise ValueError("Invalid conductor/circuit parameters")
    if phases not in (1, 3):
        raise ValueError("phases must be 1 or 3")

    rho = RESISTIVITY_OHM_MM2_M[mat]
    mult = math.sqrt(3.0) if phases == 3 else 2.0
    v_drop = mult * current_a * (rho * one_way_length_m / area_mm2)
    pct = (v_drop / voltage_v) * 100.0
    min_area_mm2 = (mult * current_a * rho * one_way_length_m) / (voltage_v * (limit_pct / 100.0))

    return {
        "voltage_drop_v": round(v_drop, 4),
        "voltage_drop_pct": round(pct, 4),
        "limit_pct": limit_pct,
        "compliant": pct <= limit_pct,
        "min_area_mm2_for_limit": round(min_area_mm2, 3),
    }


def transformer_short_circuit(
    kva: float,
    secondary_voltage_ll_v: float,
    impedance_pct: float,
    breaker_aic_ka: float | None = None,
) -> dict[str, Any]:
    """Infinite-bus 3-phase bolted secondary short-circuit current."""
    if kva <= 0 or secondary_voltage_ll_v <= 0 or impedance_pct <= 0:
        raise ValueError("Transformer kVA, voltage, and %Z must be positive")

    i_fl_a = (kva * 1000.0) / (math.sqrt(3.0) * secondary_voltage_ll_v)
    i_sc_a = i_fl_a / (impedance_pct / 100.0)
    i_sc_ka = i_sc_a / 1000.0
    res: dict[str, Any] = {
        "full_load_current_a": round(i_fl_a, 3),
        "short_circuit_current_ka": round(i_sc_ka, 3),
    }
    if breaker_aic_ka is not None:
        res["breaker_aic_ka"] = breaker_aic_ka
        res["aic_ok"] = breaker_aic_ka >= i_sc_ka
    return res
