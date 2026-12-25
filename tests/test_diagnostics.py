"""Unit tests for the Packaged CLI Diagnostics Tool."""

from __future__ import annotations

from collections import namedtuple
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from diagnostics import (
    EXIT_ERROR,
    EXIT_IO_ERROR,
    EXIT_OK,
    collect_system_diagnostics,
    determine_exit_code,
    format_human_report,
    format_json_report,
    main,
    write_report,
)
from diagnostics.system_info import (
    check_dependencies,
    check_disk_space,
    detect_developer_tools,
    detect_python_info,
    detect_tool,
    inspect_environment_variables,
    validate_config_path,
)

DiskUsage = namedtuple("DiskUsage", ["total", "used", "free"])


class TestDiagnosticsSuccess(unittest.TestCase):
    """Tests for successful diagnostic collection and report generation."""

    def test_collect_healthy_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config_file = Path(tmpdir) / "settings.ini"
            config_file.write_text("[app]\nmode=dev\n", encoding="utf-8")

            env = {
                "PATH": tmpdir,
                "HOME": tmpdir,
                "USERPROFILE": tmpdir,
            }
            tool_specs = [
                {"name": "python", "required": True, "version_args": ("--version",)},
                {"name": "definitely_missing_optional_tool_xyz", "required": False},
            ]

            with mock.patch(
                "diagnostics.system_info.shutil.disk_usage",
                return_value=DiskUsage(total=100 * 1024**3, used=20 * 1024**3, free=80 * 1024**3),
            ):
                report = collect_system_diagnostics(
                    disk_path=tmpdir,
                    config_paths=[str(config_file)],
                    required_modules=["json", "pathlib"],
                    optional_modules=["nonexistent_optional_pkg_xyz"],
                    tool_specs=tool_specs,
                    env=env,
                )

            self.assertEqual(report["summary"]["overall_status"], "healthy")
            self.assertEqual(report["summary"]["error_count"], 0)
            self.assertEqual(report["summary"]["warning_count"], 0)
            self.assertEqual(determine_exit_code(report), EXIT_OK)
            self.assertEqual(report["schema_version"], "1.0.0")
            self.assertTrue(report["generated_at"].endswith("Z"))

            for key in (
                "config_paths",
                "dependencies",
                "disk",
                "environment",
                "generated_at",
                "os",
                "python",
                "schema_version",
                "summary",
                "tools",
            ):
                self.assertIn(key, report)

    def test_python_version_requirement_check(self) -> None:
        ok_info = detect_python_info(min_version=(3, 9))
        self.assertEqual(ok_info["status"], "ok")
        self.assertTrue(ok_info["meets_requirement"])

        fail_info = detect_python_info(min_version=(99, 0))
        self.assertEqual(fail_info["status"], "error")
        self.assertFalse(fail_info["meets_requirement"])


class TestDiskSpace(unittest.TestCase):
    """Tests for disk space inspection and error handling."""

    def test_disk_space_thresholds(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch(
                "diagnostics.system_info.shutil.disk_usage",
                return_value=DiskUsage(total=50 * 1024**3, used=47 * 1024**3, free=3 * 1024**3),
            ):
                warn_result = check_disk_space(tmpdir, warning_gb=5.0, critical_gb=1.0)
            self.assertEqual(warn_result["status"], "warning")
            self.assertEqual(warn_result["free_gb"], 3.0)

            with mock.patch(
                "diagnostics.system_info.shutil.disk_usage",
                return_value=DiskUsage(total=50 * 1024**3, used=49.5 * 1024**3, free=int(0.5 * 1024**3)),
            ):
                err_result = check_disk_space(tmpdir, warning_gb=5.0, critical_gb=1.0)
            self.assertEqual(err_result["status"], "error")

    def test_disk_space_zero_total(self) -> None:
        with mock.patch(
            "diagnostics.system_info.shutil.disk_usage",
            return_value=DiskUsage(total=0, used=0, free=0),
        ):
            result = check_disk_space(".")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["used_percent"], 0.0)
        self.assertIsNotNone(result["error"])

    def test_disk_space_inaccessible_os_error(self) -> None:
        with mock.patch(
            "diagnostics.system_info.shutil.disk_usage",
            side_effect=PermissionError("Access denied"),
        ):
            result = check_disk_space("C:\\restricted" if os.name == "nt" else "/restricted")
        self.assertEqual(result["status"], "error")
        self.assertIsNone(result["total_bytes"])
        self.assertIn("Access denied", result["error"])

    def test_disk_space_malformed_path(self) -> None:
        for bad_path in ("", "   ", "bad\x00path"):
            result = check_disk_space(bad_path)
            self.assertEqual(result["status"], "error")
            self.assertIsNotNone(result["error"])


