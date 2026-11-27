import sys
import tkinter as tk
from pathlib import Path


def _app_base_dir() -> Path:
    """
    Function that finds the folder of the application.

    @note When the program is frozen (e.g. by PyInstaller) it is the folder of the executable, otherwise it is the
    folder of this script.

    :return: the path of the folder of the application.
    """


    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent

def _resource_path(name: str) -> Path:
    """
    Function that builds the path of a resource file bundled with the application.

    The file is the one embedded by PyInstaller or, if the program is not compiled, the one next to the script.

    :param name: the name of the resource file.
    :return: the path of the resource file.
    """


    # The folder of the resources: the PyInstaller data folder if present, otherwise the folder of this script.
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))

    return base / name
