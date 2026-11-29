# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "httpx>=0.27",
#   "beautifulsoup4>=4.12",
#   "lxml>=5.0",
#   "pyyaml>=6.0",
#   "jsonschema>=4.21",
#   "rapidfuzz>=3.6",
# ]
# ///
"""isr — the command-line engine of the india-smallcap-research Skill.

Run with:  uv run ~/.claude/skills/india-smallcap-research/scripts/isr.py <command> [args]
Every command prints one JSON object on stdout: {"ok": true, ...} or {"ok": false, "error": ...}.
`isr.py --help` lists commands; `isr.py <command> --help` shows one.
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from isr import commands  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="isr", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, (fn, configure, help_text) in commands.REGISTRY.items():
        p = sub.add_parser(name, help=help_text, description=help_text)
        configure(p)
        p.set_defaults(_fn=fn)
    args = parser.parse_args(argv)
    try:
        result = args._fn(args)
        out = {"ok": True, **(result or {})}
        code = 0
    except SystemExit as e:
        if isinstance(e.code, int):
            raise
        out, code = {"ok": False, "error": str(e.code)}, 1
    except Exception as e:  # report, never hide
        out, code = {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc(limit=4)}, 1
    # compact: every byte printed here is read by the model, often many times over a run
    print(json.dumps(out, ensure_ascii=False, default=str, separators=(",", ":")))
    return code


if __name__ == "__main__":
    sys.exit(main())
