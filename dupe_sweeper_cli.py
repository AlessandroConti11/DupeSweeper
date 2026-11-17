#!/usr/bin/env python3
"""
Dedupe CLI - ricerca e gestione dei file duplicati.

Utilizza dupe_sweeper_core per tutta la logica di deduplicazione,
supportando filtri per estensione, dry-run, auto-keep e copia dei file mantenuti.
"""

import argparse
import sys
from pathlib import Path

import dupe_sweeper_core as core

# Estensioni predefinite importate dalla gui per coerenza (opzionali ma utili)
PDF_EXTS = {".pdf"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ico", ".heic", ".heif"}
TEXT_EXTS = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".css", ".js", ".py",
    ".log", ".ini", ".cfg", ".conf", ".yml", ".yaml", ".toml", ".sql", ".sh", ".bat",
    ".c", ".h", ".cpp", ".java", ".ts", ".rtf", ".srt",
}
OFFICE_EXTS = {".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".pptm"}
OLD_OFFICE_EXTS = {".doc", ".xls", ".ppt"}
ARCHIVE_EXTS = {".zip", ".tar", ".tgz", ".gz", ".bz2", ".xz"}
AUDIO_EXTS = {".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".wav", ".wma", ".aif", ".aiff"}
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v", ".mpeg", ".mpg"}

FILTER_PRESETS = {
    "pdf": PDF_EXTS,
    "immagini": IMAGE_EXTS,
    "office": OFFICE_EXTS | OLD_OFFICE_EXTS,
    "testo": TEXT_EXTS,
    "audio": AUDIO_EXTS,
    "video": VIDEO_EXTS,
    "archivi": ARCHIVE_EXTS,
}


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
    """Visualizza l'avanzamento delle operazioni coerentemente con gli stati del core."""
    if stage == "scan":
        message = f"Scansione: {done} file esaminati"
    elif stage == "hash":
        message = f"Calcolo impronte (hash): {done}/{total}"
    elif stage == "apply":
        message = f"Applicazione piano: {done}/{total}"
    else:
        return

    print(f"\r{message:<65}", end="", flush=True)


def choose_keep(group: list[Path], auto_keep: bool) -> Path:
    """Permette di scegliere quale file mantenere nel gruppo."""
    default = group[0]

    if auto_keep or len(group) < 2:
        return default

    print("\nScegli quale file mantenere:")
    for i, path in enumerate(group, start=1):
        marker = " [consigliato]" if path == default else ""
        print(f"  {i}) {path}{marker}")

    while True:
        try:
            choice = input(f"Scelta [1-{len(group)}, INVIO per 1]: ").strip()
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


def display_group(index: int, group: list[Path], keep: Path, copy_keep: bool):
    """Visualizza un gruppo di duplicati e l'azione pianificata."""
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
    """Costruisce il piano di deduplicazione interagendo con l'utente."""
    plan = []
    for index, group in enumerate(groups, start=1):
        keep = choose_keep(group, auto_keep)
        duplicates = [path for path in group if path != keep]
        display_group(index, group, keep, copy_keep)
        plan.append((keep, duplicates))
    return plan


def confirm_apply() -> bool:
    """Richiede conferma prima di procedere con lo spostamento/copia."""
    try:
        answer = input("\nConfermi l'operazione? [y/N]: ").strip().lower()
    except EOFError:
        return False
    return answer in {"y", "yes", "s", "si", "sì"}


def parse_extensions(ext_arg: str) -> set:
    """Converte una stringa di estensioni separate da virgola in un set normalizzato."""
    extensions = set()
    for item in ext_arg.split(","):
        item = item.strip().lower()
        if not item:
            continue
        if not item.startswith("."):
            item = "." + item
        extensions.add(item)
    return extensions


def main():
    parser = argparse.ArgumentParser(
        description="Trova e gestisce i file duplicati sfruttando il core unificato."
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
    parser.add_argument(
        "--filter",
        type=str,
        help="Filtra per preset (es. pdf, immagini, office, testo, audio, video, archivi) "
             "oppure estensioni personalizzate separate da virgola (es. .jpg,.png)",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="CARTELLA",
        help="Cartella da escludere dalla ricerca: un nome (es. node_modules, .git), che vale a "
             "qualsiasi livello, oppure un percorso (assoluto o relativo alla cartella di "
             "partenza). Si può ripetere: --exclude .git --exclude node_modules",
    )

    args = parser.parse_args()
    root = args.folder.expanduser().resolve()

    if not root.is_dir():
        parser.error(f"'{root}' non è una cartella valida.")

    # Risoluzione dei filtri coerente con le specifiche del core
    extensions = None
    if args.filter:
        filter_lower = args.filter.strip().lower()
        if filter_lower in FILTER_PRESETS:
            extensions = FILTER_PRESETS[filter_lower]
        else:
            extensions = parse_extensions(args.filter)
            if not extensions:
                parser.error("Il filtro specificato non contiene estensioni valide.")

    excluded_folders = [item.strip() for item in args.exclude if item.strip()]

    copy_keep = not args.no_copy_keep
    ignore_dir = root / core.IGNORE_DIR_NAME

    print("=" * 65)
    print(" DEDUPE CLI - Ricerca file duplicati")
    print("=" * 65)
    print(f"\nCartella: {root}")
    print(f"Destinazione: {ignore_dir}")
    print(f"Copia file mantenuti: {'Sì' if copy_keep else 'No'}")
    if extensions is not None:
        print(f"Filtro estensioni: {', '.join(sorted(extensions))}")
    else:
        print("Filtro estensioni: Tutti i file")
    if excluded_folders:
        print(f"Cartelle escluse: {', '.join(excluded_folders)}")

    try:
        # 1. Ricerca duplicati tramite il core aggiornato
        print("\nRicerca duplicati in corso...\n")
        groups = core.find_duplicates(
            root,
            progress=progress,
            extensions=extensions,
            excluded_folders=excluded_folders,
        )
        print("\n")

        if not groups:
            print("Nessun file duplicato trovato.")
            return 0

        n_groups = len(groups)
        n_duplicates = sum(len(group) - 1 for group in groups)
        saved = sum(file_size(group[0]) * (len(group) - 1) for group in groups)

        print("=" * 65)
        print(" RISULTATI")
        print("=" * 65)
        print(f"Gruppi individuati:       {n_groups}")
        print(f"File duplicati:           {n_duplicates}")
        print(f"Spazio recuperabile:      {fmt_size(saved)}")

        # 2. Costruzione del piano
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

        # 3. Dry-run
        if args.dry_run:
            print("\n[dry-run] Nessuna modifica effettuata.")
            return 0

        # 4. Conferma
        if not args.yes and not confirm_apply():
            print("\nOperazione annullata dall'utente.")
            return 0

        # 5. Applicazione piano tramite il core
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