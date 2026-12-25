# Packaged CLI Diagnostics Tool

An installable Python command-line application that inspects a computer's developer environment and produces deterministic, machine- and human-readable diagnostic health reports.

Built exclusively with the **Python standard library** (zero third-party runtime dependencies) and designed to run on **Windows, Linux, and macOS**.

## Features

- **Python environment check**: Detects Python version, implementation, architecture, executable path, active virtual environment status, and minimum version compliance (`>= 3.9`).
- **Operating system metadata**: Collects platform, architecture, hostname, and CPU count.
- **Disk space inspection**: Measures total, used, and free space (with warning/error thresholds) and handles inaccessible or malformed paths safely.
- **Developer tool detection**: Checks required tools (`python`, `git`) and optional tools (`pip`, `node`, `npm`, `docker`, `curl`, `ssh`) without crashing when optional tools are missing.
- **Dependency verification**: Inspects required and optional Python modules using `importlib.util.find_spec` and reports installed package versions when available.
- **Environment variable inspection**: Validates OS-appropriate required variables, detects missing `PATH` entries and invalid `VIRTUAL_ENV`/`CONDA_PREFIX` directories, and redacts sensitive keys.
- **Configuration path validation**: Validates syntax, existence, type, and readability of default or user-supplied paths, handling malformed paths cleanly.
- **Deterministic reports & meaningful exit codes**: Supports human-readable terminal output, sorted JSON output, file export, and `--strict` mode for CI pipelines.

## Project Structure

```text
cli-diagnostics-tool/
├── .gitignore
├── pyproject.toml
├── README.md
├── samples/
│   └── sample_report.json
├── src/
│   └── diagnostics/
│       ├── __init__.py
│       ├── main.py
│       ├── report.py
│       └── system_info.py
└── tests/
    └── test_diagnostics.py
```

### Architecture

- `src/diagnostics/system_info.py`: Pure standard-library diagnostic collectors (`get_os_info`, `detect_python_info`, `check_disk_space`, `inspect_environment_variables`, `detect_developer_tools`, `check_dependencies`, `validate_config_paths`, and `collect_system_diagnostics`). Every collector isolates OS/subprocess/path errors and returns JSON-serializable dictionaries.
- `src/diagnostics/report.py`: Formatting and I/O layer (`format_human_report`, `format_json_report`, `write_report`, and `determine_exit_code`). JSON output uses `sort_keys=True` for deterministic serialization.
- `src/diagnostics/main.py`: Argument parsing via `argparse`, CLI orchestration, output handling, and exit code return (`diagnostics` console entry point).
- `src/diagnostics/__init__.py`: Public package exports and package version metadata.
- `tests/test_diagnostics.py`: Comprehensive `unittest` suite covering normal runs, error handling, edge cases, report generation, and end-to-end CLI execution.
- `samples/sample_report.json`: Anonymized example JSON report illustrating the output schema.

## Requirements

- Python 3.9 or higher
- Git (recommended; reported as a required developer tool)

## Installation

Clone the repository and install it in editable mode inside a virtual environment:

### Windows (PowerShell)

```powershell
git clone https://github.com/<your-username>/cli-diagnostics-tool.git
cd cli-diagnostics-tool
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

### Linux / macOS

```bash
git clone https://github.com/<your-username>/cli-diagnostics-tool.git
cd cli-diagnostics-tool
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

## Usage

After installation, the `diagnostics` command is available in your virtual environment.

```bash
# Human-readable diagnostic report
diagnostics

# Deterministic JSON report to stdout
diagnostics --json

# Save a JSON report to disk (and print the human-readable summary)
diagnostics --output report.json

# Print JSON to stdout AND save JSON to disk (confirmation written to stderr)
diagnostics --json --output report.json

# Inspect a specific disk path, validate extra config paths, and require extra modules
diagnostics --disk-path . --config-path ~/.gitconfig --check-module json

# Fail on warnings as well as errors (useful in CI)
diagnostics --strict

# Display version
diagnostics --version
```

You can also invoke the CLI directly as a module:

```bash
python -m diagnostics.main --json
```

### Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | Healthy (or warnings only when `--strict` is not enabled) |
| `1` | One or more errors detected (or warnings when `--strict` is enabled) |
| `2` | Invalid CLI arguments or failure writing the `--output` file |

