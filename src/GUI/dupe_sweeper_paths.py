import sys
import tkinter as tk
import xml.etree.ElementTree as ET
from pathlib import Path
from tkinter import font as tkfont

def _app_base_dir() -> Path:
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent

def _resource_path(name: str) -> Path:
    """File incorporato da PyInstaller (o accanto allo script se non compilato)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base / name
