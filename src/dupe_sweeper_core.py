"""
Logica di Dedupe, indipendente dall'interfaccia (usata dalla GUI).

- find_duplicates(): trova gruppi di file con contenuto identico
- apply_plan():     sposta i duplicati in <root>/<ignore_dir_name> (e copia il file tenuto)
"""

import hashlib
import os
import shutil
import stat
from collections import defaultdict
from pathlib import Path 

IGNORE_DIR_NAME = ".ignore"
CHUNK_SIZE = 1024 * 1024  # 1 MiB
SYSTEM_FILENAMES = {"thumbs.db", "desktop.ini", ".ds_store"}
DEFAULT_THREADS = 2
PARTIAL_SIZE = 64 * 1024       # byte letti per lo scarto veloce (inizio del file) - 64 kB
PARTIAL_MIN_SIZE = 128 * 1024  # lo scarto veloce si applica solo ai file più grandi di così - 128 kB


class Cancelled(Exception):
    """Operazione annullata dall'utente."""


def _check(cancel):
    if cancel is not None and cancel():
        raise Cancelled()


def file_hash(path: Path, cancel=None) -> str:
    """SHA-256 del contenuto, letto a blocchi (ok anche per file grandi)."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK_SIZE):
            _check(cancel)
            h.update(chunk)
    return h.hexdigest()


def partial_hash(path: Path) -> str:
    """SHA-256 dei soli primi PARTIAL_SIZE byte: serve a scartare in fretta i file diversi."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        h.update(f.read(PARTIAL_SIZE))
    return h.hexdigest()


def sort_key(p: Path):
    """Criterio per scegliere quale file tenere: path più corto, poi ordine alfabetico."""
    return (len(p.parts), str(p).lower())


def _normalize_extensions(extensions):
    """Normalizza un insieme di estensioni; None significa nessun filtro."""
    if extensions is None:
        return None
    normalized = set()
    for ext in extensions:
        ext = str(ext).strip().lower()
        if not ext:
            continue
        if not ext.startswith("."):
            ext = "." + ext
        normalized.add(ext)
    return normalized


def sanitize_ignore_dir_name(name: str) -> str:
    """Pulisce il nome della cartella di destinazione evitando percorsi non validi."""
    cleaned = str(name or "").strip().strip("/\\")
    if not cleaned or cleaned in {".", ".."} or "/" in cleaned or "\\" in cleaned:
        return IGNORE_DIR_NAME
    return cleaned


def _is_hidden_or_system(path: Path) -> bool:
    """Rileva file/cartelle nascosti (dotfile o attributi Windows) o file di sistema noti."""
    name = path.name
    if name.startswith(".") or name.lower() in SYSTEM_FILENAMES:
        return True
    if os.name == "nt":
        try:
            attrs = path.stat().st_file_attributes
            hidden_mask = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
            if attrs & hidden_mask:
                return True
        except (OSError, AttributeError):
            pass
    return False


def _prepare_exclusions(root: Path, excluded_folders):
    """Separa le esclusioni tra nomi semplici di cartella e percorsi assoluti."""
    excluded_names = set()
    excluded_paths = set()
    for raw in excluded_folders or ():
        item = str(raw).strip()
        if not item:
            continue
        p = Path(item).expanduser()
        if p.is_absolute() or "/" in item or "\\" in item:
            target = p if p.is_absolute() else (root / p)
            try:
                excluded_paths.add(target.resolve())
            except OSError:
                excluded_paths.add(target)
        else:
            excluded_names.add(item.lower() if os.name == "nt" else item)
    return excluded_names, excluded_paths


def _is_excluded_dir(dir_path: Path, excluded_names, excluded_paths) -> bool:
    name_key = dir_path.name.lower() if os.name == "nt" else dir_path.name
    if name_key in excluded_names:
        return True
    if excluded_paths:
        try:
            resolved = dir_path.resolve()
        except OSError:
            resolved = dir_path
        if resolved in excluded_paths:
            return True
    return False


