# Contributing to DupeSweeper

Thank you for your interest in DupeSweeper! Bug reports, ideas, code and
translations are all welcome. This guide explains how to contribute.


## Ways to contribute

- **Report a bug** or **suggest a feature** by opening an issue.
- **Translate** the interface: see [locale/README.md](locale/README.md). No
  programming is needed.
- **Improve the documentation.**
- **Send a fix or a new feature** with a pull request.


## Reporting a bug

Before opening an issue, check that it was not already reported. Then include:

- what you did, step by step, and what you expected to happen;
- what happened instead (add the error message, if any, and a screenshot);
- the version of DupeSweeper, the operating system and how you installed the
  program (installer, `.deb`, AppImage, source);
- whether it happens in the graphical interface, in the command line, or both.

**Do not attach private files or paths** you do not want to share: use a folder of
examples if you can.


## Suggesting a change

For a new feature, open an issue **before** writing the code, and describe the
problem you want to solve. This avoids work on something that does not fit the
project, and lets us agree on the idea first.


## Proposing a change with a pull request

1. **Fork** the repository and clone your fork.
2. Create a **branch** from `main`, with a short and clear name:
   `fix/skip-group-summary`, `feat/cli-dry-run`, `translation-de`.
3. Set up the development environment, see
   [src/README.md](src/README.md#development-environment).
4. Make your changes, keeping each pull request about **one topic**: a small
   change is reviewed faster.
5. Check your work (see [Testing](#testing)).
6. **Commit** with clear messages (see [Commit messages](#commit-messages)).
7. Push the branch and open the **pull request** against `main`. Describe what
   changes and why, and link the related issue (`Closes #12`).

Before sending it, check that:

- the program starts and the feature you changed works, in the GUI and/or in the
  CLI;
- the new code follows the [code style](#code-style);
- new texts of the GUI are translatable, and the catalogs are updated;
- the documentation is updated if the behavior changes.


## Understanding the code

Read [src/README.md](src/README.md): it explains the structure, the modules and the
**rules on the dependencies** between them. In short:

- the core does not know about the interface;
- the CLI and the GUI never import each other;
- a module imports only the modules of a lower level, to avoid circular imports.


## Code style

- **Python 3.10 or newer.**
- **Type annotations** on every parameter and on the return value of every
  function (`-> None` when nothing is returned).
- **Docstring** on every function, in this format:

  ```python
  def central_moment(n: int, dataset: np.ndarray) -> float:
      """
      Function that computes the Central Moment of a given dataset.

      :param n: the n-th central moment.
      :param dataset: the dataset where to compute the central moment.
      :return: the n-th central moment of the dataset.
      """
  ```

  The summary starts with `Function that ...`; the descriptions of the parameters
  start with lowercase `the ...` and end with a period.
- **Comment every variable** with a line above it that starts with `# The ...`
  (and every global constant), and add short comments in lowercase before the main
  steps of a function.
- **Two blank lines** after the imports, after the docstring and variable block of a
  function, and between functions about different topics; one blank line between
  functions of the same topic.
- **Names:** `snake_case` for functions and variables, `UPPER_CASE` for constants,
  `CamelCase` for classes. Files and modules are named `dupe_sweeper_<topic>.py`.
- **Text in English:** names, comments and documentation are in English.
- **Translatable texts of the GUI** use `_()`, `ngettext()`, `pgettext()` or `N_()`
  (see [src/README.md](src/README.md#internationalization-in-the-code)), are
  written in English, and are never built by joining pieces of text. The CLI is
  English only and does not use gettext.
- Keep the code **simple**: prefer short functions, and split a long one into
  helpers, instead of adding comments to explain a complicated block.


## Commit messages

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/),
with the name of the repository and of the branch at the beginning of the first line:

```
<repository> - <branch>: <type>(<optional scope>): <short description>

<optional body: what changed and why>
```

| Part | Meaning | Example |
|---|---|---|
| `<repository>` | Name of the repository | `DupeSweeper` |
| `<branch>` | Branch of the change | `feat/skip-group` |
| `<type>` | Kind of change (see the table below) | `feat` |
| `<optional scope>` | Part of the project involved, in brackets | `(gui)`, `(core)`, `(cli)` |
| `<short description>` | What the commit does | `add the option to skip a group` |

- The description is in the **imperative**, in lowercase, without a final period,
  and up to about 70 characters: `add`, `fix`, `remove`, not `added` or `adds`.
- Use the body to explain *why*, when it is not obvious.


| Type | Use for |
|---|---|
| `feat` | A new feature |
| `fix` | A bug fix |
| `docs` | Documentation only (README, comments, screenshots) |
| `refactor` | A change to the code that does not change the behavior |
| `i18n` | Translations and the translation system |
| `build` | Packaging, PyInstaller, installers, dependencies |
| `style` | Formatting only |
| `test` | Adding or fixing tests |
| `chore` | Other maintenance (`.gitignore`, and so on) |

Examples:

```
feat(gui): add the option to skip a group of duplicates
fix(core): ignore files that disappear during the scan
docs: add screenshot of the main window
i18n: add German translation
build(linux): add the script to build the AppImage
```

One commit should do one thing: do not mix a fix, a refactor and a translation in
the same commit.


## Testing

There is no automated test suite yet, so please check your changes by hand and say
in the pull request what you tried.

- **Core:** try the search and the apply on a temporary folder of example files:
  files with the same size and different content, large files, the filters, the
  cancellation, and errors on a file.
- **GUI:** start the program and go through the feature you changed.
- **CLI:** run it on the same folder and compare the result with the GUI.
- **Translations:** compile the `.mo` files and start the program in the languages
  you changed, as explained in [locale/README.md](locale/README.md#testing-the-translation).
- **Platforms:** if you can, try on both Windows and Linux. Mention which one you
  used.

Adding automated tests, for example for the core, is a very welcome contribution.


## Translations

Translations have their own guide: [locale/README.md](locale/README.md). A pull
request that adds a language should change only that language's
`locale/<lang>/LC_MESSAGES/dupe_sweeper.po` file.


## License

By contributing, you agree that your contribution is released under the same
license as the project, see [LICENSE](LICENSE).


## Behavior

Be respectful and constructive with everyone. Discussions are about the code and
the ideas, never about the people.
