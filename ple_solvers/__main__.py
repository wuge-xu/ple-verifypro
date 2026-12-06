"""Command-line interface for ple_solvers so containerized PLE agents can invoke
zero-hallucination 4-discipline calculations directly from bash.

Example:
  python -m ple_solvers simply_supported_beam '{"span_m": 6.0, "udl_kn_m": 10.0}'
"""

from __future__ import annotations

import json
import sys

import ple_solvers


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args or args[0] in ("-h", "--help", "list"):
        print(json.dumps({"available_solvers": ple_solvers.__all__}, indent=2))
        return 0

    func_name = args[0]
    if func_name not in ple_solvers.__all__:
        print(json.dumps({"error": f"Unknown solver: {func_name}", "available": ple_solvers.__all__}), file=sys.stderr)
        return 2

    payload = json.loads(args[1]) if len(args) > 1 else {}
    fn = getattr(ple_solvers, func_name)
    result = fn(**payload)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
