"""Unit tests for PLE-VerifyPro harness guardrails, ledger, and 4-discipline benchmark."""

from pathlib import Path

import pytest

from benchmark_offline import run_benchmark
from engineering_guard import (
    BudgetScheduler,
    EngineeringFactLedger,
    audit_deliverables,
    check_numeric_agreement,
    compact_messages_with_ledger,
    to_si,
)


def test_unit_conversions_and_agreement():
    val, base = to_si(10.0, "kN")
    assert base == "N"
    assert pytest.approx(val) == 10_000.0

    ok = check_numeric_agreement(150.0, "MPa", 21.75566, "ksi", rel_tol=0.005)
    assert ok["ok"] is True

    mismatch = check_numeric_agreement(10.0, "kN", 10.0, "MPa")
    assert mismatch["ok"] is False
    assert "Dimension mismatch" in mismatch["reason"]


def test_audit_deliverables_catches_corrupt_and_formula_errors(tmp_path: Path):
    good_pdf = tmp_path / "report.pdf"
    good_pdf.write_bytes(b"%PDF-1.7 valid body")
    bad_pdf = tmp_path / "broken.pdf"
    bad_pdf.write_text("not a pdf", encoding="utf-8")
    bad_csv = tmp_path / "calc.csv"
    bad_csv.write_text("a,b\n1,#REF!\n", encoding="utf-8")

    res = audit_deliverables(tmp_path, ["report.pdf", "broken.pdf", "calc.csv", "missing.xlsx"])
    assert res["ok"] is False
    assert len(res["passed"]) == 1
    assert len(res["gaps"]) == 3


def test_compaction_preserves_engineering_ledger():
    ledger = EngineeringFactLedger()
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "Generate report.pdf"},
        {"role": "tool", "content": "Computed V_max = 145.5 kN and sigma_b = 210 MPa " + ("A" * 50_000)},
    ] + [{"role": "assistant", "content": f"step {i}"} for i in range(8)]

    compacted = compact_messages_with_ledger(msgs, ledger, max_total_chars=10_000, keep_recent=8)
    joined = "\n".join(m["content"] for m in compacted)
    assert "V_max = 145.5 kN" in joined
    assert "sigma_b = 210 MPa" in joined
    assert len(joined) < 5_000


def test_budget_scheduler():
    sched = BudgetScheduler(total_budget_sec=3600)
    assert sched.plan_deadline(0.0) == 360.0
    assert sched.work_deadline(0.0) == 2808.0
    assert sched.can_start_fix_round(400.0) is True
    assert sched.can_start_fix_round(100.0) is False


def test_offline_four_discipline_benchmark():
    report = run_benchmark()
    assert report["verifypro_pass_count"] == 4
    assert report["verifypro_pass_count"] > report["baseline_pass_count"]
    assert report["ledger_fact_retention_rate"] == 1.0
    assert report["context_compression_ratio"] > 0.9


def test_compaction_never_orphans_tool_messages():
    ledger = EngineeringFactLedger()
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "task"},
        {"role": "assistant", "content": "x" * 30_000},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "tc1"}]},
        {"role": "tool", "tool_call_id": "tc1", "content": "E_steel = 2.0e5 MPa"},
        {"role": "assistant", "content": "done"},
    ]
    compacted = compact_messages_with_ledger(msgs, ledger, max_total_chars=5_000, keep_recent=2)
    # Tail must start at assistant(tool_calls), NOT orphan the tool message
    tool_idx = next(i for i, m in enumerate(compacted) if m.get("role") == "tool")
    assert compacted[tool_idx - 1].get("tool_calls") is not None


def test_xlsx_formula_error_audit(tmp_path: Path):
    import zipfile

    bad_xlsx = tmp_path / "calc.xlsx"
    with zipfile.ZipFile(bad_xlsx, "w") as zf:
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/worksheets/sheet1.xml", "<worksheet><c><v>#DIV/0!</v></c></worksheet>")

    res = audit_deliverables(tmp_path, ["calc.xlsx"])
    assert res["ok"] is False
    assert any("#DIV/0!" in g for g in res["gaps"])
