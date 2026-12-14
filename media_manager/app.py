"""Application entry point."""

import shutil
import subprocess
import sys
import tkinter as tk

from media_manager import APP_NAME


def _check_tk_version():
    """macOS's built-in Python ships an old Tk (8.5) that renders blank windows
    on modern macOS instead of erroring. Catch that early with a clear message."""
    if tk.TkVersion >= 8.6:
        return
    message = (
        f"{APP_NAME} needs Tk 8.6 or newer to display its window, but this "
        f"Python is using Tk {tk.TkVersion}.\n\n"
        "This usually happens with macOS's built-in Python. Install a Python "
        "with a modern Tk (brew install python-tk) and run the app with it, "
        "or use the packaged Media Manager.app."
    )
    print(message, file=sys.stderr)
    if sys.platform == "darwin" and shutil.which("osascript"):
        safe_msg = message.replace('"', '\\"')
        subprocess.run(["osascript", "-e",
                        f'display alert "Outdated Tk version" message "{safe_msg}"'])
    sys.exit(1)


def main():
    _check_tk_version()

    # Imported after the Tk check so an old Tk fails with a helpful message.
    import customtkinter as ctk

    from media_manager.ui.main_window import MainWindow

    ctk.set_appearance_mode("system")
    ctk.set_default_color_theme("blue")
    MainWindow().mainloop()


if __name__ == "__main__":
    main()
