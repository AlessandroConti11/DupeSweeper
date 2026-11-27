import subprocess
import sys


# The color palettes of the themes, by theme name; each palette maps a color role to a hexadecimal color.
THEMES = {
    "light": {
        "bg": "#f3f4f6", # window background
        "fg": "#111827", # main text
        "muted": "#555555", # secondary text (hints, details)
        "surface": "#ffffff", # background of entries, lists and tree
        "surface_alt": "#f6f6f6", # background of the preview text
        "border": "#d1d5db", # borders and separators
        "accent": "#2563eb", # accent color (progress bar, focus)
        "accent_fg": "#ffffff", # text over the accent color
        "select_bg": "#dbeafe", # background of the selected items
        "select_fg": "#111827", # text of the selected items
        "btn_bg": "#e5e7eb", # background of the buttons
        "btn_active": "#d1d5db", # background of the buttons when hovered
        "keep": "#1a7f37", # color of the file to keep
        "move": "#b42318", # color of the files to move
        "skip": "#6b7280", # color of the skipped groups
    },
    "dark": {
        "bg": "#1e1e1e", # window background
        "fg": "#e5e7eb", # main text
        "muted": "#9ca3af", # secondary text (hints, details)
        "surface": "#252526", # background of entries, lists and tree
        "surface_alt": "#2d2d30", # background of the preview text
        "border": "#3f3f46", # borders and separators
        "accent": "#3b82f6", # accent color (progress bar, focus)
        "accent_fg": "#ffffff", # text over the accent color
        "select_bg": "#264f78", # background of the selected items
        "select_fg": "#ffffff", # text of the selected items
        "btn_bg": "#333337", # background of the buttons
        "btn_active": "#3e3e42", # background of the buttons when hovered
        "keep": "#4ade80", # color of the file to keep
        "move": "#f87171", # color of the files to move
        "skip": "#9ca3af", # color of the skipped groups
    },
}

# Text size: limits and step (as a percentage of the system value)
# The minimum text size, as a percentage of the system one.
FONT_SCALE_MIN = 70
# The maximum text size, as a percentage of the system one.
FONT_SCALE_MAX = 200
# The step of the change of the text size, in percentage points.
FONT_SCALE_STEP = 10
# The Tk "named" fonts: changing their size updates all the widgets that use them.
NAMED_FONTS = (
    "TkDefaultFont", "TkTextFont", "TkFixedFont", "TkMenuFont", "TkHeadingFont",
    "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont", "TkTooltipFont",
)


def detect_system_theme() -> str:
    """
    Function that detects whether the operating system uses a light or a dark theme.

    On Windows it reads the AppsUseLightTheme value of the registry, on macOS it reads the AppleInterfaceStyle
    setting, on the other systems it reads the color-scheme setting of GNOME with gsettings.

    @note Any error, or an undetectable theme, gives "light".

    :return: "dark" if the system uses a dark theme, "light" otherwise.
    """


    # Windows: read the theme from the registry
    if sys.platform.startswith("win"):
        try:
            import winreg

            # The registry key that holds the theme preferences of the user.
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                # The value of AppsUseLightTheme: 1 for the light theme, 0 for the dark one.
                val, __ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return "light" if int(val) == 1 else "dark"
        except Exception:  # noqa: BLE001
            return "light"
    # macOS: the setting exists only in dark mode
    if sys.platform == "darwin":
        try:
            # The result of the command that reads the interface style.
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
    # other systems: read the color scheme of GNOME
    try:
        # The result of the command that reads the color scheme.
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


def clamp_font_scale(value: int | float | str | None) -> int:
    """
    Function that limits a font scale to the allowed range.

    A value that is not a number is replaced by the default font scale.

    :param value: the font scale as a percentage, as a number or a string of digits; it can also be None.
    :return: the font scale as an integer between FONT_SCALE_MIN and FONT_SCALE_MAX.
    """


    # convert the value to an integer, or use the default one
    try:
        value = int(value)
    except (TypeError, ValueError):
        from pathlib import Path

        # The root folder of the project, i.e. the parent of the folder that contains this script.
        ROOT_DIR = Path(__file__).resolve().parent.parent
        if str(ROOT_DIR) not in sys.path:
            sys.path.insert(0, str(ROOT_DIR))

        from dupe_sweeper_settings import DEFAULT_SETTINGS
        
        value = DEFAULT_SETTINGS["font_scale"]

    return max(FONT_SCALE_MIN, min(FONT_SCALE_MAX, value))

def scaled_font_size(base: int, pct: int) -> int:
    """
    Function that scales a Tk font size, keeping its sign (positive = points, negative = pixels).

    The result is never zero, because Tk would treat it as the default size.

    :param base: the font size to scale, positive in points or negative in pixels.
    :param pct: the scale as a percentage (100 keeps the size).
    :return: the scaled size, rounded, with the same sign as base.
    """


    # The scaled size, rounded to an integer.
    size = int(round(base * pct / 100))

    # avoid size 0, keeping the sign of the original size
    if size == 0:
        size = 1 if base >= 0 else -1

    return size
