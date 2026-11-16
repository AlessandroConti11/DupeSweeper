
"""
Logica di Dedupe, indipendente dall'interfaccia (usata dalla GUI).
 
- find_duplicates(): trova gruppi di file con contenuto identico
- apply_plan():     sposta i duplicati in <root>/.ignore (e copia il file tenuto)
"""
 
import hashlib
import shutil
from collections import defaultdict
from pathlib import Path
 
IGNORE_DIR_NAME = ".ignore"
CHUNK_SIZE = 1024 * 1024  # 1 MiB
 
 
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
 
 
def sort_key(p: Path):
    """Criterio per scegliere quale file tenere: path più corto, poi ordine alfabetico."""
    return (len(p.parts), str(p).lower())
 
 
def find_duplicates(root: Path, progress=None, cancel=None):
    """
    Cerca i duplicati sotto `root` (escludendo .ignore e i link simbolici).
 
    progress(stage, done, total): stage = "scan" (total sconosciuto = 0) oppure "hash".
    cancel(): ritorna True se l'utente ha chiesto di annullare.
    Ritorna una lista di gruppi; ogni gruppo è una lista di Path ordinata con sort_key
    (il primo è il candidato da tenere).
    """
    root = Path(root)
    ignore_dir = root / IGNORE_DIR_NAME
 
    # 1) elenco file, raggruppati per dimensione
    by_size = defaultdict(list)
    seen = 0
    for p in root.rglob("*"):
        _check(cancel)
        try:
            if p.is_symlink() or not p.is_file():
                continue
            if ignore_dir in p.parents:
                continue
            by_size[p.stat().st_size].append(p)
        except OSError:
            continue
        seen += 1
        if progress and seen % 200 == 0:
            progress("scan", seen, 0)
    if progress:
        progress("scan", seen, 0)
 
    # 2) hash solo dei file che condividono la dimensione con almeno un altro
    candidates = [p for paths in by_size.values() if len(paths) > 1 for p in paths]
    total = len(candidates)
    done = 0
    groups = []
    for paths in by_size.values():
        if len(paths) < 2:
            continue
        by_hash = defaultdict(list)
        for p in paths:
            _check(cancel)
            try:
                by_hash[file_hash(p, cancel)].append(p)
            except OSError:
                pass  # file non leggibile: lo saltiamo
            done += 1
            if progress:
                progress("hash", done, total)
        groups.extend(sorted(g, key=sort_key) for g in by_hash.values() if len(g) > 1)
 
    groups.sort(key=lambda g: sort_key(g[0]))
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
 
 
def apply_plan(root: Path, plan, copy_keep=True, progress=None, cancel=None):
    """
    plan: lista di (keep, [duplicati]).
    Sposta i duplicati in <root>/.ignore; se copy_keep, copia lì anche il file tenuto.
    Ritorna (spostati, copiati, errori) con errori = lista di stringhe.
    """
    ignore_dir = Path(root) / IGNORE_DIR_NAME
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
 