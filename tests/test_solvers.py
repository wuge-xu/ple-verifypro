"""Comprehensive unit tests (>=20 cases) for the 4-discipline ple_solvers library."""

import math
import pytest

from ple_solvers import (
    aisc_h1_interaction,
    asce7_base_shear,
    consolidation_settlement,
    darcy_weisbach_pump,
    earthwork_balance,
    euler_buckling,
    heat_exchanger_lmtd,
    hydronic_thermal_load,
    manning_open_channel,
    simply_supported_beam,
    terzaghi_bearing_capacity,
    three_phase_load,
    transformer_short_circuit,
    voltage_drop_check,
)


# --- Structural ---
def test_beam_udl_and_point_load():
    r = simply_supported_beam(span_m=6.0, udl_kn_m=10.0, point_load_kn=20.0, sx_mm3=5.0e5, fy_mpa=345.0)
    assert pytest.approx(r["v_max_kn"]) == 40.0
    assert pytest.approx(r["m_max_kn_m"]) == 75.0
    assert pytest.approx(r["bending_stress_mpa"]) == 150.0
    assert r["stress_ok"] is True


def test_beam_deflection_failure():
    r = simply_supported_beam(span_m=10.0, udl_kn_m=50.0, ix_mm4=2.0e7, deflection_limit_ratio=360.0)
    assert r["deflection_ok"] is False
    assert r["delta_mm"] > r["delta_allow_mm"]


def test_beam_invalid_inputs():
    with pytest.raises(ValueError):
        simply_supported_beam(span_m=0.0, udl_kn_m=10.0)


def test_euler_buckling_ok_and_fail():
    r = euler_buckling(e_mpa=200_000.0, i_min_mm4=5.0e7, length_m=4.0, k_factor=1.0, applied_load_kn=1000.0)
    assert r["p_cr_kn"] > 6000.0
    assert r["buckling_ok"] is True

    r2 = euler_buckling(e_mpa=200_000.0, i_min_mm4=1.0e6, length_m=5.0, k_factor=2.0, applied_load_kn=50.0)
    assert r2["buckling_ok"] is False


def test_aisc_h1_both_branches():
    r_a = aisc_h1_interaction(pr=300, pc=1000, mrx=100, mcx=400, mry=50, mcy=400)
    assert r_a["equation"] == "H1-1a"
    assert r_a["ok"] is True

    r_b = aisc_h1_interaction(pr=100, pc=1000, mrx=350, mcx=400, mry=100, mcy=400)
    assert r_b["equation"] == "H1-1b"
    assert r_b["ok"] is False


def test_asce7_base_shear_bounds():
    r = asce7_base_shear(weight_kn=10_000.0, sds=1.0, sd1=0.6, r_factor=6.0, ie=1.0, period_t_s=0.8)
    assert r["cs_governing"] == pytest.approx(0.125, rel=1e-3)
    assert r["base_shear_kn"] == pytest.approx(1250.0, rel=1e-2)

    r_min = asce7_base_shear(weight_kn=5000.0, sds=0.1, sd1=0.02, r_factor=8.0, period_t_s=2.0)
    assert r_min["cs_governing"] == pytest.approx(0.01)


# --- Civil ---
def test_terzaghi_phi_zero_and_granular():
    clay = terzaghi_bearing_capacity(cohesion_kpa=50.0, gamma_kn_m3=18.0, depth_m=1.5, width_m=2.0, phi_deg=0.0, shape="strip", fos=3.0)
    assert clay["nc"] == 5.7
    assert clay["q_ult_kpa"] == pytest.approx(50 * 5.7 + 18 * 1.5, rel=1e-3)

    sand = terzaghi_bearing_capacity(cohesion_kpa=0.0, gamma_kn_m3=19.0, depth_m=1.2, width_m=2.5, phi_deg=30.0, shape="square", fos=3.0)
    assert sand["q_allow_kpa"] > 200.0


def test_terzaghi_invalid_shape():
    with pytest.raises(ValueError):
        terzaghi_bearing_capacity(10, 18, 1, 2, 20, shape="hexagonal")


