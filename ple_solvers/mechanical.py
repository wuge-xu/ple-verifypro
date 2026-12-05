"""Mechanical & HVAC engineering deterministic solvers for PLE-VerifyPro.

Covers:
- Hydronic cooling/heating load (Q = m_dot * cp * dT)
- Pipe flow Reynolds number, Haaland friction factor, Darcy-Weisbach head loss & pump power
- Counterflow / parallel-flow heat exchanger LMTD & required transfer area
"""

from __future__ import annotations

import math
from typing import Any


def hydronic_thermal_load(
    flow_rate_l_s: float,
    delta_t_c: float,
    density_kg_m3: float = 998.0,
    cp_kj_kg_k: float = 4.184,
) -> dict[str, Any]:
    """Thermal load for a hydronic chilled/hot water loop."""
    if flow_rate_l_s < 0 or density_kg_m3 <= 0 or cp_kj_kg_k <= 0:
        raise ValueError("Invalid hydronic parameters")
    m_dot_kg_s = (flow_rate_l_s / 1000.0) * density_kg_m3
    q_kw = m_dot_kg_s * cp_kj_kg_k * delta_t_c
    return {
        "mass_flow_kg_s": round(m_dot_kg_s, 4),
        "thermal_load_kw": round(q_kw, 4),
        "cooling_tons": round(q_kw / 3.51685, 4),
    }


def darcy_weisbach_pump(
    flow_rate_m3_s: float,
    diameter_m: float,
    length_m: float,
    roughness_m: float = 4.5e-5,
    density_kg_m3: float = 998.0,
    viscosity_pa_s: float = 1.002e-3,
    minor_k_sum: float = 0.0,
    pump_efficiency: float = 0.75,
) -> dict[str, Any]:
    """Pipe velocity, Reynolds number, Haaland friction factor, head loss, and pump shaft power."""
    if flow_rate_m3_s <= 0 or diameter_m <= 0 or length_m <= 0 or not (0.1 <= pump_efficiency <= 1.0):
        raise ValueError("Invalid pipe/pump parameters")

    area = math.pi * (diameter_m**2) / 4.0
    vel = flow_rate_m3_s / area
    re = (density_kg_m3 * vel * diameter_m) / viscosity_pa_s

    if re < 2300.0:
        f = 64.0 / re
        regime = "laminar"
    else:
        # Haaland explicit approximation to Colebrook-White
        inv_sqrt_f = -1.8 * math.log10(((roughness_m / diameter_m) / 3.7) ** 1.11 + (6.9 / re))
        f = 1.0 / (inv_sqrt_f**2)
        regime = "turbulent"

    g = 9.80665
    head_major_m = f * (length_m / diameter_m) * (vel**2 / (2.0 * g))
    head_minor_m = minor_k_sum * (vel**2 / (2.0 * g))
    total_head_m = head_major_m + head_minor_m
    dp_kpa = (density_kg_m3 * g * total_head_m) / 1000.0
    hydraulic_kw = (density_kg_m3 * g * flow_rate_m3_s * total_head_m) / 1000.0
    shaft_kw = hydraulic_kw / pump_efficiency

    return {
        "velocity_m_s": round(vel, 4),
        "reynolds": round(re, 1),
        "regime": regime,
        "friction_factor": round(f, 5),
        "total_head_m": round(total_head_m, 4),
        "pressure_drop_kpa": round(dp_kpa, 4),
        "pump_shaft_kw": round(shaft_kw, 4),
    }


def heat_exchanger_lmtd(
    t_hot_in_c: float,
    t_hot_out_c: float,
    t_cold_in_c: float,
    t_cold_out_c: float,
    arrangement: str = "counterflow",
    duty_kw: float | None = None,
    u_w_m2k: float | None = None,
) -> dict[str, Any]:
    """LMTD and optional required heat transfer area A = Q / (U * LMTD)."""
    arr = arrangement.lower()
    if arr == "counterflow":
        dt1 = t_hot_in_c - t_cold_out_c
        dt2 = t_hot_out_c - t_cold_in_c
    elif arr == "parallel":
        dt1 = t_hot_in_c - t_cold_in_c
        dt2 = t_hot_out_c - t_cold_out_c
    else:
        raise ValueError(f"Unsupported arrangement: {arrangement}")

    if dt1 <= 0 or dt2 <= 0:
        raise ValueError("Temperature cross detected (dt1 and dt2 must be > 0)")

    if math.isclose(dt1, dt2, rel_tol=1e-6):
        lmtd = dt1
    else:
        lmtd = (dt1 - dt2) / math.log(dt1 / dt2)

    out: dict[str, Any] = {
        "arrangement": arr,
        "dt1_c": round(dt1, 3),
        "dt2_c": round(dt2, 3),
        "lmtd_c": round(lmtd, 4),
    }
    if duty_kw is not None and u_w_m2k is not None and u_w_m2k > 0:
        area_m2 = (duty_kw * 1000.0) / (u_w_m2k * lmtd)
        out["required_area_m2"] = round(area_m2, 4)
    return out
