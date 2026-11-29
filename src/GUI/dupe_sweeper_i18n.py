import gettext
import locale
import os
import re
import sys
from collections.abc import Iterable
from pathlib import Path

from dupe_sweeper_paths import _app_base_dir


# The texts in the code are in English (msgid); the translations are in locale/<code>/LC_MESSAGES/dupe_sweeper.mo   (generated from dupe_sweeper.po)
# To add a language a new <code> folder is enough: see locale/README.md.
# The name of the gettext domain, i.e. of the .mo catalog files.
DOMAIN = "dupe_sweeper"
# The code of the language of the texts in the code, always available.
SOURCE_LANGUAGE = "en"
# The pattern of a valid language code (e.g. "it", "pt_BR", "zh-Hant"). 
_LANG_CODE_RE = re.compile(r"[A-Za-z]{2,3}([_-][A-Za-z0-9]{2,8})?")

# The translation currently in use; it does not translate anything until a language is set.
_translation: gettext.NullTranslations = gettext.NullTranslations()


def _(message: str) -> str:
    """
    Function that translates a text with the language in use.

    :param message: the text to translate, in English.
    :return: the translated text, or the original one if there is no translation.
    """


    return _translation.gettext(message)

def ngettext(singular: str, plural: str, n: int) -> str:
    """
    Function that translates a text choosing the singular or plural form according to a number.

    :param singular: the text to use when n is 1, in English.
    :param plural: the text to use for the other values of n, in English.
    :param n: the number that decides which form to use.
    :return: the translated text in the right form.
    """


    return _translation.ngettext(singular, plural, n)

def pgettext(context: str, message: str) -> str:
    """
    Function that translates a text taking into account its context.

    @note The context tells apart equal texts that need different translations.

    :param context: the context of the text.
    :param message: the text to translate, in English.
    :return: the translated text, or the original one if there is no translation.
    """


    return _translation.pgettext(context, message)

def N_(message: str) -> str:
    """
    Function that marks a text as to be translated, without translating it immediately.

    @note The translation takes place when the text is used.

    :param message: the text to mark, in English.
    :return: the same text, unchanged.
    """


    return message


def _locale_dirs() -> list:
    """
    Function that lists the "locale" folders to read the languages from.

    The last folders have the priority: the one next to the executable or script allows to add or fix languages
    without rebuilding the program.

    :return: the list of the "locale" folders, from the lowest to the highest priority.
    """


    # The list of the "locale" folders.
    dirs = []
    # The folder of the data bundled by PyInstaller, or None when not bundled.
    bundled = getattr(sys, "_MEIPASS", None)

    # add the bundled folder first, so that it has the lowest priority
    if bundled:
        dirs.append(Path(bundled) / "locale")
    # add the "locale" folder of the project, used when running from the source
    dirs.append(Path(__file__).resolve().parents[2] / "locale")
    dirs.append(_app_base_dir() / "locale")

    return dirs

def available_languages() -> dict:
    """
    Function that finds the languages that can be used.

    English (the texts of the code) is always available. The other languages are the folders with a valid
    LC_MESSAGES/dupe_sweeper.mo catalog; a catalog that is missing or corrupted is ignored.

    @note The name of each language is read from its own catalog, written in that language; if it is missing the
    code of the language is used.

    :return: the dictionary {language code: name of the language in its own language}.
    """


    # The available languages, as {code: name}.
    langs = {SOURCE_LANGUAGE: "English"}

    # look for languages in each "locale" folder (base is the folder being examined)
    for base in _locale_dirs():
        try:
            # The sorted content of the "locale" folder.
            entries = sorted(base.iterdir())
        except OSError:
            continue

        # examine each language folder (d is the folder of a language)
        for d in entries:
            # The catalog file of the language.
            mo = d / "LC_MESSAGES" / (DOMAIN + ".mo")
            # skip the folders without a catalog and the source language
            if not mo.is_file() or d.name == SOURCE_LANGUAGE:
                continue
            try:
                # The catalog read from the file.
                with mo.open("rb") as fh:
                    tr = gettext.GNUTranslations(fh)
            except (OSError, ValueError):
                # missing or corrupted .mo: the language is ignored
                continue
            # The name of the language, taken from its catalog.
            # The name of each language is an entry of its catalog: if it is missing the code is used.
            # TRANSLATORS: translate this as the name of your language, written in that language (e.g. "Italiano").
            name = tr.pgettext("Name of this language", "English")
            langs[d.name] = d.name if name == "English" else name

    return langs

