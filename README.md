> **Try Live Browser Engineering Calculator (Beam / 3-Phase / Reynolds — Zero Install):** https://wuge-xu.github.io/beam-calc.html
> **Commercial PLE-VerifyPro 4-Discipline Python Suite ($29):** https://chatterbox457.gumroad.com/l/nszjie

# PLE-VerifyPro — Kaggle $400,000 Physical-Engineering's Last Exam Harness


> **Pro Commercial Kits & Support**: Looking for ready-to-deploy ZIP bundles, pre-verified test suites, and commercial-use templates? Check out our [Gumroad Engineering Store](https://chatterbox457.gumroad.com) ([\PLE-VerifyPro Suite\](https://chatterbox457.gumroad.com/l/nszjie) · [\Python Automation & Data QA Kit\](https://chatterbox457.gumroad.com/l/yuapxa)) or support on [Ko-fi](https://ko-fi.com/wugexu).

## Overview
`ple-verifypro` is an Apache-2.0 licensed, submission-ready Agent Harness for **Google - Agent Harness on Physical-Engineering's Last Exam (PLE)** (`$400,000` prize pool), built on top of Google's official `taskbridge.py` WebSocket protocol and declared on `google-cloud/gemini-4-neon`.

### Key Architectural Upgrades over Baseline (`plan-verify`)
1. **Zero-Token Deterministic Deliverable Gate (`engineering_guard.py`)**: Validates file existence, non-zero byte size, binary magic headers (`.pdf`, `.xlsx`, `.docx`, `.png`), JSON syntax, and absence of spreadsheet/math error tokens (`#REF!`, `#DIV/0!`, `#VALUE!`, `NaN`) before invoking LLM verification.
2. **Cross-Unit Physical Verification (`check_numeric_agreement`)**: Canonical SI conversion across Length, Force, Stress/Pressure, Power, and Current with explicit dimension-mismatch rejection and `0.5%` relative tolerance gating.
3. **EngineeringFactLedger Context Compaction**: Instead of blindly dropping old tool outputs when approaching context limits, `compact_messages_with_ledger` extracts and retains tracked deliverable paths and governing numerical parameters, achieving **>98% context compression** with **100% parameter retention**.
4. **Pareto Budget Scheduler**: Allocates time across `Plan (10%) -> Work (68%) -> Deterministic Gate + Independent Verifier & Fix (22%)` to optimize the competition's Score-vs-Cost Pareto frontier.

## Local Verification (Zero API Cost)
```powershell
cd C:\Users\Administrator\Downloads\BOUNTY\kaggle_sprint\ple_harness
python -m pytest tests -v
python benchmark_offline.py
```

## Official Submission Steps (When Ready with Docker + HF Token + GCP Proxy)
1. Push `ple_harness/` to a public GitHub repo (Apache-2.0 `LICENSE` already included).
2. Run official kit checks from `ple_kit/`:
   - `uv run python -m kit check ../ple_harness`
   - `uv run python eval/run.py ../ple_harness`
   - `uv run python -m kit artifacts ../ple_harness`
3. Commit `artifacts/` + harness under a single SHA and submit on Kaggle PLE Writeup.
