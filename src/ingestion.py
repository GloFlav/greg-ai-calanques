"""Parse le zip export Calanques & Co, liste tous les fichiers par type."""

from pathlib import Path
import zipfile
import re
from dataclasses import dataclass, field
from datetime import datetime


AUDIO_EXTS = {".mp3", ".ogg", ".opus", ".m4a", ".wav", ".amr", ".aac"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif"}
PDF_EXTS = {".pdf"}
EMAIL_EXTS = {".eml", ".msg"}
MBOX_EXTS = {".mbox"}
TEXT_EXTS = {".txt", ".md"}
DATA_EXTS = {".csv", ".json", ".xlsx", ".tsv"}


@dataclass
class RawFile:
    path: Path
    ext: str
    size_bytes: int
    kind: str
    modified_at: datetime | None = None


def kind_of(ext: str) -> str:
    ext = ext.lower()
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in IMAGE_EXTS:
        return "image"
    if ext in PDF_EXTS:
        return "pdf"
    if ext in EMAIL_EXTS:
        return "email"
    if ext in MBOX_EXTS:
        return "mbox"
    if ext in TEXT_EXTS:
        return "text"
    if ext in DATA_EXTS:
        return "data"
    return "other"


def extract_zip(zip_path: str | Path, target_dir: str | Path) -> Path:
    zip_path = Path(zip_path)
    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as z:
        z.extractall(target_dir)
    return target_dir


def extract_nested_zips(root: str | Path, max_depth: int = 3) -> int:
    """Extrait recursivement tous les .zip trouves sous root.
    Chaque zip est extrait dans un dossier du meme nom (sans l'extension).
    Idempotent : si le dossier cible existe deja, on skip.
    Retourne le nombre de zips extraits durant l'appel.
    """
    root = Path(root)
    extracted = 0
    for _ in range(max_depth):
        found = False
        for zip_path in list(root.rglob("*.zip")):
            if not zip_path.is_file():
                continue
            target = zip_path.with_suffix("")
            if target.exists() and any(target.iterdir()):
                continue
            try:
                target.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(zip_path, "r") as z:
                    z.extractall(target)
                extracted += 1
                found = True
            except Exception:
                continue
        if not found:
            break
    return extracted


def list_files(root: str | Path) -> list[RawFile]:
    root = Path(root)
    files: list[RawFile] = []
    for p in root.rglob("*"):
        if p.is_file() and not p.name.startswith("."):
            try:
                mt = datetime.fromtimestamp(p.stat().st_mtime)
            except Exception:
                mt = None
            files.append(RawFile(
                path=p,
                ext=p.suffix.lower(),
                size_bytes=p.stat().st_size,
                kind=kind_of(p.suffix),
                modified_at=mt,
            ))
    return files


_FILENAME_DATE_PATTERNS = [
    re.compile(r"(\d{4})-(\d{2})-(\d{2})"),
    re.compile(r"[-_](\d{4})(\d{2})(\d{2})[-_]"),
]


def extract_date_from_filename(name: str) -> datetime | None:
    """Essaie d'extraire une date (annee-mois-jour) depuis un nom de fichier WhatsApp.
    Formats supportes : PHOTO-2026-12-09-xx, IMG-20261209-WA0001, PTT-20261205-WA0001.
    """
    for pat in _FILENAME_DATE_PATTERNS:
        m = pat.search(name)
        if m:
            y, mo, d = m.groups()
            try:
                return datetime(int(y), int(mo), int(d))
            except Exception:
                continue
    return None


def filter_files_by_filename_date(
    files: list[RawFile],
    since: datetime,
    keep_kinds_without_date: set[str] | None = None,
) -> list[RawFile]:
    """Pre-filtre les fichiers dont le NOM contient une date anterieure a `since`.
    Les fichiers dont on n'arrive pas a extraire une date du nom sont conserves
    (ils seront filtres plus tard sur leur timestamp de contenu).
    """
    keep_kinds_without_date = keep_kinds_without_date or {
        "data", "pdf", "email", "mbox", "text"
    }
    out: list[RawFile] = []
    for f in files:
        dt = extract_date_from_filename(f.path.name)
        if dt is None or f.kind == "audio":
            # Les vocaux sont transcrits en local (gratuit) : on les garde tous, les anciens servent de contexte.
            out.append(f)
            continue
        if dt >= since:
            out.append(f)
    return out


def summarize_inventory(files: list[RawFile]) -> dict:
    by_kind: dict[str, int] = {}
    total_bytes = 0
    for f in files:
        by_kind[f.kind] = by_kind.get(f.kind, 0) + 1
        total_bytes += f.size_bytes
    return {
        "total_files": len(files),
        "total_mb": round(total_bytes / (1024 * 1024), 2),
        "by_kind": by_kind,
    }


_WHATSAPP_MSG_RE = re.compile(
    r"^\[?(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}[,\s]+\d{1,2}:\d{2}(?::\d{2})?)\]?\s*[-–]?\s*([^:]+):\s*(.*)$"
)


def parse_whatsapp_chat(txt_path: Path) -> list[dict]:
    """Parse un export WhatsApp texte en liste de messages."""
    messages: list[dict] = []
    current: dict | None = None
    try:
        content = txt_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []
    for raw_line in content.splitlines():
        line = raw_line.strip("‎").rstrip()
        m = _WHATSAPP_MSG_RE.match(line)
        if m:
            if current is not None:
                messages.append(current)
            ts_raw, sender, text = m.group(1), m.group(2).strip(), m.group(3).strip()
            current = {
                "timestamp_raw": ts_raw,
                "sender": sender,
                "text": text,
                "source_file": str(txt_path),
            }
        else:
            if current is not None and line:
                current["text"] += "\n" + line
    if current is not None:
        messages.append(current)
    return messages
