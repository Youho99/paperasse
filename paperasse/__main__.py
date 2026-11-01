"""Launcher: `python -m paperasse` starts the app in the browser."""
import os
import sys
import threading
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent


def _enable_windows_ansi() -> None:
    """Let the classic Windows console render colors instead of printing raw codes like '←[0m'."""
    if os.name != "nt":
        return
    import ctypes

    kernel32 = ctypes.windll.kernel32
    for std_handle in (-11, -12):  # stdout, stderr
        handle = kernel32.GetStdHandle(std_handle)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING


def _preload() -> None:
    """Import the heavy libraries while the server starts and the browser opens, so neither the first page
    nor the first PDF waits for them. Same process as the app: later imports are instant."""
    import pandas  # noqa: F401
    import altair  # noqa: F401  # dashboard charts

    from paperasse import render  # noqa: F401  # reportlab, factur-x, lxml


def main() -> None:
    _enable_windows_ansi()
    os.chdir(REPO_DIR)  # so .streamlit/config.toml is picked up
    threading.Thread(target=_preload, daemon=True).start()
    from streamlit.web import cli

    sys.argv = ["streamlit", "run", str(REPO_DIR / "app.py"), *sys.argv[1:]]
    sys.exit(cli.main())


if __name__ == "__main__":
    main()