def test_consolidation_settlement():
    r = consolidation_settlement(layer_thickness_m=4.0, cc=0.30, e0=0.80, sigma0_kpa=100.0, delta_sigma_kpa=100.0)
    expected_m = (0.30 * 4.0 / 1.80) * math.log10(2.0)
    assert r["settlement_m"] == pytest.approx(expected_m, rel=1e-3)


def test_manning_open_channel_subcritical():
    r = manning_open_channel(bottom_width_m=3.0, depth_m=1.2, slope=0.001, manning_n=0.015, side_slope_z=1.5)
    assert r["discharge_m3_s"] > 5.0
    assert r["regime"] == "subcritical"


def test_earthwork_balance_export_and_borrow():
    r1 = earthwork_balance(bank_cut_m3=1000.0, compacted_fill_required_m3=700.0, shrinkage_factor=0.85)
    assert r1["action"] == "export_excess"
    assert r1["net_compacted_m3"] == 150.0

    r2 = earthwork_balance(bank_cut_m3=500.0, compacted_fill_required_m3=600.0, shrinkage_factor=0.85)
    assert r2["action"] == "import_borrow"


# --- Electrical ---
def test_three_phase_load_and_pf_correction():
    r = three_phase_load(power_kw=100.0, voltage_ll_v=480.0, power_factor=0.80, efficiency=0.95, target_pf=0.95)
    assert r["line_current_a"] > 150.0
    assert r["capacitor_kvar_needed"] > 40.0


def test_voltage_drop_copper_and_aluminum():
    r_ok = voltage_drop_check(current_a=80.0, one_way_length_m=60.0, area_mm2=25.0, voltage_v=480.0, phases=3, material="copper")
    assert r_ok["compliant"] is True

    r_fail = voltage_drop_check(current_a=120.0, one_way_length_m=200.0, area_mm2=10.0, voltage_v=208.0, phases=3, material="aluminum")
    assert r_fail["compliant"] is False
    assert r_fail["min_area_mm2_for_limit"] > 10.0


def test_transformer_short_circuit_and_aic():
    r = transformer_short_circuit(kva=1000.0, secondary_voltage_ll_v=480.0, impedance_pct=5.75, breaker_aic_ka=25.0)
    assert r["short_circuit_current_ka"] == pytest.approx(20.918, rel=1e-2)
    assert r["aic_ok"] is True


# --- Mechanical ---
def test_hydronic_thermal_load():
    r = hydronic_thermal_load(flow_rate_l_s=12.0, delta_t_c=6.0)
    assert r["thermal_load_kw"] == pytest.approx(300.64, rel=1e-2)
    assert r["cooling_tons"] > 80.0


def test_darcy_weisbach_laminar_and_turbulent():
    turb = darcy_weisbach_pump(flow_rate_m3_s=0.05, diameter_m=0.15, length_m=200.0, minor_k_sum=4.0)
    assert turb["regime"] == "turbulent"
    assert turb["pump_shaft_kw"] > 2.0

    lam = darcy_weisbach_pump(flow_rate_m3_s=1e-5, diameter_m=0.05, length_m=10.0)
    assert lam["regime"] == "laminar"


def test_heat_exchanger_lmtd_counterflow_and_equal_dt():
    r = heat_exchanger_lmtd(t_hot_in_c=90.0, t_hot_out_c=50.0, t_cold_in_c=20.0, t_cold_out_c=60.0, duty_kw=200.0, u_w_m2k=1000.0)
    assert r["lmtd_c"] == pytest.approx(30.0)
    assert r["required_area_m2"] == pytest.approx(200.0 / 30.0, rel=1e-3)


def test_heat_exchanger_temp_cross_raises():
    with pytest.raises(ValueError):
        heat_exchanger_lmtd(t_hot_in_c=60.0, t_hot_out_c=40.0, t_cold_in_c=45.0, t_cold_out_c=55.0)


def test_ple_solvers_cli_dispatch(capsys):
    import json
    from ple_solvers.__main__ import main

    rc = main(["simply_supported_beam", '{"span_m": 6.0, "udl_kn_m": 10.0}'])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["m_max_kn_m"] == pytest.approx(45.0)

    rc_bad = main(["nonexistent_solver", "{}"])
    assert rc_bad == 2
