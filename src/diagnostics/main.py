"""Command-line entry point for the Packaged CLI Diagnostics Tool."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

from diagnostics.report import (
    EXIT_IO_ERROR,
    determine_exit_code,
    format_human_report,
    format_json_report,
    write_report,
)
from diagnostics.system_info import collect_system_diagnostics

APP_VERSION = "1.0.0"


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser for ``diagnostics``."""
    parser = argparse.ArgumentParser(
        prog="diagnostics",
        description=(
            "Inspect the local developer environment and produce a deterministic "
            "diagnostic health report."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output the diagnostic report as formatted JSON.",
    )
    parser.add_argument(
        "-o",
        "--output",
        metavar="PATH",
        help="Save the report to PATH (writes JSON when PATH ends with .json or --json is set).",
    )
    parser.add_argument(
        "--disk-path",
        metavar="PATH",
        default=None,
        help="Directory or mount point to inspect for disk space (defaults to current directory).",
    )
    parser.add_argument(
        "--config-path",
        action="append",
        metavar="PATH",
        default=None,
        help="Configuration path to validate (may be specified multiple times).",
    )
    parser.add_argument(
        "--check-module",
        action="append",
        metavar="MODULE",
        default=None,
        help="Additional required Python module to check (may be specified multiple times).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 when warnings are present as well as errors.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {APP_VERSION}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ``diagnostics`` CLI and return a process exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    required_modules = None
    if args.check_module:
        from diagnostics.system_info import DEFAULT_REQUIRED_MODULES

        required_modules = list(DEFAULT_REQUIRED_MODULES) + list(args.check_module)

    report = collect_system_diagnostics(
        disk_path=args.disk_path,
        config_paths=args.config_path,
        required_modules=required_modules,
    )

    json_output = format_json_report(report)
    human_output = format_human_report(report)

    if args.output:
        want_file_json = args.json or Path(args.output).suffix.lower() == ".json"
        file_content = json_output if want_file_json else human_output
        try:
            saved_path = write_report(file_content, args.output)
        except (OSError, ValueError) as exc:
            sys.stderr.write(f"Error writing report to '{args.output}': {exc}\n")
            return EXIT_IO_ERROR

        if args.json:
            sys.stdout.write(json_output)
            sys.stderr.write(f"Report saved to {saved_path}\n")
        else:
            sys.stdout.write(human_output)
            sys.stdout.write(f"Report saved to {saved_path}\n")
    else:
        sys.stdout.write(json_output if args.json else human_output)

    return determine_exit_code(report, strict=args.strict)


if __name__ == "__main__":
    raise SystemExit(main())
