# Translating DupeSweeper

Thank you for helping to translate DupeSweeper! This guide explains how the
translations work and how to add or improve a language. You do not need to be a
programmer: a translation is just a text file you edit.

Only the **GUI** is translated. The CLI is English only.


## How translations work

DupeSweeper uses [gettext](https://www.gnu.org/software/gettext/), the standard
translation system. The texts in the code are written in **English**: these
English texts are the keys (`msgid`), and each language provides the translated
text (`msgstr`) for them.

There are three kinds of files:

| File | What it is | Edited by hand? |
|---|---|---|
| `dupe_sweeper.pot` | The template: all the English texts of the GUI | No, it is generated |
| `<lang>/LC_MESSAGES/dupe_sweeper.po` | The translation of one language | **Yes** |
| `<lang>/LC_MESSAGES/dupe_sweeper.mo` | The compiled `.po`, the file the app reads | No, it is generated |

English needs no translation file: it is the source language.


## Folder structure

```
locale/
├── README.md                  this guide
├── babel.cfg                  list of the source files to scan
├── dupe_sweeper.pot           the template
└── it/
    └── LC_MESSAGES/
        ├── dupe_sweeper.po    Italian translation (edit this)
        └── dupe_sweeper.mo    compiled file (generated)
```

Each language lives in a folder named with its code (`it`, `de`, `fr`,
`pt_BR`, ...), always followed by `LC_MESSAGES`.


## Requirements

Python and [Babel](https://babel.pocoo.org/):

```
pip install babel
```

All the commands below are run **from the root of the project**, not from the
`locale` folder. If `pybabel` is not recognized on your system (it often
happens on Windows), use `python3 -m babel.messages.frontend` as in the examples.


## Adding a new language

1. Create the catalog from the template (example for German, `de`):

   ```
   python3 -m babel.messages.frontend init -i locale/dupe_sweeper.pot -d locale -D dupe_sweeper -l de
   ```

   This creates `locale/de/LC_MESSAGES/dupe_sweeper.po`.

2. Open the new `.po` file with a text editor or with a dedicated tool such as
   [Poedit](https://poedit.net/) and translate it.

3. Translate the name of the language, so it appears correctly in the language
   list of the Settings. Find this entry and write the name **of the language in
   that language**:

   ```po
   msgctxt "Name of this language"
   msgid "English"
   msgstr "Deutsch"
   ```

4. Check the `Plural-Forms` line in the header of the file. Babel fills it in
   for most languages. If it is missing or wrong, look up the correct rule for
   your language.

5. Compile and test (see below).


## Updating an existing translation

When the texts of the GUI change, update the template and the catalogs:

```
python3 -m babel.messages.frontend extract -F locale/babel.cfg -k N_ --add-comments=TRANSLATORS: --no-location -o locale/dupe_sweeper.pot . && \
python3 -m babel.messages.frontend update -i locale/dupe_sweeper.pot -d locale -D dupe_sweeper --ignore-obsolete
```

Then open your `.po` and look for:
- **untranslated entries** (`msgstr ""`): translate them;
- **fuzzy entries** (`#, fuzzy`): Babel guessed a translation from a similar
  text. Check it, fix it and **remove the `#, fuzzy` line**, otherwise the entry
  is ignored.

> **Warning:** if the `extract` command reports `0 of 0 messages`, stop and do
> not run `update`. The paths in `locale/babel.cfg` are wrong, and `update
> --ignore-obsolete` would delete every translation.


## How to translate

A `.po` entry looks like this:

```po
#. TRANSLATORS: button that starts the search.
msgid "Search"
msgstr "Cerca"
```

- Write the translation only in `msgstr`. Never change the `msgid`.
- Lines starting with `#. TRANSLATORS:` are hints from the developers about the
  context. Read them.
- Keep the same punctuation, capital letters and trailing dots or colons of the
  original, unless your language requires otherwise.
- Keep a `\n` (new line) where the original has it.
- Quotes inside a text must be escaped: `\"`.


### Placeholders

Texts like `{n}` or `{path}` are replaced by the program with a value. Keep them
**exactly as they are**, in curly braces, and move them where your grammar needs:

```po
msgid "Moved {n} files to {folder}."
msgstr "Spostati {n} file in {folder}."
```

Do not translate the word inside the braces.


### Plurals

Texts with a number have one `msgstr` for each plural form of your language:

```po
msgid "{n} group skipped."
msgid_plural "{n} groups skipped."
msgstr[0] "{n} gruppo ignorato."
msgstr[1] "{n} gruppi ignorati."
```

The number of `msgstr[...]` lines depends on your language (English and Italian
have 2, some languages have 1, 3 or more) and is defined by `Plural-Forms` in
the header. Fill in **all** of them.


### Context

The same English word can need different translations depending on where it is
used. In this case the entry has a `msgctxt` line that explains it:

```po
msgctxt "menu"
msgid "File"
msgstr "File"
```

Entries with the same `msgid` but different `msgctxt` are separate entries and
can be translated differently.


## Compiling the `.mo` files

The app reads the `.mo` files, not the `.po` files. After every change:

```
python3 -m babel.messages.frontend compile -d locale -D dupe_sweeper --statistics
```

The statistics show how many entries are translated. Fuzzy entries are not
counted as translated and are not included in the `.mo`.


## Testing the translation
 
1. Compile the `.mo` files as above.
2. Start DupeSweeper from the root of the project:
    ```
    python src/GUI/dupe_sweeper_gui.py
    ```
3. Open **Settings** and choose your language from the language list. The
   interface changes immediately.
4. Go through the windows and dialogs of the app and check that every text is
   translated, that nothing is cut off by the size of the buttons, and that the
   placeholders show the right values.
You can also test a translation of an installed or packaged DupeSweeper without
rebuilding it: put a `locale` folder next to the executable. The translations in
that folder take priority over the ones bundled in the app.


## Conventions

- Use a polite but friendly tone, the same as the rest of the interface.
- Be consistent: the same term must always have the same translation (for
  example "group", "keep", "skip").
- Keep the texts short: the buttons and the menus have limited space.
- Do not translate the name of the application, **DupeSweeper**.
- Encoding: UTF-8, as Babel creates it.
- Do not edit `dupe_sweeper.pot` or the `.mo` files by hand.


## Submitting your translation

1. Fork the repository and create a branch (for example `translation-de`).
2. Add or update only your `locale/<lang>/LC_MESSAGES/dupe_sweeper.po`.
3. Open a pull request describing the language and whether the translation is
   complete (`compile --statistics` shows it).

If you are not familiar with Git, you can open an issue and attach your `.po`
file: the maintainer will add it for you.

When the texts of the GUI change in a future version, you will be asked to
update your translation. Thank you again!