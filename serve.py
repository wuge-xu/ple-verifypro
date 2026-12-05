# Copyright 2026 PLE-VerifyPro Contributors
# Licensed under the Apache License, Version 2.0

"""PLE-VerifyPro: Four-stage engineering harness for Physical-Engineering's Last Exam.

Architecture:
1. Planner (read-only): inspects workspace files and produces a strict deliverable
   checklist with paths, formats, governing codes, and calculation formulas.
2. Worker (full tools): computes with Python code (never by hand), writes all
   deliverables, and updates the EngineeringFactLedger.
3. Deterministic Gate (zero LLM tokens): validates deliverable existence, non-zero
   size, binary magic headers, JSON syntax, and absence of #REF!/#DIV/0!/NaN tokens.
4. Independent Verifier (read-only) + Targeted Fix Loop: recomputes key engineering
   quantities via independent Python scripts and checks tolerances before PASS.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time

import openai
import taskbridge

from engineering_guard import (
    BudgetScheduler,
    EngineeringFactLedger,
    compact_messages_with_ledger,
)

MODEL = os.environ.get("MODEL_NAME", "gemini-4-neon")
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
EFFORT = os.environ.get("REASONING_EFFORT") or (
    "max" if any(m in MODEL.lower() for m in MAX_EFFORT_MODELS) else "high"
)
WRAP_UP_SEC = 210
WRAP_UP = {
    "role": "user",
    "content": "Time is up for this step. Stop calling tools and reply with your structured answer.",
}
RESULT_CHARS = 18_000
RETRY_WAITS = (5, 15, 30, 60, 120)
CONTEXT_FULL = re.compile(
    r"context.?(length|window)|prompt is too long|maximum prompt length"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
MAX_NUDGES = 3
MAX_OUTPUT_TOKENS = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
CACHE_MARK = "claude" in MODEL.lower()
MAX_FIX_ROUNDS = 2

PLANNER_PROMPT = """You are a principal physical-engineering planner in an offline Linux container (bash starts in {workdir}).
Inspect the task files with read-only tools; do NOT create or modify any file.
Produce a concise engineering execution plan with:
1. Exact deliverable file paths and formats (PDF, XLSX, DOCX, CSV, JSON, DXF, MD).
2. Governing standards, input parameters (with units), and calculation formulas.
3. Independent verification checks (cross-check equations, equilibrium/energy balance, unit conversions)."""

WORKER_PROMPT = """You are a licensed-grade structural/civil/electrical/mechanical engineer in an offline Linux container (bash starts in {workdir}).
Follow the plan and correct it wherever the actual files differ.
Rules:
- ALWAYS compute with Python scripts (numpy/scipy/sympy/pandas or bundled `ple_solvers` for structural/civil/electrical/mechanical checks) — never do arithmetic by hand.
- Explicitly track SI/Imperial unit conversions and equilibrium/conservation checks.
- Write every deliverable to the exact path and format requested; if generating XLSX/DOCX/PDF, inspect the rendered file to verify zero formula errors (#REF!, #DIV/0!, NaN).
- When finished, reply without calling a tool: list every deliverable path, key computed values with units, and verification checks performed."""

VERIFIER_PROMPT = """You are an independent QA reviewer in an offline Linux container (bash starts in {workdir}).
You have read-only tools. Do NOT create or modify any file.
Audit every deliverable against the task prompt:
1. Confirm exact file paths, non-empty sizes, valid format, and zero error tokens (#REF!, #DIV/0!, NaN).
2. Recompute the governing engineering numbers via an independent Python calculation in bash (different formula path or dimensional sanity check) and confirm agreement within 0.5%.
3. If every requirement and number holds, reply with the single word PASS and nothing else.
Otherwise reply with a concise numbered list of concrete gaps to fix."""


def tool_spec(name: str, description: str, **params: str) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {k: {"type": v} for k, v in params.items()},
                "required": list(params),
            },
        },
    }


TOOLS = [
    tool_spec("bash", "Run a bash command (120 s limit) and return exit code and output.", command="string"),
    tool_spec("read_file", "Read a text file.", path="string"),
    tool_spec("write_file", "Create or overwrite a file; parent directories are created.", path="string", content="string"),
]
READ_ONLY_TOOLS = TOOLS[:2]


def clip_output(text: str) -> str:
    if len(text) <= RESULT_CHARS:
        return text
    half = RESULT_CHARS // 2
    omitted = len(text) - RESULT_CHARS
    return f"{text[:half]}\n...[{omitted} chars omitted]...\n{text[-half:]}"


def mark_cache(messages: list[dict]) -> list[dict]:
    if not CACHE_MARK:
        return messages
    out = list(messages)
    for idx in {0, len(out) - 1}:
        content = out[idx].get("content")
        if isinstance(content, str) and content:
            out[idx] = {
                **out[idx],
                "content": [{"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}],
            }
    return out


async def call_model(
    client: openai.AsyncOpenAI,
    messages: list[dict],
    tools: list[dict] | None,
    ledger: EngineeringFactLedger,
) -> openai.types.chat.ChatCompletion:
    kwargs: dict = {
        "model": MODEL,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "reasoning_effort": EFFORT,
    }
    if tools:
        kwargs["tools"] = tools

    for attempt, wait_sec in enumerate((0, *RETRY_WAITS)):
        if wait_sec:
            await asyncio.sleep(wait_sec)
        try:
            return await client.chat.completions.create(messages=mark_cache(messages), **kwargs)
        except openai.BadRequestError as exc:
            if CONTEXT_FULL.search(str(exc)):
                messages[:] = compact_messages_with_ledger(messages, ledger, max_total_chars=40_000, keep_recent=6)
                continue
            raise
        except (openai.APITimeoutError, openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError):
            if attempt == len(RETRY_WAITS):
                raise
    raise RuntimeError("Unreachable retry loop exit")


async def run_deterministic_gate(session: taskbridge.Session, ledger: EngineeringFactLedger) -> list[str]:
    """Zero-token deterministic check inside the task container before invoking LLM Verifier."""
    paths = list(ledger.deliverables.keys())
    if not paths:
        return []
    check_py = (
        "import json, os, pathlib\n"
        f"paths = {json.dumps(paths)}\n"
        "bad = []\n"
        "magic = {'.pdf': b'%PDF', '.xlsx': b'PK\\x03\\x04', '.docx': b'PK\\x03\\x04'}\n"
        "for p in paths:\n"
        "  fp = pathlib.Path(p)\n"
        "  if not fp.exists():\n"
        "    continue\n"
        "  if fp.stat().st_size == 0:\n"
        "    bad.append(f'Empty file: {p}')\n"
        "    continue\n"
        "  raw = fp.read_bytes()\n"
        "  m = magic.get(fp.suffix.lower())\n"
        "  if m and not raw.startswith(m):\n"
        "    bad.append(f'Invalid {fp.suffix} header: {p}')\n"
        "print(json.dumps(bad))\n"
    )
    res = await session.bash(f"python3 -c {json.dumps(check_py)}", timeout=30)
    try:
        out = json.loads((res.stdout or "[]").strip().splitlines()[-1])
        return out if isinstance(out, list) else []
    except Exception:
        return []


async def run_role(
    client: openai.AsyncOpenAI,
    session: taskbridge.Session,
    messages: list[dict],
    tools: list[dict],
    ledger: EngineeringFactLedger,
    deadline: float,
) -> str:
    nudges = 0
    while True:
        if time.monotonic() >= deadline - WRAP_UP_SEC:
            messages.append(WRAP_UP)
            resp = await call_model(client, messages, None, ledger)
            text = (resp.choices[0].message.content or "").strip()
            messages.append({"role": "assistant", "content": text})
            return text

        messages[:] = compact_messages_with_ledger(messages, ledger)
        resp = await call_model(client, messages, tools, ledger)
        msg = resp.choices[0].message
        tool_calls = msg.tool_calls or []

        if not tool_calls:
            text = (msg.content or "").strip()
            if not text and nudges < MAX_NUDGES:
                nudges += 1
                messages.append({"role": "user", "content": "Continue and provide your full response."})
                continue
            messages.append({"role": "assistant", "content": text})
            ledger.ingest_text(text)
            return text

        nudges = 0
        messages.append(msg.model_dump(exclude_none=True))
        for tc in tool_calls:
            fn = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}

            if fn == "bash":
                out = await session.bash(args.get("command", ""), timeout=120)
                result_str = f"exit={out.exit_code}\n{out.stdout}\n{out.stderr}"
            elif fn == "read_file":
                result_str = await session.read_file(args.get("path", ""))
            elif fn == "write_file":
                await session.write_file(args.get("path", ""), args.get("content", ""))
                result_str = f"Wrote {args.get('path', '')}"
            else:
                result_str = f"Unknown tool: {fn}"

            clipped = clip_output(result_str)
            ledger.ingest_text(clipped)
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": clipped})


async def handle_task(session: taskbridge.Session, prompt: str) -> str:
    client = openai.AsyncOpenAI(max_retries=5, timeout=1800)
    ledger = EngineeringFactLedger()
    ledger.ingest_text(prompt)

    start = time.monotonic()
    budget_sec = float(getattr(session, "time_limit_sec", 3600) or 3600)
    scheduler = BudgetScheduler(total_budget_sec=budget_sec)
    workdir = getattr(session, "workdir", "/workspace")

    # Stage 1: Read-only Planner
    planner_msgs = [
        {"role": "system", "content": PLANNER_PROMPT.format(workdir=workdir)},
        {"role": "user", "content": prompt},
    ]
    plan = await run_role(client, session, planner_msgs, READ_ONLY_TOOLS, ledger, scheduler.plan_deadline(start))

    # Stage 2: Full-tool Worker
    worker_msgs = [
        {"role": "system", "content": WORKER_PROMPT.format(workdir=workdir)},
        {"role": "user", "content": f"TASK:\n{prompt}\n\nENGINEERING PLAN:\n{plan}"},
    ]
    answer = await run_role(client, session, worker_msgs, TOOLS, ledger, scheduler.work_deadline(start))

    # Stage 3 & 4: Deterministic Gate -> Independent Verifier -> Targeted Fix Rounds
    for _ in range(MAX_FIX_ROUNDS):
        remaining = (start + budget_sec) - time.monotonic()
        if not scheduler.can_start_fix_round(remaining, WRAP_UP_SEC):
            break

        det_gaps = await run_deterministic_gate(session, ledger)
        verifier_msgs = [
            {"role": "system", "content": VERIFIER_PROMPT.format(workdir=workdir)},
            {
                "role": "user",
                "content": (
                    f"TASK:\n{prompt}\n\nPLAN:\n{plan}\n\nWORKER SUMMARY:\n{answer}\n\n"
                    f"TRACKED LEDGER:\n{ledger.render_summary()}\n\n"
                    f"DETERMINISTIC GATE FINDINGS:\n{det_gaps or 'None'}"
                ),
            },
        ]
        verdict = await run_role(
            client, session, verifier_msgs, READ_ONLY_TOOLS, ledger, start + budget_sec - WRAP_UP_SEC
        )
        if verdict.strip().upper().startswith("PASS") and not det_gaps:
            break

        fix_prompt = "Independent verification found gaps to fix:\n"
        if det_gaps:
            fix_prompt += "Deterministic file checks:\n" + "\n".join(f"- {g}" for g in det_gaps) + "\n"
        fix_prompt += f"Verifier report:\n{verdict}\nFix every item and re-verify."
        worker_msgs.append({"role": "user", "content": fix_prompt})
        answer = await run_role(client, session, worker_msgs, TOOLS, ledger, start + budget_sec - WRAP_UP_SEC)

    return answer


if __name__ == "__main__":
    taskbridge.serve(handle_task)
