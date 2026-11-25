import base64
import datetime
import gettext
import json
import locale
import math
import os
import queue
import re
import subprocess
import sys
import tarfile
import threading
import tkinter as tk
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter import font as tkfont


THEMES = {
    "light": {
        "bg": "#f3f4f6",
        "fg": "#111827",
        "muted": "#555555",
        "surface": "#ffffff",
        "surface_alt": "#f6f6f6",
        "border": "#d1d5db",
        "accent": "#2563eb",
        "accent_fg": "#ffffff",
        "select_bg": "#dbeafe",
        "select_fg": "#111827",
        "btn_bg": "#e5e7eb",
        "btn_active": "#d1d5db",
        "keep": "#1a7f37",
        "move": "#b42318",
        "skip": "#6b7280",
    },
    "dark": {
        "bg": "#1e1e1e",
        "fg": "#e5e7eb",
        "muted": "#9ca3af",
        "surface": "#252526",
        "surface_alt": "#2d2d30",
        "border": "#3f3f46",
        "accent": "#3b82f6",
        "accent_fg": "#ffffff",
        "select_bg": "#264f78",
        "select_fg": "#ffffff",
        "btn_bg": "#333337",
        "btn_active": "#3e3e42",
        "keep": "#4ade80",
        "move": "#f87171",
        "skip": "#9ca3af", 
    },
}

def detect_system_theme() -> str:
    if sys.platform.startswith("win"):
        try:
            import winreg
 
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                val, __ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return "light" if int(val) == 1 else "dark"
        except Exception:  # noqa: BLE001
            return "light"
    if sys.platform == "darwin":
        try:
            res = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            return "dark" if "dark" in res.stdout.lower() else "light"
        except Exception:  # noqa: BLE001
            return "light"
    try:
        res = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if "dark" in res.stdout.lower():
            return "dark"
    except Exception:  # noqa: BLE001
        pass
    return "light"

# Dimensione del testo: limiti e passo (in percentuale rispetto al valore di sistema)
FONT_SCALE_MIN = 70
FONT_SCALE_MAX = 200
FONT_SCALE_STEP = 10
# Font "nominati" di Tk: cambiandone la dimensione si aggiornano tutti i widget che li usano.
NAMED_FONTS = (
    "TkDefaultFont", "TkTextFont", "TkFixedFont", "TkMenuFont", "TkHeadingFont",
    "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont", "TkTooltipFont",
)
 
 
def clamp_font_scale(value) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = DEFAULT_SETTINGS["font_scale"]
    return max(FONT_SCALE_MIN, min(FONT_SCALE_MAX, value))
 
 
def scaled_font_size(base: int, pct: int) -> int:
    """Scala una dimensione Tk (positiva = punti, negativa = pixel) mantenendone il segno."""
    size = int(round(base * pct / 100))
    if size == 0:
        size = 1 if base >= 0 else -1
    return size