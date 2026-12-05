"""Deterministic engineering guardrails, structured fact ledger, and Pareto budget
scheduler for Physical-Engineering's Last Exam (PLE) Agent Harness.

All logic is pure-Python, zero external API cost, and unit-tested offline.
"""

from __future__ import annotations

import json
import math
import os
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# Common SI / Imperial physical unit conversion factors to canonical SI bases
UNIT_TO_SI: dict[str, tuple[str, float]] = {
    # Length -> m
    "mm": ("m", 1e-3),
    "cm": ("m", 1e-2),
    "m": ("m", 1.0),
    "km": ("m", 1e3),
    "in": ("m", 0.0254),
    "ft": ("m", 0.3048),
    # Force -> N
    "n": ("N", 1.0),
    "kn": ("N", 1e3),
    "mn": ("N", 1e6),
    "lbf": ("N", 4.4482216153),
    "kip": ("N", 4448.2216153),
    # Stress / Pressure -> Pa
    "pa": ("Pa", 1.0),
    "kpa": ("Pa", 1e3),
    "mpa": ("Pa", 1e6),
    "gpa": ("Pa", 1e9),
    "psi": ("Pa", 6894.7572932),
    "ksi": ("Pa", 6894757.2932),
    # Power -> W
    "w": ("W", 1.0),
    "kw": ("W", 1e3),
    "mw": ("W", 1e6),
    "hp": ("W", 745.699872),
    # Current -> A
    "ma": ("A", 1e-3),
    "a": ("A", 1.0),
    "ka": ("A", 1e3),
}

# Magic headers for binary deliverables commonly graded in PLE
BINARY_MAGIC: dict[str, bytes] = {
    ".pdf": b"%PDF",
    ".xlsx": b"PK\x03\x04",
    ".docx": b"PK\x03\x04",
    ".pptx": b"PK\x03\x04",
    ".zip": b"PK\x03\x04",
    ".png": b"\x89PNG\r\n\x1a\n",
}

SUSPICIOUS_FORMULA_ERRORS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "NaN", "inf")


def to_si(value: float, unit: str) -> tuple[float, str]:
    """Convert a scalar engineering value into canonical SI units."""
    key = unit.strip().lower()
    if key not in UNIT_TO_SI:
        raise ValueError(f"Unsupported engineering unit: {unit!r}")
    base_unit, factor = UNIT_TO_SI[key]
    return value * factor, base_unit


def check_numeric_agreement(
    primary_val: float,
    primary_unit: str,
    independent_val: float,
    independent_unit: str,
    rel_tol: float = 0.005,
    abs_tol: float = 1e-6,
) -> dict[str, Any]:
    """Cross-verify two independently computed engineering quantities across units."""
    si_a, base_a = to_si(primary_val, primary_unit)
    si_b, base_b = to_si(independent_val, independent_unit)
    if base_a != base_b:
        return {
            "ok": False,
            "reason": f"Dimension mismatch: {primary_unit} ({base_a}) vs {independent_unit} ({base_b})",
            "si_primary": si_a,
            "si_independent": si_b,
        }
    if not (math.isfinite(si_a) and math.isfinite(si_b)):
        return {
            "ok": False,
            "reason": "Non-finite value detected (NaN/Inf)",
            "si_primary": si_a,
            "si_independent": si_b,
        }
    denom = max(abs(si_a), abs(si_b), 1e-12)
    rel_err = abs(si_a - si_b) / denom
    ok = math.isclose(si_a, si_b, rel_tol=rel_tol, abs_tol=abs_tol)
    return {
        "ok": ok,
        "base_unit": base_a,
        "si_primary": si_a,
        "si_independent": si_b,
        "rel_error": rel_err,
        "reason": "PASS" if ok else f"Relative error {rel_err:.4%} exceeds tolerance {rel_tol:.2%}",
    }


@dataclass
class EngineeringFactLedger:
    """Compact structured memory surviving context-window truncation."""

    deliverables: dict[str, str] = field(default_factory=dict)  # path -> expected format
    parameters: dict[str, str] = field(default_factory=dict)  # key -> value + unit
    verified_checks: list[str] = field(default_factory=list)
    open_gaps: list[str] = field(default_factory=list)

    def ingest_text(self, text: str) -> None:
        """Extract file paths and key engineering numeric facts from tool/plan text."""
        for m in re.finditer(
            r"(?:^|[\s`'\"(])([./a-zA-Z0-9_\-/]+\.(?:pdf|xlsx|docx|csv|json|md|txt|dxf|py))(?:[\s`'\",;)]|$)",
            text,
        ):
            p = m.group(1).strip()
            ext = Path(p).suffix.lower()
            if p not in self.deliverables and len(self.deliverables) < 40:
                self.deliverables[p] = ext

        for m in re.finditer(
            r"\b([A-Za-z][A-Za-z0-9_]{1,24})\s*=\s*(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*"
            r"(kN\*m|kN/m|m\^[234]|W/mK|degC|kN|MN|N|MPa|kPa|GPa|Pa|psi|ksi|mm|cm|m|ft|in|kW|MW|W|A|kA|mA|K|%)\b",
            text,
        ):
            key, val, unit = m.group(1), m.group(2), m.group(3)
            if len(self.parameters) < 60 or key in self.parameters:
                self.parameters[key] = f"{val} {unit}"

    def render_summary(self) -> str:
        """Render a compact, token-efficient engineering state block."""
        lines = ["[ENGINEERING FACT LEDGER]"]
        if self.deliverables:
            lines.append("Deliverables tracked:")
            for p, ext in list(self.deliverables.items())[:20]:
                lines.append(f"  - {p} ({ext})")
        if self.parameters:
            lines.append("Key parameters:")
            for k, v in list(self.parameters.items())[:30]:
                lines.append(f"  - {k} = {v}")
        if self.verified_checks:
            lines.append("Verified checks: " + "; ".join(self.verified_checks[-10:]))
        if self.open_gaps:
            lines.append("Open gaps: " + "; ".join(self.open_gaps[-10:]))
        return "\n".join(lines)


