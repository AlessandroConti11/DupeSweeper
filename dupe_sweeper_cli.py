
#!/usr/bin/env python3
"""
Dedupe CLI - ricerca e gestione dei file duplicati.

Utilizza dupe_sweeper_core per tutta la logica di deduplicazione.

Per ogni gruppo di file identici:
  - mostra i file individuati;
  - permette di scegliere quale mantenere;
  - sposta gli altri in <root>/.ignore;
  - opzionalmente copia anche il file mantenuto in .ignore.

Utilizzo:
    python dedupe_cli.py /percorso/cartella
    python dedupe_cli.py /percorso/cartella --dry-run
    python dedupe_cli.py /percorso/cartella --no-copy-keep
    python dedupe_cli.py /percorso/cartella --auto-keep --yes
"""

import argparse
import sys
from pathlib import Path

import dupe_sweeper_core as core


def fmt_size(n: int) -> str:
    """Formatta una dimensione espressa in byte."""
    size = float(n)

    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024

    return f"{size:.1f} TB"


def file_size(path: Path) -> int:
    """Restituisce la dimensione di un file."""
    try:
        return path.stat().st_size
    except OSError:
        return 0


def progress(stage: str, done: int, total: int):
    """Visualizza l'avanzamento delle operazioni."""

    if stage == "scan":
        message = f"Scansione: {done} file esaminati"

    elif stage == "hash":
        message = f"Calcolo hash: {done}/{total}"

    elif stage == "apply":
        message = f"Applicazione piano: {done}/{total}"

    else:
        return

    print(f"\r{message:<60}", end="", flush=True)


def choose_keep(group: list[Path], auto_keep: bool) -> Path:
    """
    Permette di scegliere quale file mantenere.

    Il primo file è quello suggerito dal core.
    Premendo INVIO viene mantenuto il candidato suggerito.
    """

    default = group[0]

    if auto_keep or len(group) < 2:
        return default

    print("\nScegli quale file mantenere:")

    for i, path in enumerate(group, start=1):
        marker = " [consigliato]" if path == default else ""
        print(f"  {i}) {path}{marker}")

    while True:
        try:
            choice = input(
                f"Scelta [1-{len(group)}, INVIO per {1}]: "
            ).strip()

        except EOFError:
            print("\nInput terminato. Utilizzo il candidato consigliato.")
            return default

        if not choice:
            return default

        try:
            index = int(choice)

            if 1 <= index <= len(group):
                return group[index - 1]

        except ValueError:
            pass

        print(f"Scelta non valida. Inserisci un numero tra 1 e {len(group)}.")


def display_group(
    index: int,
    group: list[Path],
    keep: Path,
    copy_keep: bool,
):
    """Visualizza un gruppo di duplicati e il relativo piano."""

    print(f"\n=== Gruppo {index}: {len(group)} file uguali ===")

    for path in group:
        size = fmt_size(file_size(path))

        if path == keep:
            action = "TIENI"
            if copy_keep:
                action += " + COPIA"
        else:
            action = "SPOSTA"

        print(f"  {action:<14} {size:>10}  {path}")


def build_plan(groups: list[list[Path]], auto_keep: bool, copy_keep: bool):
    """Costruisce il piano di deduplicazione."""

    plan = []

    for index, group in enumerate(groups, start=1):
        keep = choose_keep(group, auto_keep)
        duplicates = [path for path in group if path != keep]

        display_group(
            index,
            group,
            keep,
            copy_keep,
        )

        plan.append((keep, duplicates))

    return plan


def confirm_apply() -> bool:
    """Richiede conferma prima di applicare il piano."""

    try:
        answer = input("\nConfermi l'operazione? [y/N]: ").strip().lower()
    except EOFError:
        return False

    return answer in {"y", "yes", "s", "si", "sì"}