class TestDependencies(unittest.TestCase):
    """Tests for dependency checks including missing and malformed modules."""

    def test_missing_required_dependency_fails(self) -> None:
        result = check_dependencies(
            required_modules=["json", "definitely_missing_required_mod_987"],
            optional_modules=[],
        )
        self.assertEqual(result["status"], "error")
        by_name = {item["name"]: item for item in result["modules"]}
        self.assertEqual(by_name["json"]["status"], "ok")
        self.assertEqual(by_name["definitely_missing_required_mod_987"]["status"], "error")
        self.assertFalse(by_name["definitely_missing_required_mod_987"]["installed"])

    def test_missing_optional_dependency_does_not_fail(self) -> None:
        result = check_dependencies(
            required_modules=["json"],
            optional_modules=["definitely_missing_optional_mod_987"],
        )
        self.assertEqual(result["status"], "ok")
        by_name = {item["name"]: item for item in result["modules"]}
        self.assertEqual(by_name["definitely_missing_optional_mod_987"]["status"], "missing")

    def test_malformed_module_name_handled_gracefully(self) -> None:
        result = check_dependencies(
            required_modules=["bad..module", ""],
            optional_modules=["opt\x00mod"],
        )
        self.assertEqual(result["status"], "error")
        by_name = {item["name"]: item for item in result["modules"]}
        self.assertEqual(by_name["bad..module"]["status"], "error")
        self.assertEqual(by_name[""]["status"], "error")
        self.assertEqual(by_name["opt\x00mod"]["status"], "warning")


