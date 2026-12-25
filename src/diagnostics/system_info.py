"""System and developer environment diagnostic collectors.

All checks rely solely on the Python standard library, degrade gracefully when
optional tools or inaccessible resources are encountered, and return JSON-ready
dictionaries with predictable schemas.
"""

from __future__ import annotations

from datetime import datetime, timezone
import importlib.metadata
import importlib.util
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from typing import Any, Mapping, Sequence

SCHEMA_VERSION = "1.0.0"
MIN_PYTHON_VERSION: tuple[int, int] = (3, 9)
DEFAULT_WARNING_DISK_GB = 5.0
DEFAULT_CRITICAL_DISK_GB = 1.0
BYTES_PER_GB = 1024**3

DEFAULT_REQUIRED_MODULES: tuple[str, ...] = (
    "argparse",
    "json",
    "pathlib",
    "platform",
    "shutil",
    "subprocess",
)

DEFAULT_OPTIONAL_MODULES: tuple[str, ...] = (
    "pip",
    "setuptools",
    "pytest",
    "venv",
)

DEFAULT_TOOL_SPECS: tuple[dict[str, Any], ...] = (
    {"name": "python", "required": True, "version_args": ("--version",)},
    {"name": "git", "required": True, "version_args": ("--version",)},
    {"name": "pip", "required": False, "version_args": ("--version",)},
    {"name": "node", "required": False, "version_args": ("--version",)},
    {"name": "npm", "required": False, "version_args": ("--version",)},
    {"name": "docker", "required": False, "version_args": ("--version",)},
    {"name": "curl", "required": False, "version_args": ("--version",)},
    {"name": "ssh", "required": False, "version_args": ("-V",)},
)

_SENSITIVE_KEY_MARKERS: tuple[str, ...] = (
    "TOKEN",
    "SECRET",
    "PASSWORD",
    "PASSWD",
    "API_KEY",
    "PRIVATE_KEY",
    "CREDENTIAL",
    "AUTH",
)

_WINDOWS_INVALID_PATH_CHARS = frozenset('<>:"|?*')


def _is_sensitive_env_name(name: str) -> bool:
    upper = name.upper()
    return any(marker in upper for marker in _SENSITIVE_KEY_MARKERS)


def _format_timestamp() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _validate_path_syntax(raw_path: Any) -> tuple[str | None, str | None]:
    """Validate basic path syntax before touching the filesystem.

    Returns ``(normalized_string, error_message)``.
    """
    if raw_path is None:
        return None, "Path is empty or None."

    if not isinstance(raw_path, (str, os.PathLike)):
        return None, f"Path must be a string or path-like object, got {type(raw_path).__name__}."

    try:
        path_str = os.fspath(raw_path)
    except (TypeError, ValueError) as exc:
        return None, f"Could not convert path object: {exc}"

    if not isinstance(path_str, str):
        return None, "Binary paths are not supported."

    if not path_str.strip():
        return None, "Path is empty or whitespace-only."

    if "\x00" in path_str:
        return None, "Path contains a null byte."

    if any(ord(ch) < 32 for ch in path_str):
        return None, "Path contains illegal control characters."

    if os.name == "nt":
        # Allow a single drive prefix such as "C:" or "C:\"
        check_part = path_str[2:] if len(path_str) >= 2 and path_str[0].isalpha() and path_str[1] == ":" else path_str
        if any(ch in _WINDOWS_INVALID_PATH_CHARS for ch in check_part):
            return None, "Path contains invalid Windows filename characters."

    return path_str, None


def get_os_info() -> dict[str, Any]:
    """Collect cross-platform operating system metadata."""
    hostname = ""
    try:
        hostname = platform.node()
    except OSError:
        hostname = "unknown"

    return {
        "cpu_count": os.cpu_count(),
        "hostname": hostname or "unknown",
        "machine": platform.machine() or "unknown",
        "platform": platform.platform(),
        "release": platform.release() or "unknown",
        "system": platform.system() or "unknown",
        "version": platform.version() or "unknown",
    }


