"""Structural engineering deterministic solvers for PLE-VerifyPro.

Covers:
- Simply supported beam bending moment, shear, deflection & L/ratio check
- Euler column critical buckling load & safety factor
- AISC 360 H1-1a / H1-1b axial + biaxial bending interaction check
- ASCE 7 equivalent lateral force seismic base shear
"""

from __future__ import annotations

import math
from typing import Any


def simply_supported_beam(
    span_m: float,
    udl_kn_m: float = 0.0,
    point_load_kn: float = 0.0,
    e_mpa: float = 200_000.0,
    ix_mm4: float = 1.0e8,
    sx_mm3: float | None = None,
    fy_mpa: float | None = None,
    deflection_limit_ratio: float = 360.0,
) -> dict[str, Any]:
    """Compute max shear, moment, midspan deflection (UDL + midspan point load)."""
    if span_m <= 0 or e_mpa <= 0 or ix_mm4 <= 0:
        raise ValueError("span_m, e_mpa, and ix_mm4 must be strictly positive")
    if udl_kn_m < 0 or point_load_kn < 0:
        raise ValueError("Loads must be non-negative")

    l_mm = span_m * 1000.0
    w_n_mm = udl_kn_m  # 1 kN/m == 1 N/mm
    p_n = point_load_kn * 1000.0

    v_max_kn = (udl_kn_m * span_m) / 2.0 + point_load_kn / 2.0
    m_max_kn_m = (udl_kn_m * span_m**2) / 8.0 + (point_load_kn * span_m) / 4.0

    delta_udl_mm = (5.0 * w_n_mm * (l_mm**4)) / (384.0 * e_mpa * ix_mm4)
    delta_pt_mm = (p_n * (l_mm**3)) / (48.0 * e_mpa * ix_mm4)
    delta_total_mm = delta_udl_mm + delta_pt_mm
    delta_allow_mm = l_mm / deflection_limit_ratio

    out: dict[str, Any] = {
        "v_max_kn": round(v_max_kn, 4),
        "m_max_kn_m": round(m_max_kn_m, 4),
        "delta_mm": round(delta_total_mm, 4),
        "delta_allow_mm": round(delta_allow_mm, 4),
        "deflection_ok": delta_total_mm <= delta_allow_mm,
    }
    if sx_mm3 is not None and sx_mm3 > 0:
        sigma_mpa = (m_max_kn_m * 1.0e6) / sx_mm3
        out["bending_stress_mpa"] = round(sigma_mpa, 4)
        if fy_mpa is not None and fy_mpa > 0:
            out["yield_utilization"] = round(sigma_mpa / fy_mpa, 4)
            out["stress_ok"] = sigma_mpa <= fy_mpa
    return out


def euler_buckling(
    e_mpa: float,
    i_min_mm4: float,
    length_m: float,
    k_factor: float = 1.0,
    applied_load_kn: float | None = None,
) -> dict[str, Any]:
    """Euler elastic critical buckling load P_cr = pi^2 * E * I / (K*L)^2."""
    if e_mpa <= 0 or i_min_mm4 <= 0 or length_m <= 0 or k_factor <= 0:
        raise ValueError("All geometric and material parameters must be positive")

    le_mm = k_factor * length_m * 1000.0
    p_cr_n = (math.pi**2 * e_mpa * i_min_mm4) / (le_mm**2)
    p_cr_kn = p_cr_n / 1000.0
    res: dict[str, Any] = {
        "effective_length_mm": round(le_mm, 2),
        "p_cr_kn": round(p_cr_kn, 4),
    }
    if applied_load_kn is not None and applied_load_kn > 0:
        fos = p_cr_kn / applied_load_kn
        res["safety_factor"] = round(fos, 4)
        res["buckling_ok"] = fos >= 1.67
    return res


def aisc_h1_interaction(
    pr: float,
    pc: float,
    mrx: float = 0.0,
    mcx: float = 1.0,
    mry: float = 0.0,
    mcy: float = 1.0,
) -> dict[str, Any]:
    """AISC 360 Eq. H1-1a and H1-1b combined axial + biaxial flexure check."""
    if pc <= 0 or mcx <= 0 or mcy <= 0:
        raise ValueError("Capacities pc, mcx, mcy must be positive")
    if pr < 0 or mrx < 0 or mry < 0:
        raise ValueError("Demands pr, mrx, mry must be non-negative")

    axial_ratio = pr / pc
    if axial_ratio >= 0.2:
        eq = "H1-1a"
        ratio = axial_ratio + (8.0 / 9.0) * (mrx / mcx + mry / mcy)
    else:
        eq = "H1-1b"
        ratio = (axial_ratio / 2.0) + (mrx / mcx + mry / mcy)

    return {
        "equation": eq,
        "axial_ratio": round(axial_ratio, 4),
        "interaction_ratio": round(ratio, 4),
        "ok": ratio <= 1.0,
    }


def asce7_base_shear(
    weight_kn: float,
    sds: float,
    sd1: float,
    r_factor: float,
    ie: float = 1.0,
    period_t_s: float = 0.5,
    tl_s: float = 8.0,
) -> dict[str, Any]:
    """ASCE 7 Equivalent Lateral Force seismic base shear V = Cs * W."""
    if weight_kn <= 0 or r_factor <= 0 or ie <= 0 or period_t_s <= 0 or tl_s <= 0:
        raise ValueError("Weight, R, Ie, T, and TL must be positive")

    cs_raw = sds / (r_factor / ie)
    if period_t_s <= tl_s:
        cs_max = sd1 / (period_t_s * (r_factor / ie))
    else:
        cs_max = (sd1 * tl_s) / ((period_t_s**2) * (r_factor / ie))
    cs_min = max(0.044 * sds * ie, 0.01)

    cs = max(min(cs_raw, cs_max), cs_min)
    v_kn = cs * weight_kn
    return {
        "cs_raw": round(cs_raw, 5),
        "cs_max": round(cs_max, 5),
        "cs_min": round(cs_min, 5),
        "cs_governing": round(cs, 5),
        "base_shear_kn": round(v_kn, 3),
    }