def audit_deliverables(workdir: str | Path, expected_paths: list[str]) -> dict[str, Any]:
    """Deterministic pre-verification file existence, magic-header, and error-token check."""
    root = Path(workdir)
    gaps: list[str] = []
    passed: list[str] = []

    for rel in expected_paths:
        target = Path(rel) if os.path.isabs(rel) else root / rel
        if not target.exists():
            gaps.append(f"Missing required deliverable: {rel}")
            continue
        size = target.stat().st_size
        if size == 0:
            gaps.append(f"Empty deliverable (0 bytes): {rel}")
            continue

        ext = target.suffix.lower()
        raw = target.read_bytes()
        expected_magic = BINARY_MAGIC.get(ext)
        if expected_magic and not raw.startswith(expected_magic):
            gaps.append(f"Corrupt or wrong format header for {rel} (expected {ext} signature)")
            continue

        if ext == ".xlsx":
            try:
                with zipfile.ZipFile(target, "r") as zf:
                    names = zf.namelist()
                    if "xl/workbook.xml" not in names:
                        gaps.append(f"Corrupt XLSX missing xl/workbook.xml: {rel}")
                        continue
                    xlsx_bad: list[str] = []
                    for nm in names:
                        if nm.startswith("xl/worksheets/") and nm.endswith(".xml"):
                            xml_txt = zf.read(nm).decode("utf-8", errors="replace")
                            for tok in ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A"):
                                if tok in xml_txt and tok not in xlsx_bad:
                                    xlsx_bad.append(tok)
                    if xlsx_bad:
                        gaps.append(f"Spreadsheet formula errors {xlsx_bad} in {rel}")
                        continue
            except zipfile.BadZipFile:
                gaps.append(f"Corrupt ZIP structure in XLSX: {rel}")
                continue

        if ext in {".md", ".txt", ".csv", ".json", ".py", ".dxf"}:
            text = raw.decode("utf-8", errors="replace")
            if ext == ".json":
                try:
                    json.loads(text)
                except json.JSONDecodeError as exc:
                    gaps.append(f"Invalid JSON in {rel}: {exc}")
                    continue
            found_bad = [tok for tok in SUSPICIOUS_FORMULA_ERRORS if tok in text]
            if found_bad:
                gaps.append(f"Suspicious error tokens {found_bad} found in {rel}")
                continue

        passed.append(f"{rel} ({size} bytes)")

    return {
        "ok": len(gaps) == 0,
        "passed": passed,
        "gaps": gaps,
    }


def compact_messages_with_ledger(
    messages: list[dict[str, Any]],
    ledger: EngineeringFactLedger,
    max_total_chars: int = 80_000,
    keep_recent: int = 8,
) -> list[dict[str, Any]]:
    """Compress older tool outputs while injecting the EngineeringFactLedger so
    critical numerical parameters and paths are never lost under context pressure.
    """
    total_chars = sum(len(str(m.get("content", ""))) for m in messages)
    if total_chars <= max_total_chars or len(messages) <= keep_recent + 2:
        return messages

    head = messages[:2]  # system prompt + task prompt
    split_idx = max(2, len(messages) - keep_recent)
    # Never orphan a `tool` response from its preceding `assistant` tool_calls message
    while split_idx > 2 and messages[split_idx].get("role") == "tool":
        split_idx -= 1
    middle = messages[2:split_idx]
    tail = messages[split_idx:]
    if not middle:
        return messages

    for msg in middle:
        content = msg.get("content")
        if isinstance(content, str):
            ledger.ingest_text(content)

    compacted_middle: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": (
                "Earlier tool outputs were compacted to preserve context budget. "
                "Verified facts retained:\n" + ledger.render_summary()
            ),
        }
    ]
    return head + compacted_middle + tail


@dataclass
class BudgetScheduler:
    """Pareto-aware phase time allocator for Plan -> Work -> Verify -> Fix."""

    total_budget_sec: float
    plan_share: float = 0.10
    verify_reserve_share: float = 0.22
    min_phase_sec: float = 90.0

    def plan_deadline(self, start_time: float) -> float:
        return start_time + max(self.min_phase_sec, self.total_budget_sec * self.plan_share)

    def work_deadline(self, start_time: float) -> float:
        return start_time + self.total_budget_sec * (1.0 - self.verify_reserve_share)

    def can_start_fix_round(self, remaining_sec: float, wrap_up_sec: float = 180.0) -> bool:
        return remaining_sec > (self.min_phase_sec + wrap_up_sec)
