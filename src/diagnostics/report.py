"""Report formatting, exit-code evaluation, and file output helpers."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_IO_ERROR = 2

_STATUS_TAGS: dict[str, str] = {
    "error": "[ERROR]",
    "healthy": "[HEALTHY]",
    "missing": "[MISSING]",
    "ok": "[OK]",
    "unset": "[UNSET]",
    "warning": "[WARN]",
}


def _tag(status: str) -> str:
    return _STATUS_TAGS.get(status, f"[{status.upper()}]")


def determine_exit_code(report: Mapping[str, Any], *, strict: bool = False) -> int:
    """Return a meaningful process exit code for a diagnostic report.

    - ``0``: No errors (and no warnings if ``strict=True``).
    - ``1``: One or more errors (or warnings when ``strict=True``).
    """
    summary = report.get("summary", {})
    overall = summary.get("overall_status", "error")
    if overall == "error":
        return EXIT_ERROR
    if strict and overall == "warning":
        return EXIT_ERROR
    return EXIT_OK


def format_json_report(report: Mapping[str, Any], *, indent: int = 2) -> str:
    """Serialize a diagnostic report deterministically as formatted JSON."""
    return json.dumps(report, indent=indent, sort_keys=True, ensure_ascii=False) + "\n"


def format_human_report(report: Mapping[str, Any]) -> str:
    """Render a diagnostic report as readable, ASCII-safe terminal text."""
    lines: list[str] = []
    summary = report.get("summary", {})
    os_info = report.get("os", {})
    python_info = report.get("python", {})
    disk_info = report.get("disk", {})
    env_info = report.get("environment", {})
    tools = report.get("tools", [])
    deps = report.get("dependencies", {}).get("modules", [])
    config_paths = report.get("config_paths", [])

    divider = "=" * 64
    lines.append(divider)
    lines.append("CLI Diagnostics Report")
    lines.append(divider)
    lines.append(
        f"Overall Status : {_tag(str(summary.get('overall_status', 'error')))} "
        f"(passed: {summary.get('checks_passed', 0)}, "
        f"warnings: {summary.get('warning_count', 0)}, "
        f"errors: {summary.get('error_count', 0)})"
    )
    lines.append(f"Generated At   : {report.get('generated_at', 'unknown')}")
    lines.append(f"Schema Version : {report.get('schema_version', 'unknown')}")
    lines.append("")

    # Operating system
    lines.append("Operating System")
    lines.append("-" * 64)
    lines.append(f"  Platform     : {os_info.get('platform', 'unknown')}")
    lines.append(f"  Architecture : {os_info.get('machine', 'unknown')}")
    lines.append(f"  Hostname     : {os_info.get('hostname', 'unknown')}")
    lines.append(f"  CPU Count    : {os_info.get('cpu_count', 'unknown')}")
    lines.append("")

    # Python
    lines.append("Python Environment")
    lines.append("-" * 64)
    lines.append(
        f"  {_tag(str(python_info.get('status', 'error'))):<9} "
        f"Python {python_info.get('version', 'unknown')} "
        f"({python_info.get('implementation', 'unknown')}, "
        f"{python_info.get('architecture', 'unknown')})"
    )
    lines.append(f"  Executable   : {python_info.get('executable', 'unknown')}")
    lines.append(
        f"  Virtualenv   : {'yes' if python_info.get('in_virtualenv') else 'no'}"
    )
    lines.append(f"  Min Required : >= {python_info.get('min_required', 'unknown')}")
    lines.append("")

    # Disk space
    lines.append("Disk Space")
    lines.append("-" * 64)
    if disk_info.get("total_gb") is not None:
        lines.append(
            f"  {_tag(str(disk_info.get('status', 'error'))):<9} "
            f"{disk_info.get('path', '')} -> "
            f"{disk_info.get('free_gb'):.2f} GB free / "
            f"{disk_info.get('total_gb'):.2f} GB total "
            f"({disk_info.get('used_percent'):.1f}% used)"
        )
    else:
        lines.append(
            f"  {_tag(str(disk_info.get('status', 'error'))):<9} "
            f"{disk_info.get('path', '')}"
        )
    if disk_info.get("error"):
        lines.append(f"            Details: {disk_info['error']}")
    lines.append("")

    # Developer tools
    lines.append("Developer Tools")
    lines.append("-" * 64)
    for tool in tools:
        req_label = "required" if tool.get("required") else "optional"
        version = tool.get("version") or "not detected"
        lines.append(
            f"  {_tag(str(tool.get('status', 'missing'))):<9} "
            f"{tool.get('name', ''):<10} ({req_label}) : {version}"
        )
        if tool.get("path"):
            lines.append(f"            Path: {tool['path']}")
        if tool.get("error"):
            lines.append(f"            Details: {tool['error']}")
    lines.append("")

    # Dependencies
    lines.append("Python Dependencies")
    lines.append("-" * 64)
    for mod in deps:
        req_label = "required" if mod.get("required") else "optional"
        ver_suffix = f" ({mod['version']})" if mod.get("version") else ""
        lines.append(
            f"  {_tag(str(mod.get('status', 'missing'))):<9} "
            f"{mod.get('name', ''):<14} ({req_label}){ver_suffix}"
        )
        if mod.get("error"):
            lines.append(f"            Details: {mod['error']}")
    lines.append("")

    # Environment variables
    lines.append("Environment Variables")
    lines.append("-" * 64)
    for var in env_info.get("variables", []):
        val_display = var.get("value") if var.get("is_set") else "(not set)"
        lines.append(
            f"  {_tag(str(var.get('status', 'unset'))):<9} "
            f"{var.get('name', ''):<14} = {val_display}"
        )
    lines.append("")

    # Config paths
    lines.append("Configuration Paths")
    lines.append("-" * 64)
    for cfg in config_paths:
        kind = f" ({cfg['kind']})" if cfg.get("kind") else ""
        lines.append(
            f"  {_tag(str(cfg.get('status', 'missing'))):<9} "
            f"{cfg.get('path', '')}{kind}"
        )
        if cfg.get("error"):
            lines.append(f"            Details: {cfg['error']}")
    lines.append("")

    # Issues summary
    issues = summary.get("issues", [])
    lines.append("Issues Summary")
    lines.append("-" * 64)
    if not issues:
        lines.append("  No issues detected.")
    else:
        for issue in issues:
            lines.append(
                f"  {_tag(str(issue.get('severity', 'warning'))):<9} "
                f"[{issue.get('category', 'general')}] {issue.get('message', '')}"
            )
    lines.append(divider)
    return "\n".join(lines) + "\n"


def write_report(content: str, output_path: str | os.PathLike[str]) -> Path:
    """Write formatted report content to ``output_path`` using UTF-8 encoding."""
    if output_path is None:
        raise ValueError("Output path cannot be None.")

    raw = os.fspath(output_path)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Output path must be a non-empty string.")
    if "\x00" in raw:
        raise ValueError("Output path contains a null byte.")

    target = Path(raw).expanduser()
    if target.exists() and target.is_dir():
        raise IsADirectoryError(f"Output path is a directory: {target}")

    if target.parent and not target.parent.exists():
        target.parent.mkdir(parents=True, exist_ok=True)

    target.write_text(content, encoding="utf-8")
    return target.resolve(strict=False)
