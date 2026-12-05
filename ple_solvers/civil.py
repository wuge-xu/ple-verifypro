"""Civil & geotechnical engineering deterministic solvers for PLE-VerifyPro.

Covers:
- Terzaghi bearing capacity (strip, square, circular footings)
- 1D primary consolidation settlement (normally consolidated clay)
- Manning open-channel flow (trapezoidal/rectangular) & Froude regime
- Cut-fill earthwork balance with compaction shrinkage factor
"""

from __future__ import annotations

import math
from typing import Any


def terzaghi_bearing_capacity(
    cohesion_kpa: float,
    gamma_kn_m3: float,
    depth_m: float,
    width_m: float,
    phi_deg: float,
    shape: str = "square",
    fos: float = 3.0,
) -> dict[str, Any]:
    """Terzaghi ultimate & allowable bearing capacity for shallow foundations."""
    if width_m <= 0 or gamma_kn_m3 <= 0 or fos <= 0 or not (0.0 <= phi_deg < 50.0):
        raise ValueError("Invalid geotechnical inputs")

    phi = math.radians(phi_deg)
    if phi_deg == 0.0:
        nq = 1.0
        nc = 5.7
        ngamma = 0.0
    else:
        a_theta = math.exp((0.75 * math.pi - phi / 2.0) * math.tan(phi))
        nq = (a_theta**2) / (2.0 * (math.cos(math.radians(45.0 + phi_deg / 2.0)) ** 2))
        nc = (nq - 1.0) / math.tan(phi)
        # Standard Kumbhojkar / Vesic-aligned Terzaghi N_gamma approximation
        ngamma = 2.0 * (nq + 1.0) * math.tan(phi)

    q_overburden = gamma_kn_m3 * depth_m
    sh = shape.lower()
    if sh == "strip":
        sc, sg = 1.0, 0.5
    elif sh == "square":
        sc, sg = 1.3, 0.4
    elif sh == "circular":
        sc, sg = 1.3, 0.3
    else:
        raise ValueError(f"Unsupported footing shape: {shape}")

    q_ult = sc * cohesion_kpa * nc + q_overburden * nq + sg * gamma_kn_m3 * width_m * ngamma
    q_allow = q_ult / fos
    return {
        "shape": sh,
        "nc": round(nc, 3),
        "nq": round(nq, 3),
        "ngamma": round(ngamma, 3),
        "q_ult_kpa": round(q_ult, 3),
        "q_allow_kpa": round(q_allow, 3),
    }


def consolidation_settlement(
    layer_thickness_m: float,
    cc: float,
    e0: float,
    sigma0_kpa: float,
    delta_sigma_kpa: float,
) -> dict[str, Any]:
    """1D primary consolidation settlement for normally consolidated clay."""
    if layer_thickness_m <= 0 or cc < 0 or e0 <= 0 or sigma0_kpa <= 0 or delta_sigma_kpa < 0:
        raise ValueError("Invalid consolidation parameters")
    sc_m = (cc * layer_thickness_m / (1.0 + e0)) * math.log10((sigma0_kpa + delta_sigma_kpa) / sigma0_kpa)
    return {
        "settlement_m": round(sc_m, 5),
        "settlement_mm": round(sc_m * 1000.0, 3),
    }


def manning_open_channel(
    bottom_width_m: float,
    depth_m: float,
    slope: float,
    manning_n: float,
    side_slope_z: float = 0.0,
) -> dict[str, Any]:
    """Manning uniform open-channel discharge, velocity, and Froude number."""
    if bottom_width_m < 0 or depth_m <= 0 or slope <= 0 or manning_n <= 0 or side_slope_z < 0:
        raise ValueError("Invalid channel geometry or slope")

    area = (bottom_width_m + side_slope_z * depth_m) * depth_m
    wetted_p = bottom_width_m + 2.0 * depth_m * math.sqrt(1.0 + side_slope_z**2)
    top_width = bottom_width_m + 2.0 * side_slope_z * depth_m
    rh = area / wetted_p
    velocity = (1.0 / manning_n) * (rh ** (2.0 / 3.0)) * math.sqrt(slope)
    discharge = velocity * area
    hydraulic_depth = area / top_width
    froude = velocity / math.sqrt(9.80665 * hydraulic_depth)
    regime = "subcritical" if froude < 1.0 else ("critical" if math.isclose(froude, 1.0, abs_tol=1e-2) else "supercritical")

    return {
        "area_m2": round(area, 4),
        "hydraulic_radius_m": round(rh, 4),
        "velocity_m_s": round(velocity, 4),
        "discharge_m3_s": round(discharge, 4),
        "froude": round(froude, 4),
        "regime": regime,
    }


def earthwork_balance(
    bank_cut_m3: float,
    compacted_fill_required_m3: float,
    shrinkage_factor: float = 0.85,
) -> dict[str, Any]:
    """Earthwork cut/fill balance accounting for bank-to-compacted shrinkage."""
    if bank_cut_m3 < 0 or compacted_fill_required_m3 < 0 or not (0.5 <= shrinkage_factor <= 1.3):
        raise ValueError("Invalid earthwork volumes or shrinkage factor")

    available_compacted_m3 = bank_cut_m3 * shrinkage_factor
    net_compacted_m3 = available_compacted_m3 - compacted_fill_required_m3
    return {
        "available_compacted_m3": round(available_compacted_m3, 2),
        "net_compacted_m3": round(net_compacted_m3, 2),
        "action": "export_excess" if net_compacted_m3 > 0 else ("balanced" if net_compacted_m3 == 0 else "import_borrow"),
        "borrow_or_export_bank_m3": round(abs(net_compacted_m3) / shrinkage_factor, 2),
    }
