import json
import os
import sys
from pathlib import Path

# The root folder of the project, i.e. the parent of the folder that contains this script.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import dupe_sweeper_core as core
from dupe_sweeper_cache import cache_path
from dupe_sweeper_criteria import DEFAULT_CRITERIA, normalize_criteria
from dupe_sweeper_paths import _app_base_dir
from dupe_sweeper_i18n import _LANG_CODE_RE, _
from dupe_sweeper_similarity import THRESHOLD_MAX, THRESHOLD_MIN
from dupe_sweeper_theme import clamp_font_scale


# The default value of every setting; the type of each value is also the type accepted when loading the settings.
DEFAULT_SETTINGS = {
    "language": "system", # "system" or the code of an available language (e.g. "it", "en")
    "theme": "system", # "system" | "light" | "dark"
    "excluded_folders": [], # list of folder names or full paths
    "ignore_hidden": False, # ignore hidden or system files/folders
    "ignore_dir_name": ".ignore", # name of the destination folder of the duplicates
    "default_copy_keep": True, # default value of the "copy the kept file" checkbox
    "font_scale": 100, # text size as a percentage (70-200)
    "last_folder": "", # the last folder chosen for the search
    "last_filter_key": "all", # the key of the last file type filter used ("custom" for the custom one)
    "custom_extensions": [], # the extensions of the custom filter
    "keep_criteria": list(DEFAULT_CRITERIA), # the criteria that choose the image to keep, from the most important
    "find_mirrored": False, # also look for mirrored images in the search of the similar images
    "similar_threshold": 15, # the last threshold of the search of the similar images, in bits out of 256
    "last_search_mode": "exact", # the last search mode used: "exact" (identical files) | "similar" (similar images)
}


def _settings_path() -> Path:
    """
    Function that chooses the path of the settings file.

    The file DupeSweeper_settings.json next to the application is used if it already exists or if that folder is writable;
    otherwise the file is in ~/.config/DupeSweeper, a folder that is created if it does not exist.

    @note The ~/.config/DupeSweeper folder is created even if the function is only used to load the settings.

    :return: the path of the settings file.
    """


    # The settings file next to the application.
    primary = _app_base_dir() / "DupeSweeper_settings.json"

    # use it if it already exists
    if primary.exists():
        return primary
    # use it also if the folder of the application is writable
    try:
        if os.access(_app_base_dir(), os.W_OK):
            return primary
    except OSError:
        pass

    # fall back to the configuration folder of the user
    # The configuration folder of the user.
    cfg_dir = Path.home() / ".config" / "DupeSweeper"
    cfg_dir.mkdir(parents=True, exist_ok=True)

    return cfg_dir / "DupeSweeper_settings.json"


def similar_cache_path() -> Path:
    """
    Function that chooses the path of the file of the cache of the similar images.

    The file is in the same folder as the settings file.

    :return: the path of the file of the cache.
    """


    return cache_path(_settings_path().parent)


def load_settings() -> dict:
    """
    Function that loads the settings from the settings file.

    The settings start from the default ones. A value read from the file is used only if its key is known and its type
    is the same as the type of the default value. Then the values are checked: an invalid language or theme becomes
    "system", the name of the destination folder is cleaned, the font scale and the threshold of the similar images are
    limited to the allowed range, the criteria are cleaned and an invalid search mode becomes "exact".

    @note A missing, unreadable or invalid file is ignored and the default settings are returned.

    :return: the dictionary of the settings, with all the keys of DEFAULT_SETTINGS.
    """


    # The settings to return, starting from a copy of the default ones (the lists are copied too).
    data = dict(DEFAULT_SETTINGS)
    data["excluded_folders"] = list(DEFAULT_SETTINGS["excluded_folders"])
    data["custom_extensions"] = list(DEFAULT_SETTINGS["custom_extensions"])
    data["keep_criteria"] = list(DEFAULT_SETTINGS["keep_criteria"])
    # The path of the settings file.
    path = _settings_path()

    # read the file and keep the values that have the right type
    try:
        if path.is_file():
            # The content of the file, parsed from JSON.
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                # check each known setting (k is the key, default_val its default value)
                for k, default_val in DEFAULT_SETTINGS.items():
                    if k in raw and isinstance(raw[k], type(default_val)):
                        data[k] = raw[k]
    except Exception:  # noqa: BLE001
        pass

    # check the values that need it
    if data["language"] != "system" and not _LANG_CODE_RE.fullmatch(data["language"]):
        data["language"] = "system"
    if data["theme"] not in {"system", "light", "dark"}:
        data["theme"] = "system"
    data["ignore_dir_name"] = core.sanitize_ignore_dir_name(data["ignore_dir_name"])
    data["font_scale"] = clamp_font_scale(data["font_scale"])
    data["keep_criteria"] = normalize_criteria(data["keep_criteria"])
    data["similar_threshold"] = max(THRESHOLD_MIN, min(THRESHOLD_MAX, data["similar_threshold"]))
    if data["last_search_mode"] not in {"exact", "similar"}:
        data["last_search_mode"] = "exact"

    return data


def save_settings(settings: dict) -> str | None:
    """
    Function that saves the settings in the settings file, as indented JSON.

    @note The errors of writing do not raise exceptions: the message of the error is returned so that the caller can
    report it to the user.

    :param settings: the dictionary of the settings to save.
    :return: None if the settings were saved, the message of the writing error otherwise.
    """


    # The path of the settings file.
    path = _settings_path()

    # create the folder if needed and write the file
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        # report the failure to the caller (e is the error raised)
        return str(e)

    return None