def _load_catalog(code: str) -> gettext.GNUTranslations | None:
    """
    Function that loads the translation catalog of a language.

    The last "locale" folder that contains the catalog wins; a catalog that cannot be read is ignored.

    :param code: the code of the language.
    :return: the catalog of the language, or None if it was not found or could not be read.
    """


    # The catalog found so far, or None.
    found = None

    # look for the catalog in each "locale" folder (base is the folder being examined)
    for base in _locale_dirs():
        # The catalog file of the language in this folder.
        mo = base / code / "LC_MESSAGES" / (DOMAIN + ".mo")
        if mo.is_file():
            try:
                with mo.open("rb") as fh:
                    found = gettext.GNUTranslations(fh)
            except (OSError, ValueError):
                pass

    return found


def match_language(wanted: str, available: Iterable[str]) -> str:
    """
    Function that chooses the available language closest to the wanted one (e.g. 'it_IT.UTF-8' -> 'it').

    The encoding and the modifier are dropped, then the full code is tried, and then only the language part.

    :param wanted: the wanted language code, possibly with region, encoding or modifier; it can be empty or None.
    :param available: the codes of the available languages.
    :return: the code of the closest available language, or SOURCE_LANGUAGE if there is none.
    """


    # The wanted code without encoding and modifier, with "_" as separator (e.g. "it_IT").
    code = str(wanted or "").split(".")[0].split("@")[0].replace("-", "_")
    # The available codes by lowercase code, to compare them ignoring the case.
    low = {a.lower(): a for a in available}

    # try the full code first, then only the language part (cand is the code being tried)
    for cand in (code, code.split("_")[0]):
        if cand.lower() in low:
            return low[cand.lower()]

    return SOURCE_LANGUAGE

def set_language(code: str) -> str:
    """
    Function that activates a language: from now on the translation functions use it.

    If the language does not exist, or its catalog cannot be loaded, English is kept.

    @note It changes the global translation in use.

    :param code: the code of the language to activate.
    :return: the code of the language actually activated.
    """


    global _translation

    # The code of the closest available language.
    code = match_language(code, available_languages())
    # The catalog of the language, or None for the source language or if it cannot be loaded.
    catalog = None if code == SOURCE_LANGUAGE else _load_catalog(code)

    # activate the catalog, or no translation at all
    _translation = catalog or gettext.NullTranslations()

    return code if catalog else SOURCE_LANGUAGE

def system_language_candidates() -> list:
    """
    Function that lists the languages of the system, in order of preference.

    The candidates come from the LC_ALL, LC_MESSAGES, LANG and LANGUAGE environment variables, from the locale of the
    process and, on Windows, from the user interface language.

    :return: the list of the candidate language codes, from the most to the least preferred; it can be empty.
    """


    # The candidate language codes.
    candidates = []

    # add the language environment variables (env_var is the variable being read)
    for env_var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        # The value of the variable, or None if not set.
        val = os.environ.get(env_var)
        if val:
            candidates.append(val)
    # add the languages in LANGUAGE, a list in order of preference
    for val in os.environ.get("LANGUAGE", "").split(":"):
        if val:
            candidates.append(val)

    # add the locale of the process
    try:
        # The language of the locale of the process.
        loc = locale.getlocale()[0]
        if loc:
            candidates.append(loc)
    except Exception:  # noqa: BLE001
        pass

    # on Windows add the language of the user interface
    if sys.platform.startswith("win"):
        try:
            import ctypes

            # The identifier of the Windows user interface language.
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            # The name of the locale for that identifier, or None if unknown.
            loc_name = locale.windows_locale.get(lang_id)
            if loc_name:
                candidates.append(loc_name)
        except Exception:  # noqa: BLE001
            pass

    return candidates

def detect_system_language(available: dict | None = None) -> str:
    """
    Function that detects the first language of the system for which a translation exists.

    The "C" and "POSIX" locales are skipped. If no candidate has a translation, English is returned.

    :param available: the available languages, as returned by available_languages, or None to look for them.
    :return: the code of the detected language, or SOURCE_LANGUAGE if there is none.
    """


    # The available languages, looked for if not given.
    available = available or available_languages()

    # examine each language of the system, in order of preference (c is the candidate being examined)
    for c in system_language_candidates():
        # skip the neutral locales
        if str(c).split(".")[0] in ("C", "POSIX"):
            continue
        # The available language that best matches the candidate.
        code = match_language(c, available)
        # use it if it is a translation, or if the candidate is explicitly English
        if code != SOURCE_LANGUAGE or str(c).lower().startswith(SOURCE_LANGUAGE):
            return code

    return SOURCE_LANGUAGE
