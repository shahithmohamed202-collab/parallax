"""Command-line interface for local Parallax PDF inspection."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import inspect_pdf
from .inspector import PdfInspectionError

APPLICATION_NAME = "Parallax"
try:
    APPLICATION_VERSION = version("parallax-pdf-inspector")
except PackageNotFoundError:
    # Keep ``python -m parallax`` usable from an unpackaged source checkout.
    APPLICATION_VERSION = "0.1.0"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="parallax",
        description="Inspect a local PDF for evidence about text visibility.",
    )
    parser.add_argument("input", nargs="?", type=Path, help="input PDF file")
    parser.add_argument("--output", type=Path, help="write the JSON report to PATH")
    parser.add_argument("--pretty", action="store_true", help="format JSON with indentation")
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {APPLICATION_VERSION}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""

    parser = _parser()
    args = parser.parse_args(argv)
    if args.input is None:
        parser.error("the following arguments are required: input")

    try:
        result = inspect_pdf(args.input)
    except (FileNotFoundError, PdfInspectionError, OSError) as exc:
        print(f"parallax: error: {exc}", file=sys.stderr)
        return 2

    report = result.to_dict()
    report["source"] = args.input.name
    report["application"] = {"name": APPLICATION_NAME, "version": APPLICATION_VERSION}
    report["input_filename"] = args.input.name
    report["page_count"] = len(result.pages)
    serialized = json.dumps(
        report,
        # Escapes keep stdout safe on Windows consoles that cannot encode every
        # extracted PDF character; JSON consumers recover the original Unicode.
        ensure_ascii=True,
        indent=2 if args.pretty else None,
    )

    if args.output is None:
        print(serialized)
        return 0

    try:
        args.output.write_text(serialized + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"parallax: error: cannot write report '{args.output}': {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
