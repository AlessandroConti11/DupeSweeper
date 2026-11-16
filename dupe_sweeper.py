#!/usr/bin/env python3
"""
Cerca file duplicati (stesso contenuto) in una cartella e in tutte le sottocartelle.

Per ogni gruppo di file uguali:
  - stampa i path dei file
  - ne tiene uno solo (quello con path piu' corto, a parità in ordine alfabetico)
  - sposta gli altri nella cartella <root>/.ignore
  - copia in <root>/.ignore anche il file tenuto (resta anche al suo posto)

Uso:
    python dedupe.py /percorso/cartella
    python dedupe.py /percorso/cartella --dry-run   # mostra cosa farebbe, senza spostare nulla
"""

import argparse
import hashlib
import shutil
import sys
from collections import defaultdict
from pathlib import Path

IGNORE_DIR_NAME = ".ignore"
CHUNK_SIZE = 1024 * 1024  # 1 MiB


def file_hash(path: Path) -> str:
    """SHA-256 del contenuto, letto a blocchi (ok anche per file grandi)."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK_SIZE):
            h.update(chunk)
    return h.hexdigest()


def collect_files(root: Path):
    """Tutti i file sotto root, escludendo la cartella .ignore e i link simbolici."""
    ignore_dir = root / IGNORE_DIR_NAME
    for p in root.rglob("*"):
        if p.is_symlink() or not p.is_file():
            continue
        if ignore_dir in p.parents:
            continue
        yield p


def find_duplicates(root: Path):
    """Ritorna una lista di gruppi (liste di Path) con contenuto identico."""
    # 1) raggruppa per dimensione: file con dimensione diversa non possono essere uguali
    by_size = defaultdict(list)
    for p in collect_files(root):
        try:
            by_size[p.stat().st_size].append(p)
        except OSError as e:
            print(f"[WARN] impossibile leggere {p}: {e}", file=sys.stderr)

    # 2) sui candidati calcola l'hash del contenuto
    groups = []
    for size, paths in by_size.items():
        if len(paths) < 2:
            continue
        by_hash = defaultdict(list)
        for p in paths:
            try:
                by_hash[file_hash(p)].append(p)
            except OSError as e:
                print(f"[WARN] impossibile leggere {p}: {e}", file=sys.stderr)
        groups.extend(g for g in by_hash.values() if len(g) > 1)
    return groups


def unique_destination(ignore_dir: Path, name: str) -> Path:
    """Evita di sovrascrivere file con lo stesso nome già presenti in .ignore."""
    dest = ignore_dir / name
    if not dest.exists():
        return dest
    stem, suffix = Path(name).stem, Path(name).suffix
    i = 1
    while True:
        dest = ignore_dir / f"{stem}_{i}{suffix}"
        if not dest.exists():
            return dest
        i += 1


def main():
    parser = argparse.ArgumentParser(description="Trova file duplicati e sposta le copie in .ignore")
    parser.add_argument("folder", type=Path, help="cartella di partenza")
    parser.add_argument("--dry-run", action="store_true", help="non sposta nulla, mostra solo cosa farebbe")
    args = parser.parse_args()

    root = args.folder.resolve()
    if not root.is_dir():
        sys.exit(f"Errore: '{root}' non è una cartella valida.")

    ignore_dir = root / IGNORE_DIR_NAME
    groups = find_duplicates(root)

    if not groups:
        print("Nessun file duplicato trovato.")
        return

    moved = 0
    copied = 0
    for n, group in enumerate(groups, start=1):
        # tiene il file con path piu' corto (poi ordine alfabetico)
        group.sort(key=lambda p: (len(p.parts), str(p)))
        keep, duplicates = group[0], group[1:]

        print(f"\n=== Gruppo {n}: {len(group)} file uguali ===")
        print(f"  TIENE : {keep}  (copia anche in {IGNORE_DIR_NAME})")
        for d in duplicates:
            print(f"  SPOSTA: {d}")

        if args.dry_run:
            continue

        ignore_dir.mkdir(exist_ok=True)

        # copia anche il file che viene tenuto in .ignore (resta anche al suo posto)
        try:
            shutil.copy2(str(keep), str(unique_destination(ignore_dir, keep.name)))
            copied += 1
        except OSError as e:
            print(f"[ERRORE] copia di {keep} fallita: {e}", file=sys.stderr)

        for d in duplicates:
            dest = unique_destination(ignore_dir, d.name)
            try:
                shutil.move(str(d), str(dest))
                moved += 1
            except OSError as e:
                print(f"[ERRORE] spostamento di {d} fallito: {e}", file=sys.stderr)

    print()
    if args.dry_run:
        total = sum(len(g) - 1 for g in groups)
        print(f"[dry-run] {len(groups)} gruppi: {total} file sarebbero spostati e {len(groups)} copiati in {ignore_dir}")
    else:
        print(f"Fatto: {len(groups)} gruppi, {moved} file spostati e {copied} copiati in {ignore_dir}")


if __name__ == "__main__":
    main()