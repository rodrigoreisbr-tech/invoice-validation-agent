"""Command line: invoiceguard generate | eval | report | check FILE."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import warnings
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    warnings.filterwarnings("ignore", category=FutureWarning)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(prog="invoiceguard", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("generate", help="write the ledger, the invoices and the labels to data/")
    sub.add_parser("eval", help="run every model on every invoice and write results/")
    sub.add_parser("report", help="recompute metrics from saved outputs (no API calls)")
    one = sub.add_parser("check", help="extract and validate one invoice (PDF or image)")
    one.add_argument("file", type=Path)
    one.add_argument("--model", default="gpt-4.1")
    args = parser.parse_args(argv)

    if args.cmd == "generate":
        from .generate import generate

        print(json.dumps(generate(), indent=2))
    elif args.cmd in ("eval", "report"):
        from .evaluate import rebuild, run_all, to_markdown

        print(to_markdown(run_all() if args.cmd == "eval" else rebuild()))
    else:
        from .common import DATA, LLM
        from .evaluate import process
        from .ledger import Ledger

        out = process(args.file, Ledger.load(DATA / "ledger.json"), LLM(), args.model)
        print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
