#!/usr/bin/env python3
"""Install, remove or inspect the macOS login agent that runs Autonomedia.

    just install-agent     # write the LaunchAgent and start it now
    just uninstall-agent   # stop it and remove the LaunchAgent
    just agent-status      # what launchd reports for it

The agent runs ``uv run --project <repo> autonomedia`` at login, restarts it
only after a crash (a clean exit, such as a refused second instance, stays
down), and writes its output under ``storage/logs/``. Standard library only.
"""

from __future__ import annotations

import argparse
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

LABEL = "com.autonomedia.runtime"
REPO_ROOT = Path(__file__).resolve().parents[1]
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def build_plist(repo: Path, uv: Path) -> dict[str, Any]:
    """The LaunchAgent definition; pure, so it is testable without launchd."""
    logs = repo / "storage" / "logs"
    # launchd starts with a bare PATH; uv and the browsers it launches need
    # the directory uv lives in plus the usual system locations.
    path = os.pathsep.join(
        dict.fromkeys(
            [str(uv.parent), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]
        )
    )
    return {
        "Label": LABEL,
        "ProgramArguments": [str(uv), "run", "--project", str(repo), "autonomedia"],
        "WorkingDirectory": str(repo),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 30,
        # Longer than the app's 60 s shutdown grace for a tick in progress.
        "ExitTimeOut": 90,
        "ProcessType": "Interactive",
        "StandardOutPath": str(logs / "launchd.out.log"),
        "StandardErrorPath": str(logs / "launchd.err.log"),
        "EnvironmentVariables": {
            "PATH": path,
            "AUTONOMEDIA_LAUNCHED_BY": "launchd",
            "PYTHONUNBUFFERED": "1",
        },
    }


def stable_uv(found: Path, shims: Path) -> Path:
    """Prefer a path that survives tool upgrades.

    mise installs uv under a versioned directory (``.../installs/uv/0.13.10/``)
    that an upgrade deletes; its shim keeps working, so the agent uses that.
    """
    shim = shims / "uv"
    if "/installs/" in str(found) and shim.exists():
        return shim
    return found


def _domain() -> str:
    return f"gui/{os.getuid()}"


def _launchctl(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["launchctl", *args], check=check, capture_output=True, text=True
    )


def install() -> int:
    uv = shutil.which("uv")
    if uv is None:
        print("uv not found on PATH; install uv first.", file=sys.stderr)
        return 1
    shims = Path.home() / ".local" / "share" / "mise" / "shims"
    plist = build_plist(REPO_ROOT, stable_uv(Path(uv), shims))
    Path(plist["StandardOutPath"]).parent.mkdir(parents=True, exist_ok=True)
    PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Replace a previous definition cleanly: bootout fails harmlessly if absent.
    _launchctl("bootout", f"{_domain()}/{LABEL}", check=False)
    with PLIST_PATH.open("wb") as handle:
        plistlib.dump(plist, handle)
    result = _launchctl("bootstrap", _domain(), str(PLIST_PATH), check=False)
    if result.returncode != 0:
        print(f"launchctl bootstrap failed: {result.stderr.strip()}", file=sys.stderr)
        return 1
    print(f"Installed {PLIST_PATH}")
    print("Autonomedia now starts at login. Logs: storage/logs/launchd.*.log")
    return 0


def uninstall() -> int:
    _launchctl("bootout", f"{_domain()}/{LABEL}", check=False)
    if PLIST_PATH.exists():
        PLIST_PATH.unlink()
        print(f"Removed {PLIST_PATH}")
    else:
        print("No login agent installed.")
    return 0


def status() -> int:
    if not PLIST_PATH.exists():
        print("No login agent installed.")
        return 1
    result = _launchctl("print", f"{_domain()}/{LABEL}", check=False)
    if result.returncode != 0:
        print(f"{PLIST_PATH} exists but launchd has not loaded it.")
        return 1
    keep = ("state =", "pid =", "last exit code", "runs =")
    for line in result.stdout.splitlines():
        if line.strip().startswith(keep):
            print(line.strip())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("install", "uninstall", "status"))
    args = parser.parse_args(argv)
    return {"install": install, "uninstall": uninstall, "status": status}[args.action]()


if __name__ == "__main__":
    sys.exit(main())