## Sample Terminal Output

*(Values below are anonymized generic examples representing a typical Windows developer workstation.)*

### Human-Readable Report (`diagnostics`)

```text
================================================================
CLI Diagnostics Report
================================================================
Overall Status : [WARN] (passed: 20, warnings: 1, errors: 0)
Generated At   : 2026-12-25T16:40:00Z
Schema Version : 1.0.0

Operating System
----------------------------------------------------------------
  Platform     : Windows-11-10.0.22631-SP0
  Architecture : AMD64
  Hostname     : dev-workstation
  CPU Count    : 8

Python Environment
----------------------------------------------------------------
  [OK]      Python 3.12.10 (CPython, 64bit)
  Executable   : C:\Users\developer\projects\cli-diagnostics-tool\.venv\Scripts\python.exe
  Virtualenv   : yes
  Min Required : >= 3.9

Disk Space
----------------------------------------------------------------
  [OK]      C:\Users\developer\projects\cli-diagnostics-tool -> 320.00 GB free / 512.00 GB total (37.5% used)

Developer Tools
----------------------------------------------------------------
  [OK]      git        (required) : git version 2.47.0.windows.1
            Path: C:\Program Files\Git\cmd\git.exe
  [OK]      python     (required) : Python 3.12.10
            Path: C:\Users\developer\AppData\Local\Programs\Python\Python312\python.exe
  [OK]      curl       (optional) : curl 8.10.1 (Windows) libcurl/8.10.1 Schannel zlib/1.3.1 WinIDN
            Path: C:\Windows\System32\curl.exe
  [MISSING] docker     (optional) : not detected
  [OK]      node       (optional) : v22.12.0
            Path: C:\Program Files\nodejs\node.exe
  [OK]      npm        (optional) : 10.9.0
            Path: C:\Program Files\nodejs\npm.cmd
  [OK]      pip        (optional) : pip 25.0.1 from C:\Users\developer\AppData\Local\Programs\Python\Python312\Lib\site-packages\pip (python 3.12)
            Path: C:\Users\developer\AppData\Local\Programs\Python\Python312\Scripts\pip.exe
  [OK]      ssh        (optional) : OpenSSH_for_Windows_9.5p1, LibreSSL 3.8.2
            Path: C:\Windows\System32\OpenSSH\ssh.exe

Python Dependencies
----------------------------------------------------------------
  [OK]      argparse       (required)
  [OK]      json           (required)
  [OK]      pathlib        (required)
  [OK]      platform       (required)
  [OK]      shutil         (required)
  [OK]      subprocess     (required)
  [OK]      pip            (optional) (25.0.1)
  [MISSING] pytest         (optional)
  [MISSING] setuptools     (optional)
  [OK]      venv           (optional)

Environment Variables
----------------------------------------------------------------
  [OK]      COMSPEC        = C:\Windows\System32\cmd.exe
  [UNSET]   CONDA_PREFIX   = (not set)
  [UNSET]   EDITOR         = (not set)
  [WARN]    PATH           = 24 entries (22 valid)
  [UNSET]   PYTHONPATH     = (not set)
  [OK]      PYTHONUTF8     = 1
  [OK]      TEMP           = C:\Users\developer\AppData\Local\Temp
  [OK]      TMP            = C:\Users\developer\AppData\Local\Temp
  [OK]      USERPROFILE    = C:\Users\developer
  [UNSET]   VIRTUAL_ENV    = (not set)

Configuration Paths
----------------------------------------------------------------
  [OK]      C:\Users\developer (directory)
  [OK]      C:\Users\developer\.gitconfig (file)
  [OK]      C:\Users\developer\projects\cli-diagnostics-tool (directory)

Issues Summary
----------------------------------------------------------------
  [WARN]    [environment] PATH contains 2 missing or inaccessible entries.
================================================================
```

### JSON Report (`diagnostics --json --output samples/sample_report.json`)

See [`samples/sample_report.json`](samples/sample_report.json) for an anonymized, deterministic JSON report matching the schema generated at runtime.

## Testing

Run the full unit test suite with Python's built-in `unittest` runner:

```bash
python -m unittest discover -s tests -v
```

Latest verified test result:

```text
Ran 30 tests in 8.056s

OK
```

## License

MIT