def detect_python_info(
    min_version: tuple[int, int] = MIN_PYTHON_VERSION,
) -> dict[str, Any]:
    """Inspect the active Python interpreter and validate the minimum version."""
    version_tuple = (
        sys.version_info.major,
        sys.version_info.minor,
        sys.version_info.micro,
    )
    meets_requirement = (version_tuple[0], version_tuple[1]) >= min_version
    in_virtualenv = sys.prefix != getattr(sys, "base_prefix", sys.prefix) or hasattr(
        sys, "real_prefix"
    )

    return {
        "architecture": platform.architecture()[0],
        "executable": sys.executable,
        "implementation": platform.python_implementation(),
        "in_virtualenv": in_virtualenv,
        "meets_requirement": meets_requirement,
        "min_required": f"{min_version[0]}.{min_version[1]}",
        "prefix": sys.prefix,
        "status": "ok" if meets_requirement else "error",
        "version": platform.python_version(),
        "version_info": {
            "major": version_tuple[0],
            "micro": version_tuple[2],
            "minor": version_tuple[1],
        },
    }


def check_disk_space(
    path: str | os.PathLike[str] | None = None,
    *,
    warning_gb: float = DEFAULT_WARNING_DISK_GB,
    critical_gb: float = DEFAULT_CRITICAL_DISK_GB,
) -> dict[str, Any]:
    """Check total, used, and free disk space for ``path``."""
    target: str | os.PathLike[str] = os.getcwd() if path is None else path
    path_str, syntax_error = _validate_path_syntax(target)
    if syntax_error is not None or path_str is None:
        return {
            "error": syntax_error,
            "free_bytes": None,
            "free_gb": None,
            "path": str(target) if target is not None else "",
            "status": "error",
            "total_bytes": None,
            "total_gb": None,
            "used_bytes": None,
            "used_gb": None,
            "used_percent": None,
        }

    try:
        expanded = str(Path(path_str).expanduser())
        usage = shutil.disk_usage(expanded)
    except (OSError, ValueError, TypeError) as exc:
        return {
            "error": f"Unable to inspect disk usage: {exc}",
            "free_bytes": None,
            "free_gb": None,
            "path": path_str,
            "status": "error",
            "total_bytes": None,
            "total_gb": None,
            "used_bytes": None,
            "used_gb": None,
            "used_percent": None,
        }

    total_bytes = int(usage.total)
    used_bytes = int(usage.used)
    free_bytes = int(usage.free)
    total_gb = round(total_bytes / BYTES_PER_GB, 2)
    used_gb = round(used_bytes / BYTES_PER_GB, 2)
    free_gb = round(free_bytes / BYTES_PER_GB, 2)
    used_percent = round((used_bytes / total_bytes) * 100, 2) if total_bytes > 0 else 0.0

    if total_bytes <= 0:
        status = "error"
        error_msg: str | None = "Reported disk total size is zero bytes."
    elif free_gb < critical_gb:
        status = "error"
        error_msg = f"Critically low disk space: {free_gb:.2f} GB free (threshold: {critical_gb:.2f} GB)."
    elif free_gb < warning_gb:
        status = "warning"
        error_msg = f"Low disk space: {free_gb:.2f} GB free (threshold: {warning_gb:.2f} GB)."
    else:
        status = "ok"
        error_msg = None

    return {
        "error": error_msg,
        "free_bytes": free_bytes,
        "free_gb": free_gb,
        "path": expanded,
        "status": status,
        "total_bytes": total_bytes,
        "total_gb": total_gb,
        "used_bytes": used_bytes,
        "used_gb": used_gb,
        "used_percent": used_percent,
    }


def _default_env_specs() -> list[tuple[str, bool]]:
    """Return ``(var_name, required)`` pairs appropriate for the current OS."""
    if os.name == "nt":
        return [
            ("PATH", True),
            ("USERPROFILE", True),
            ("COMSPEC", False),
            ("TEMP", False),
            ("TMP", False),
            ("VIRTUAL_ENV", False),
            ("CONDA_PREFIX", False),
            ("PYTHONPATH", False),
            ("PYTHONUTF8", False),
            ("EDITOR", False),
        ]
    return [
        ("PATH", True),
        ("HOME", True),
        ("SHELL", False),
        ("LANG", False),
        ("TMPDIR", False),
        ("VIRTUAL_ENV", False),
        ("CONDA_PREFIX", False),
        ("PYTHONPATH", False),
        ("EDITOR", False),
    ]


