"""Desktop app launcher for MedControl AI — starts server if needed and opens app window."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
APP_URL = "http://127.0.0.1:8080"
HEALTH_URL = f"{APP_URL}/api/health"


def is_server_running() -> bool:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=1.2) as resp:
            return resp.status == 200
    except Exception:
        return False


def start_backend_server() -> None:
    py_exe = Path(sys.executable)
    pyw_exe = py_exe.with_name("pythonw.exe")
    executable = str(pyw_exe if pyw_exe.exists() else py_exe)

    log_path = APP_DIR / "server.log"
    log_file = open(log_path, "a", encoding="utf-8")

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(
        [executable, "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", "8080"],
        cwd=str(APP_DIR),
        stdout=log_file,
        stderr=log_file,
        creationflags=creation_flags,
        close_fds=True,
    )


def find_app_mode_browser() -> str | None:
    candidates = [
        shutil.which("msedge"),
        shutil.which("chrome"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    for path in candidates:
        if path and Path(path).exists():
            return str(path)
    return None


def open_app_window() -> None:
    browser = find_app_mode_browser()
    if browser:
        subprocess.Popen([browser, f"--app={APP_URL}"], close_fds=True)
    else:
        webbrowser.open(APP_URL)


def main() -> None:
    try:
        if not is_server_running():
            start_backend_server()
            deadline = time.time() + 10.0
            while time.time() < deadline:
                if is_server_running():
                    break
                time.sleep(0.25)

        if not is_server_running():
            raise RuntimeError(
                "Could not start the local MedControl AI server on port 8080. "
                f"Check {APP_DIR / 'server.log'} for details."
            )

        open_app_window()
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(
            0,
            f"Unable to launch MedControl Doctor Assistant:\n\n{exc}",
            "MedControl AI Launcher",
            0x10,
        )


if __name__ == "__main__":
    main()
