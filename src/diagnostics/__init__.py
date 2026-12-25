"""Packaged CLI Diagnostics Tool."""

from diagnostics.main import main
from diagnostics.report import (
    EXIT_ERROR,
    EXIT_IO_ERROR,
    EXIT_OK,
    determine_exit_code,
    format_human_report,
    format_json_report,
    write_report,
)
from diagnostics.system_info import collect_system_diagnostics

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "EXIT_OK",
    "EXIT_ERROR",
    "EXIT_IO_ERROR",
    "collect_system_diagnostics",
    "determine_exit_code",
    "format_human_report",
    "format_json_report",
    "write_report",
    "main",
]