class TestConfigPaths(unittest.TestCase):
    """Tests for configuration path validation."""

    def test_valid_file_and_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = Path(tmpdir) / "config.toml"
            cfg.write_text("key = 'value'\n", encoding="utf-8")

            dir_result = validate_config_path(tmpdir)
            self.assertEqual(dir_result["status"], "ok")
            self.assertEqual(dir_result["kind"], "directory")
            self.assertTrue(dir_result["readable"])

            file_result = validate_config_path(str(cfg))
            self.assertEqual(file_result["status"], "ok")
            self.assertEqual(file_result["kind"], "file")
            self.assertTrue(file_result["readable"])

    def test_missing_config_path_is_reported_without_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = Path(tmpdir) / "does_not_exist.cfg"
            result = validate_config_path(str(missing))
            self.assertEqual(result["status"], "missing")
            self.assertFalse(result["exists"])

    def test_malformed_config_paths(self) -> None:
        bad_paths: list[object] = ["", "   ", "foo\x00bar", "bad\nline", None, 12345]
        if os.name == "nt":
            bad_paths.append("C:\\invalid<name>\\file.cfg")

        for bad in bad_paths:
            result = validate_config_path(bad)
            self.assertEqual(result["status"], "error", f"Expected error for {bad!r}")
            self.assertIsNotNone(result["error"])

    def test_unreadable_config_path_warns(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = Path(tmpdir) / "secret.cfg"
            cfg.write_text("x", encoding="utf-8")
            with mock.patch("diagnostics.system_info.os.access", return_value=False):
                result = validate_config_path(str(cfg))
            self.assertEqual(result["status"], "warning")
            self.assertFalse(result["readable"])

    def test_malformed_config_path_triggers_error_exit_code(self) -> None:
        report = collect_system_diagnostics(
            config_paths=["bad\x00config"],
            required_modules=["json"],
            optional_modules=[],
            tool_specs=[{"name": "python", "required": True}],
        )
        self.assertEqual(report["summary"]["overall_status"], "error")
        self.assertEqual(determine_exit_code(report), EXIT_ERROR)


class TestEnvironmentAndTools(unittest.TestCase):
    """Tests for environment inspection and developer tool detection."""

    def test_missing_required_env_var_and_secret_redaction(self) -> None:
        result = inspect_environment_variables(
            extra_vars=["MY_API_TOKEN"],
            env={"MY_API_TOKEN": "super-secret-value"},
        )
        self.assertEqual(result["status"], "error")
        by_name = {var["name"]: var for var in result["variables"]}
        self.assertEqual(by_name["PATH"]["status"], "error")
        self.assertEqual(by_name["MY_API_TOKEN"]["value"], "<redacted>")

    def test_invalid_virtualenv_and_missing_path_entry_warn(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_dir = str(Path(tmpdir) / "ghost_dir")
            env = {
                "PATH": os.pathsep.join([tmpdir, missing_dir]),
                "HOME": tmpdir,
                "USERPROFILE": tmpdir,
                "VIRTUAL_ENV": missing_dir,
            }
            result = inspect_environment_variables(env=env)
            self.assertEqual(result["status"], "warning")
            by_name = {var["name"]: var for var in result["variables"]}
            self.assertEqual(by_name["PATH"]["path_summary"]["missing_count"], 1)
            self.assertEqual(by_name["VIRTUAL_ENV"]["status"], "warning")

    def test_optional_missing_tool_never_crashes(self) -> None:
        with mock.patch("diagnostics.system_info.shutil.which", return_value=None):
            result = detect_tool("docker", required=False)
        self.assertFalse(result["installed"])
        self.assertEqual(result["status"], "missing")
        self.assertIsNone(result["error"])

    def test_required_missing_tool_reports_error(self) -> None:
        with mock.patch("diagnostics.system_info.shutil.which", return_value=None):
            result = detect_tool("git", required=True)
        self.assertFalse(result["installed"])
        self.assertEqual(result["status"], "error")
        self.assertIsNotNone(result["error"])

    def test_tool_version_timeout_returns_warning(self) -> None:
        with mock.patch("diagnostics.system_info.shutil.which", return_value="/usr/bin/fake"), \
             mock.patch(
                 "diagnostics.system_info.subprocess.run",
                 side_effect=subprocess.TimeoutExpired(cmd=["fake", "--version"], timeout=5.0),
             ):
            result = detect_tool("fake", required=False)
        self.assertTrue(result["installed"])
        self.assertEqual(result["status"], "warning")
        self.assertIn("Timed out", result["error"])

    def test_detect_developer_tools_sorted_deterministically(self) -> None:
        with mock.patch("diagnostics.system_info.shutil.which", return_value=None):
            results = detect_developer_tools(
                [
                    {"name": "zlib_tool", "required": False},
                    {"name": "alpha_tool", "required": False},
                    {"name": "git", "required": True},
                ]
            )
        self.assertEqual([item["name"] for item in results], ["git", "alpha_tool", "zlib_tool"])


class TestReportingAndCLI(unittest.TestCase):
    """Tests for JSON/human report formatting, file writing, and CLI execution."""

    def test_json_report_is_valid_and_sorted(self) -> None:
        report = {
            "z_key": 1,
            "a_key": 2,
            "summary": {
                "overall_status": "healthy",
                "checks_passed": 1,
                "warning_count": 0,
                "error_count": 0,
                "issues": [],
            },
        }
        rendered = format_json_report(report)
        parsed = json.loads(rendered)
        self.assertEqual(parsed, report)
        self.assertEqual(list(parsed.keys()), ["a_key", "summary", "z_key"])

    def test_human_report_contains_expected_sections(self) -> None:
        report = collect_system_diagnostics(
            required_modules=["json"],
            optional_modules=[],
            tool_specs=[{"name": "python", "required": True}],
        )
        text = format_human_report(report)
        for heading in (
            "CLI Diagnostics Report",
            "Operating System",
            "Python Environment",
            "Disk Space",
            "Developer Tools",
            "Python Dependencies",
            "Environment Variables",
            "Configuration Paths",
            "Issues Summary",
        ):
            self.assertIn(heading, text)

    def test_write_report_creates_parent_directories_and_rejects_bad_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            nested = Path(tmpdir) / "nested" / "dir" / "report.json"
            saved = write_report('{"ok": true}\n', nested)
            self.assertTrue(saved.is_file())
            self.assertEqual(saved.read_text(encoding="utf-8"), '{"ok": true}\n')

            with self.assertRaises(IsADirectoryError):
                write_report("data", tmpdir)

            with self.assertRaises(ValueError):
                write_report("data", "   ")

            with self.assertRaises(ValueError):
                write_report("data", "bad\x00.json")

    def test_cli_json_and_output_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = Path(tmpdir) / "report.json"
            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()

            with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
                code = main(["--json", "--output", str(out_file), "--disk-path", tmpdir])

            self.assertIn(code, (EXIT_OK, EXIT_ERROR))
            parsed_stdout = json.loads(stdout_buf.getvalue())
            parsed_file = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(parsed_stdout, parsed_file)
            self.assertIn("Report saved to", stderr_buf.getvalue())

    def test_cli_human_output_flag_writes_json_for_json_extension(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = Path(tmpdir) / "out.json"
            stdout_buf = io.StringIO()
            with redirect_stdout(stdout_buf):
                main(["--output", str(out_file), "--disk-path", tmpdir])

            self.assertIn("CLI Diagnostics Report", stdout_buf.getvalue())
            parsed_file = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertIn("summary", parsed_file)

    def test_cli_returns_error_on_missing_check_module(self) -> None:
        stdout_buf = io.StringIO()
        with redirect_stdout(stdout_buf):
            code = main(["--json", "--check-module", "nonexistent_required_dep_42"])
        self.assertEqual(code, EXIT_ERROR)
        parsed = json.loads(stdout_buf.getvalue())
        self.assertEqual(parsed["summary"]["overall_status"], "error")

    def test_cli_returns_io_error_for_directory_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()
            with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
                code = main(["--output", tmpdir])
            self.assertEqual(code, EXIT_IO_ERROR)
            self.assertIn("Error writing report", stderr_buf.getvalue())

    def test_cli_version_flag(self) -> None:
        stdout_buf = io.StringIO()
        with redirect_stdout(stdout_buf):
            code = main(["--version"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("diagnostics", stdout_buf.getvalue())

    def test_cli_strict_mode_fails_on_warning(self) -> None:
        fake_report = {
            "summary": {
                "overall_status": "warning",
                "checks_passed": 1,
                "warning_count": 1,
                "error_count": 0,
                "issues": [{"category": "environment", "message": "warn", "severity": "warning"}],
            },
            "os": {},
            "python": {},
            "disk": {},
            "environment": {"variables": []},
            "tools": [],
            "dependencies": {"modules": []},
            "config_paths": [],
        }
        self.assertEqual(determine_exit_code(fake_report, strict=False), EXIT_OK)
        self.assertEqual(determine_exit_code(fake_report, strict=True), EXIT_ERROR)

    def test_cli_subprocess_execution(self) -> None:
        completed = subprocess.run(
            [sys.executable, "-m", "diagnostics.main", "--json"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertIn(completed.returncode, (EXIT_OK, EXIT_ERROR))
        parsed = json.loads(completed.stdout)
        self.assertIn("summary", parsed)
        self.assertIn("tools", parsed)
        self.assertIn("python", parsed)


if __name__ == "__main__":
    unittest.main()
