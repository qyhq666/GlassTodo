"""One-time merge of the former independent week and month Markdown files."""
from collections import Counter
from datetime import date, datetime

from tasks import Checklist, Period, atomic_write, parse_items


def merge_legacy(data, *, on_error=None):
    """Use the last editing day if in range. Back up originals before merging."""
    archive = data / "backup-before-sync"
    for mode in ("weekly", "monthly"):
        for src in sorted((data / mode).glob("*.md")):
            try:
                _merge_file(data, archive, mode, src)
            except (OSError, ValueError, OverflowError):
                if on_error is None:
                    raise
                on_error(src)
    return archive


def _merge_file(data, archive, mode, src):
    start = date.fromisoformat(src.stem + ("-01" if mode == "monthly" else ""))
    edited = datetime.fromtimestamp(src.stat().st_mtime).date()
    day = edited if Period.containing(mode, edited).start == start else start
    raw = src.read_bytes()
    incoming = parse_items(src, raw)
    book = Checklist(data, day)
    target = archive / mode / src.name
    backup_day = archive / "daily" / book.path.name
    if book.original is not None and not backup_day.exists():
        atomic_write(backup_day, book.original)
    if target.exists() and target.read_bytes() != raw:
        raise FileExistsError(f"{src.name} 与旧备份不同，未覆盖")
    if not target.exists():
        atomic_write(target, raw)
    # Preserve deliberate duplicates within a list, but avoid reimporting
    # identical copies from other views or after an interrupted upgrade.
    remaining = Counter(book.items)
    merged = book.items.copy()
    for item in incoming:
        if remaining[item]:
            remaining[item] -= 1
        else:
            merged.append(item)
    if merged != book.items:
        book.save(merged)
    if src.read_bytes() != raw or target.read_bytes() != raw:
        raise FileExistsError(f"{src.name} 在合并期间发生变化")
    src.replace(target)