def _inspect_path_variable(raw_value: str) -> dict[str, Any]:
    """Summarize PATH entries and flag missing or duplicate directories."""
    entries = [entry for entry in raw_value.split(os.pathsep) if entry]
    seen: set[str] = set()
    duplicates: list[str] = []
    missing: list[str] = []

    for entry in entries:
        normalized = os.path.normcase(os.path.normpath(entry))
        if normalized in seen:
            duplicates.append(entry)
        else:
            seen.add(normalized)

        _, syntax_err = _validate_path_syntax(entry)
        if syntax_err is not None:
            missing.append(entry)
            continue

        try:
            if not Path(entry).exists():
                missing.append(entry)
        except OSError:
            missing.append(entry)

    return {
        "duplicate_count": len(duplicates),
        "entry_count": len(entries),
        "missing_count": len(missing),
        "missing_entries_sample": sorted(set(missing))[:10],
        "valid_count": len(entries) - len(missing),
    }


def inspect_environment_variables(
    extra_vars: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Inspect important environment variables and detect common misconfigurations."""
    source_env: Mapping[str, str] = os.environ if env is None else env
    specs = _default_env_specs()
    known_names = {name for name, _ in specs}

    if extra_vars:
        for var in sorted(set(extra_vars)):
            if var and var not in known_names:
                specs.append((var, False))
                known_names.add(var)

    variables: list[dict[str, Any]] = []
    issues: list[dict[str, str]] = []
    has_error = False
    has_warning = False

    for name, required in sorted(specs, key=lambda item: item[0]):
        raw_value = source_env.get(name)
        is_set = raw_value is not None and raw_value != ""
        entry: dict[str, Any] = {
            "is_set": is_set,
            "name": name,
            "required": required,
            "status": "ok",
            "value": None,
        }

        if not is_set:
            if required:
                entry["status"] = "error"
                has_error = True
                issues.append(
                    {
                        "category": "environment",
                        "message": f"Required environment variable '{name}' is not set.",
                        "severity": "error",
                    }
                )
            else:
                entry["status"] = "unset"
            variables.append(entry)
            continue

        assert raw_value is not None
        if _is_sensitive_env_name(name):
            entry["value"] = "<redacted>"
        elif name == "PATH":
            summary = _inspect_path_variable(raw_value)
            entry["path_summary"] = summary
            entry["value"] = f"{summary['entry_count']} entries ({summary['valid_count']} valid)"
            if summary["missing_count"] > 0:
                entry["status"] = "warning"
                has_warning = True
                issues.append(
                    {
                        "category": "environment",
                        "message": f"PATH contains {summary['missing_count']} missing or inaccessible entr{'y' if summary['missing_count'] == 1 else 'ies'}.",
                        "severity": "warning",
                    }
                )
        else:
            entry["value"] = raw_value
            if name in {"VIRTUAL_ENV", "CONDA_PREFIX"}:
                _, syntax_err = _validate_path_syntax(raw_value)
                if syntax_err is not None:
                    entry["status"] = "warning"
                    has_warning = True
                    issues.append(
                        {
                            "category": "environment",
                            "message": f"{name} has malformed path: {syntax_err}",
                            "severity": "warning",
                        }
                    )
                else:
                    try:
                        if not Path(raw_value).is_dir():
                            entry["status"] = "warning"
                            has_warning = True
                            issues.append(
                                {
                                    "category": "environment",
                                    "message": f"{name} points to a non-existent directory: {raw_value}",
                                    "severity": "warning",
                                }
                            )
                    except OSError as exc:
                        entry["status"] = "warning"
                        has_warning = True
                        issues.append(
                            {
                                "category": "environment",
                                "message": f"Could not access {name} ({raw_value}): {exc}",
                                "severity": "warning",
                            }
                        )

        variables.append(entry)

    overall_status = "error" if has_error else ("warning" if has_warning else "ok")
    return {
        "issues": issues,
        "status": overall_status,
        "variables": variables,
    }


def _extract_version_line(stdout: str, stderr: str) -> str | None:
    """Return the first non-empty line from command output."""
    for stream in (stdout, stderr):
        for line in stream.splitlines():
            cleaned = line.strip()
            if cleaned:
                return cleaned
    return None


def _run_tool_version(
    executable: str,
    version_args: Sequence[str],
    timeout_seconds: float,
) -> tuple[str | None, str | None]:
    """Run ``executable`` with ``version_args`` and return ``(version, error)``."""
    try:
        completed = subprocess.run(
            [executable, *version_args],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            shell=False,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, f"Timed out after {timeout_seconds:.1f}s while checking version."
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return None, f"Failed to execute version check: {exc}"

    version_line = _extract_version_line(completed.stdout or "", completed.stderr or "")
    if completed.returncode != 0 and not version_line:
        return None, f"Version command exited with code {completed.returncode}."
    return version_line, None


def detect_tool(
    name: str,
    *,
    required: bool = False,
    version_args: Sequence[str] = ("--version",),
    timeout_seconds: float = 5.0,
) -> dict[str, Any]:
    """Detect whether a developer CLI tool is installed and query its version."""
    executable = shutil.which(name)
    if executable is None and name == "python":
        executable = shutil.which("python3") or (sys.executable if sys.executable else None)

    if not executable:
        return {
            "error": f"Required tool '{name}' was not found on PATH." if required else None,
            "installed": False,
            "name": name,
            "path": None,
            "required": required,
            "status": "error" if required else "missing",
            "version": None,
        }

    version_line, version_error = _run_tool_version(
        executable, version_args, timeout_seconds
    )
    if version_error is not None:
        return {
            "error": version_error,
            "installed": True,
            "name": name,
            "path": executable,
            "required": required,
            "status": "warning",
            "version": None,
        }

    return {
        "error": None,
        "installed": True,
        "name": name,
        "path": executable,
        "required": required,
        "status": "ok",
        "version": version_line,
    }


def detect_developer_tools(
    tool_specs: Sequence[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Detect configured developer tools without failing on missing optional ones."""
    specs = DEFAULT_TOOL_SPECS if tool_specs is None else tool_specs
    results = [
        detect_tool(
            str(spec["name"]),
            required=bool(spec.get("required", False)),
            version_args=tuple(spec.get("version_args", ("--version",))),
        )
        for spec in specs
    ]
    return sorted(results, key=lambda item: (not item["required"], item["name"]))


def _check_single_module(module_name: str, *, required: bool) -> dict[str, Any]:
    """Safely inspect a single Python module/package without importing it."""
    if not isinstance(module_name, str) or not module_name.strip():
        return {
            "error": "Module name is empty or invalid.",
            "installed": False,
            "name": str(module_name),
            "required": required,
            "status": "error" if required else "warning",
            "version": None,
        }

    cleaned = module_name.strip()
    if any(part == "" for part in cleaned.split(".")) or "\x00" in cleaned:
        return {
            "error": f"Malformed module name '{cleaned}'.",
            "installed": False,
            "name": cleaned,
            "required": required,
            "status": "error" if required else "warning",
            "version": None,
        }

    try:
        spec = importlib.util.find_spec(cleaned)
    except (ImportError, ValueError, ModuleNotFoundError) as exc:
        return {
            "error": f"Invalid or unloadable module '{cleaned}': {exc}",
            "installed": False,
            "name": cleaned,
            "required": required,
            "status": "error" if required else "warning",
            "version": None,
        }

    if spec is None:
        return {
            "error": f"Required module '{cleaned}' is not installed." if required else None,
            "installed": False,
            "name": cleaned,
            "required": required,
            "status": "error" if required else "missing",
            "version": None,
        }

    version: str | None = None
    try:
        version = importlib.metadata.version(cleaned)
    except (importlib.metadata.PackageNotFoundError, ValueError):
        version = None

    return {
        "error": None,
        "installed": True,
        "name": cleaned,
        "required": required,
        "status": "ok",
        "version": version,
    }


def check_dependencies(
    required_modules: Sequence[str] | None = None,
    optional_modules: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Check required and optional Python module dependencies."""
    req_list = DEFAULT_REQUIRED_MODULES if required_modules is None else required_modules
    opt_list = DEFAULT_OPTIONAL_MODULES if optional_modules is None else optional_modules

    items: list[dict[str, Any]] = []
    for name in sorted(set(req_list)):
        items.append(_check_single_module(name, required=True))
    req_set = set(req_list)
    for name in sorted(set(opt_list)):
        if name not in req_set:
            items.append(_check_single_module(name, required=False))

    has_error = any(item["status"] == "error" for item in items)
    has_warning = any(item["status"] == "warning" for item in items)
    status = "error" if has_error else ("warning" if has_warning else "ok")

    return {
        "modules": items,
        "status": status,
    }


def _default_config_paths() -> list[str]:
    """Return default cross-platform configuration paths to verify."""
    home = Path.home()
    return [
        str(home),
        str(home / ".gitconfig"),
        os.getcwd(),
    ]


def validate_config_path(raw_path: Any) -> dict[str, Any]:
    """Validate syntax, existence, type, and readability of a configuration path."""
    path_str, syntax_error = _validate_path_syntax(raw_path)
    if syntax_error is not None or path_str is None:
        return {
            "error": syntax_error,
            "exists": False,
            "kind": None,
            "path": "" if raw_path is None else str(raw_path),
            "readable": False,
            "resolved_path": None,
            "status": "error",
        }

    try:
        expanded = Path(path_str).expanduser()
        resolved = str(expanded.resolve(strict=False))
    except (OSError, ValueError, RuntimeError) as exc:
        return {
            "error": f"Malformed or unresolvable path: {exc}",
            "exists": False,
            "kind": None,
            "path": path_str,
            "readable": False,
            "resolved_path": None,
            "status": "error",
        }

    try:
        exists = expanded.exists()
    except OSError as exc:
        return {
            "error": f"Unable to access path: {exc}",
            "exists": False,
            "kind": None,
            "path": path_str,
            "readable": False,
            "resolved_path": resolved,
            "status": "error",
        }

    if not exists:
        return {
            "error": None,
            "exists": False,
            "kind": None,
            "path": path_str,
            "readable": False,
            "resolved_path": resolved,
            "status": "missing",
        }

    try:
        if expanded.is_file():
            kind = "file"
        elif expanded.is_dir():
            kind = "directory"
        else:
            kind = "other"
        readable = os.access(expanded, os.R_OK)
    except OSError as exc:
        return {
            "error": f"Unable to inspect path permissions: {exc}",
            "exists": True,
            "kind": None,
            "path": path_str,
            "readable": False,
            "resolved_path": resolved,
            "status": "error",
        }

    if not readable:
        return {
            "error": "Path exists but is not readable.",
            "exists": True,
            "kind": kind,
            "path": path_str,
            "readable": False,
            "resolved_path": resolved,
            "status": "warning",
        }

    return {
        "error": None,
        "exists": True,
        "kind": kind,
        "path": path_str,
        "readable": True,
        "resolved_path": resolved,
        "status": "ok",
    }


def validate_config_paths(paths: Sequence[str] | None = None) -> list[dict[str, Any]]:
    """Validate default and/or caller-supplied configuration paths."""
    if paths is None:
        targets = _default_config_paths()
    else:
        targets = list(paths)
    return [validate_config_path(p) for p in targets]


def _build_summary(
    python_info: Mapping[str, Any],
    disk_info: Mapping[str, Any],
    env_info: Mapping[str, Any],
    tools: Sequence[Mapping[str, Any]],
    dependencies: Mapping[str, Any],
    config_paths: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Aggregate section statuses into a deterministic summary and issue list."""
    issues: list[dict[str, str]] = []
    checks_passed = 0

    # Python
    if python_info["status"] == "ok":
        checks_passed += 1
    else:
        issues.append(
            {
                "category": "python",
                "message": (
                    f"Python {python_info['version']} is below the minimum supported "
                    f"version {python_info['min_required']}."
                ),
                "severity": "error",
            }
        )

    # Disk
    if disk_info["status"] == "ok":
        checks_passed += 1
    elif disk_info["status"] == "warning":
        issues.append(
            {
                "category": "disk",
                "message": disk_info.get("error") or "Disk space warning.",
                "severity": "warning",
            }
        )
    else:
        issues.append(
            {
                "category": "disk",
                "message": disk_info.get("error") or "Disk space check failed.",
                "severity": "error",
            }
        )

    # Environment
    if env_info["status"] == "ok":
        checks_passed += 1
    else:
        issues.extend(env_info.get("issues", []))

    # Tools
    for tool in tools:
        if tool["status"] == "ok":
            checks_passed += 1
        elif tool["status"] == "warning":
            issues.append(
                {
                    "category": "tool",
                    "message": f"Tool '{tool['name']}' reported an issue: {tool['error']}",
                    "severity": "warning",
                }
            )
        elif tool["status"] == "error":
            issues.append(
                {
                    "category": "tool",
                    "message": tool.get("error") or f"Required tool '{tool['name']}' is missing.",
                    "severity": "error",
                }
            )

    # Dependencies
    for mod in dependencies.get("modules", []):
        if mod["status"] == "ok":
            checks_passed += 1
        elif mod["status"] == "warning":
            issues.append(
                {
                    "category": "dependency",
                    "message": mod.get("error") or f"Dependency warning for '{mod['name']}'.",
                    "severity": "warning",
                }
            )
        elif mod["status"] == "error":
            issues.append(
                {
                    "category": "dependency",
                    "message": mod.get("error") or f"Required dependency '{mod['name']}' is missing.",
                    "severity": "error",
                }
            )

    # Configuration paths
    for cfg in config_paths:
        if cfg["status"] == "ok":
            checks_passed += 1
        elif cfg["status"] == "warning":
            issues.append(
                {
                    "category": "config",
                    "message": f"Configuration path '{cfg['path']}': {cfg['error']}",
                    "severity": "warning",
                }
            )
        elif cfg["status"] == "error":
            issues.append(
                {
                    "category": "config",
                    "message": f"Malformed configuration path '{cfg['path']}': {cfg['error']}",
                    "severity": "error",
                }
            )

    sorted_issues = sorted(
        issues,
        key=lambda item: (
            0 if item["severity"] == "error" else 1,
            item["category"],
            item["message"],
        ),
    )
    error_count = sum(1 for item in sorted_issues if item["severity"] == "error")
    warning_count = sum(1 for item in sorted_issues if item["severity"] == "warning")

    if error_count > 0:
        overall_status = "error"
    elif warning_count > 0:
        overall_status = "warning"
    else:
        overall_status = "healthy"

    return {
        "checks_passed": checks_passed,
        "error_count": error_count,
        "issues": sorted_issues,
        "overall_status": overall_status,
        "warning_count": warning_count,
    }


def collect_system_diagnostics(
    *,
    disk_path: str | os.PathLike[str] | None = None,
    config_paths: Sequence[str] | None = None,
    required_modules: Sequence[str] | None = None,
    optional_modules: Sequence[str] | None = None,
    tool_specs: Sequence[Mapping[str, Any]] | None = None,
    extra_env_vars: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    min_python_version: tuple[int, int] = MIN_PYTHON_VERSION,
) -> dict[str, Any]:
    """Run all diagnostic checks and return a structured health report dict."""
    os_info = get_os_info()
    python_info = detect_python_info(min_version=min_python_version)
    disk_info = check_disk_space(path=disk_path)
    env_info = inspect_environment_variables(extra_vars=extra_env_vars, env=env)
    tools = detect_developer_tools(tool_specs=tool_specs)
    dependencies = check_dependencies(
        required_modules=required_modules,
        optional_modules=optional_modules,
    )
    validated_configs = validate_config_paths(paths=config_paths)

    summary = _build_summary(
        python_info=python_info,
        disk_info=disk_info,
        env_info=env_info,
        tools=tools,
        dependencies=dependencies,
        config_paths=validated_configs,
    )

    return {
        "config_paths": validated_configs,
        "dependencies": dependencies,
        "disk": disk_info,
        "environment": env_info,
        "generated_at": _format_timestamp(),
        "os": os_info,
        "python": python_info,
        "schema_version": SCHEMA_VERSION,
        "summary": summary,
        "tools": tools,
    }