def main():
    parser = argparse.ArgumentParser(
        description="Trova e gestisce i file duplicati."
    )

    parser.add_argument(
        "folder",
        type=Path,
        help="Cartella di partenza",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Mostra il piano senza modificare i file",
    )

    parser.add_argument(
        "--no-copy-keep",
        action="store_true",
        help="Non copiare in .ignore i file mantenuti",
    )

    parser.add_argument(
        "--auto-keep",
        action="store_true",
        help="Mantiene automaticamente il candidato suggerito",
    )

    parser.add_argument(
        "--yes",
        action="store_true",
        help="Applica il piano senza chiedere conferma finale",
    )

    args = parser.parse_args()

    root = args.folder.expanduser().resolve()

    if not root.is_dir():
        parser.error(f"'{root}' non è una cartella valida.")

    copy_keep = not args.no_copy_keep
    ignore_dir = root / core.IGNORE_DIR_NAME

    print("=" * 65)
    print(" DEDUPE - Ricerca file duplicati")
    print("=" * 65)
    print(f"\nCartella: {root}")
    print(f"Destinazione: {ignore_dir}")
    print(f"Copia file mantenuti: {'Sì' if copy_keep else 'No'}")

    try:
        # ---------------------------------------------------------
        # 1. Ricerca duplicati
        # ---------------------------------------------------------

        print("\nRicerca duplicati in corso...\n")

        groups = core.find_duplicates(
            root,
            progress=progress,
        )

        print("\n")

        if not groups:
            print("Nessun file duplicato trovato.")
            return 0

        n_groups = len(groups)
        n_duplicates = sum(len(group) - 1 for group in groups)

        saved = sum(
            file_size(group[0]) * (len(group) - 1)
            for group in groups
        )

        print("=" * 65)
        print(" RISULTATI")
        print("=" * 65)
        print(f"Gruppi individuati:       {n_groups}")
        print(f"File duplicati:           {n_duplicates}")
        print(f"Spazio recuperabile:      {fmt_size(saved)}")

        # ---------------------------------------------------------
        # 2. Costruzione piano
        # ---------------------------------------------------------

        print("\nPreparazione piano di deduplicazione...")

        plan = build_plan(
            groups,
            auto_keep=args.auto_keep,
            copy_keep=copy_keep,
        )

        total_copy = len(plan) if copy_keep else 0
        total_move = sum(len(dups) for _, dups in plan)

        print("\n" + "=" * 65)
        print(" RIEPILOGO OPERAZIONE")
        print("=" * 65)
        print(f"Gruppi:                   {n_groups}")
        print(f"File da spostare:         {total_move}")
        print(f"File da copiare:          {total_copy}")
        print(f"Destinazione:             {ignore_dir}")

        # ---------------------------------------------------------
        # 3. Dry-run
        # ---------------------------------------------------------

        if args.dry_run:
            print("\n[dry-run] Nessuna modifica effettuata.")
            return 0

        # ---------------------------------------------------------
        # 4. Conferma
        # ---------------------------------------------------------

        if not args.yes and not confirm_apply():
            print("\nOperazione annullata dall'utente.")
            return 0

        # ---------------------------------------------------------
        # 5. Applicazione piano
        # ---------------------------------------------------------

        print("\nApplicazione piano in corso...\n")

        moved, copied, errors = core.apply_plan(
            root,
            plan,
            copy_keep=copy_keep,
            progress=progress,
        )

        print("\n\n" + "=" * 65)
        print(" OPERAZIONE COMPLETATA")
        print("=" * 65)
        print(f"File spostati:            {moved}")
        print(f"File copiati:             {copied}")
        print(f"Errori:                   {len(errors)}")

        if errors:
            print("\nDettaglio errori:")

            for error in errors:
                print(f"  [ERRORE] {error}")

        return 1 if errors else 0

    except core.Cancelled:
        print("\nOperazione annullata.")
        return 130

    except KeyboardInterrupt:
        print("\n\nOperazione interrotta dall'utente.")
        return 130

    except OSError as error:
        print(f"\n[ERRORE] {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