def find_duplicates(
    root: Path,
    progress=None,
    cancel=None,
    extensions=None,
    excluded_folders=None,
    ignore_hidden=False,
    ignore_dir_name=IGNORE_DIR_NAME,
):
    """
    Cerca i duplicati sotto `root` (escludendo la cartella di destinazione, link simbolici
    ed eventuali cartelle/file esclusi).
    """
    root = Path(root).resolve()
    dest_name = sanitize_ignore_dir_name(ignore_dir_name)
    ignore_dir = (root / dest_name).resolve()
    allowed_extensions = _normalize_extensions(extensions)
    excluded_names, excluded_paths = _prepare_exclusions(root, excluded_folders)
    excluded_paths.add(ignore_dir)

    # 1) elenco dei file ammessi con os.walk per potare subito le cartelle escluse.
    by_size = defaultdict(list)
    seen = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        _check(cancel)
        current_dir = Path(dirpath)

        kept_dirs = []
        for dname in dirnames:
            dpath = current_dir / dname
            try:
                if dpath.is_symlink():
                    continue
                if ignore_hidden and _is_hidden_or_system(dpath):
                    continue
                if _is_excluded_dir(dpath, excluded_names, excluded_paths):
                    continue
                kept_dirs.append(dname)
            except OSError:
                continue
        dirnames[:] = kept_dirs

        for fname in filenames:
            _check(cancel)
            p = current_dir / fname
            try:
                if p.is_symlink() or not p.is_file():
                    continue
                if ignore_hidden and _is_hidden_or_system(p):
                    continue
                if allowed_extensions is not None and p.suffix.lower() not in allowed_extensions:
                    continue
                by_size[p.stat().st_size].append(p)
            except OSError:
                continue
            seen += 1
            if progress and seen % 200 == 0:
                progress("scan", seen, 0)

    if progress:
        progress("scan", seen, 0)

    # 2) hash solo dei file ammessi che condividono la dimensione con almeno un altro.
    #    Scarto veloce: per i file più grandi di PARTIAL_MIN_SIZE si confrontano prima solo i
    #    primi PARTIAL_SIZE byte; chi ha un'impronta iniziale unica non può essere un duplicato
    #    e non viene letto per intero. Per dichiarare due file uguali conta sempre e solo
    #    l'impronta completa, quindi il risultato non cambia. L'avanzamento resta "hash":
    #    ogni file candidato fa avanzare il contatore una sola volta, scartato o letto.
    candidates = [p for paths in by_size.values() if len(paths) > 1 for p in paths]
    total = len(candidates)
    done = 0
    groups = []
    for size, paths in by_size.items():
        if len(paths) < 2:
            continue

        if size > PARTIAL_MIN_SIZE:
            by_head = defaultdict(list)
            for p in paths:
                _check(cancel)
                try:
                    by_head[partial_hash(p)].append(p)
                except OSError:
                    done += 1  # file non leggibile: lo saltiamo
                    if progress:
                        progress("hash", done, total)
            paths = []
            for group in by_head.values():
                if len(group) > 1:
                    paths.extend(group)  # inizio uguale: serve l'impronta completa
                else:
                    done += 1  # inizio unico: non può essere un duplicato
                    if progress:
                        progress("hash", done, total)

        by_hash = defaultdict(list)
        for p in paths:
            _check(cancel)
            try:
                by_hash[file_hash(p, cancel)].append(p)
            except OSError:
                pass
            done += 1
            if progress:
                progress("hash", done, total)
        groups.extend(sorted(g, key=sort_key) for g in by_hash.values() if len(g) > 1)

    groups.sort(key=lambda g: sort_key(g[0]))
    return groups


def unique_destination(ignore_dir: Path, name: str) -> Path:
    """Evita di sovrascrivere file con lo stesso nome già presenti nella cartella di destinazione."""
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


def apply_plan(
    root: Path,
    plan,
    copy_keep=True,
    progress=None,
    cancel=None,
    ignore_dir_name=IGNORE_DIR_NAME,
):
    """
    plan: lista di (keep, [duplicati]).
    Sposta i duplicati in <root>/<ignore_dir_name>; se copy_keep, copia lì anche il file tenuto.
    Ritorna (spostati, copiati, errori) con errori = lista di stringhe.
    """
    dest_name = sanitize_ignore_dir_name(ignore_dir_name)
    ignore_dir = Path(root) / dest_name
    total = sum(len(dups) + (1 if copy_keep else 0) for _, dups in plan)
    done = moved = copied = 0
    errors = []

    if plan:
        ignore_dir.mkdir(exist_ok=True)

    for keep, dups in plan:
        _check(cancel)
        if copy_keep:
            try:
                shutil.copy2(keep, unique_destination(ignore_dir, keep.name))
                copied += 1
            except OSError as e:
                errors.append(f"Copia di {keep}: {e}")
            done += 1
            if progress:
                progress("apply", done, total)
        for d in dups:
            _check(cancel)
            try:
                shutil.move(str(d), str(unique_destination(ignore_dir, d.name)))
                moved += 1
            except OSError as e:
                errors.append(f"Spostamento di {d}: {e}")
            done += 1
            if progress:
                progress("apply", done, total)

    return moved, copied, errors