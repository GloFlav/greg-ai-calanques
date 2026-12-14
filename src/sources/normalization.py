"""Transforme chaque fichier brut en Observation homogene."""

from pathlib import Path
from dataclasses import dataclass, field, asdict
from datetime import datetime
import json
import re
from email.utils import parsedate_to_datetime

from src.sources.ingestion import RawFile, parse_whatsapp_chat
from src.sources.transcription import transcribe_audio
from src.sources.vision import describe_image
from src.sources.pdf_extract import extract_pdf_text
from src.sources.email_parse import parse_eml, parse_mbox


@dataclass
class Observation:
    obs_id: str
    source_file: str
    source_type: str
    timestamp: str | None
    sender: str | None
    subject: str | None
    text: str
    meta: dict = field(default_factory=dict)


_MEDIA_TS_FULL = re.compile(r"(\d{4})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-(\d{2})")
_MEDIA_TS_DAY = re.compile(r"[-_](\d{4})(\d{2})(\d{2})[-_]")


def _media_ts(f: RawFile) -> str | None:
    """Horodatage reel d'un media WhatsApp, lu dans son nom (pas la date de copie du fichier)."""
    m = _MEDIA_TS_FULL.search(f.path.name)
    if m:
        y, mo, d, hh, mi, ss = map(int, m.groups())
        return datetime(y, mo, d, hh, mi, ss).isoformat()
    m = _MEDIA_TS_DAY.search(f.path.name)
    if m:
        y, mo, d = map(int, m.groups())
        return datetime(y, mo, d).isoformat()
    return None


def _norm_ts(raw: str | None) -> str | None:
    if not raw:
        return None
    return str(raw)


def normalize_whatsapp_text(f: RawFile, idx: int) -> list[Observation]:
    """Parse un fichier _chat.txt WhatsApp en N observations."""
    msgs = parse_whatsapp_chat(f.path)
    out: list[Observation] = []
    for i, m in enumerate(msgs):
        out.append(Observation(
            obs_id=f"wa-{idx}-{i}",
            source_file=f"{f.path.parent.name}/{f.path.name}",
            source_type="whatsapp",
            timestamp=_norm_ts(m.get("timestamp_raw")),
            sender=m.get("sender"),
            subject=None,
            text=m.get("text", ""),
        ))
    return out


def normalize_audio(f: RawFile, idx: int, context: str = "") -> Observation:
    text = transcribe_audio(f.path)
    return Observation(
        obs_id=f"audio-{idx}",
        source_file=str(f.path.name),
        source_type="audio",
        timestamp=_media_ts(f),
        sender=None,
        subject=None,
        text=f"[VOCAL TRANSCRIT] {text}",
        meta={"size_bytes": f.size_bytes},
    )


def normalize_image(f: RawFile, idx: int, context: str = "") -> Observation:
    descr = describe_image(f.path, context=context)
    return Observation(
        obs_id=f"img-{idx}",
        source_file=str(f.path.name),
        source_type="image",
        timestamp=_media_ts(f),
        sender=None,
        subject=None,
        text=f"[IMAGE DECRITE] {descr}",
        meta={"size_bytes": f.size_bytes},
    )


def normalize_pdf(f: RawFile, idx: int) -> Observation:
    content = extract_pdf_text(f.path, max_chars=6000)
    return Observation(
        obs_id=f"pdf-{idx}",
        source_file=str(f.path.name),
        source_type="pdf",
        timestamp=f.modified_at.isoformat() if f.modified_at else None,
        sender=None,
        subject=None,
        text=f"[PDF] {content[:5000]}",
        meta={"size_bytes": f.size_bytes},
    )


def normalize_email(f: RawFile, idx: int) -> Observation | None:
    parsed = parse_eml(f.path)
    if not parsed:
        return None
    return Observation(
        obs_id=f"mail-{idx}",
        source_file=str(f.path.name),
        source_type="email",
        timestamp=parsed.get("timestamp") or parsed.get("timestamp_raw"),
        sender=parsed.get("from"),
        subject=parsed.get("subject"),
        text=parsed.get("body", ""),
    )


def normalize_mbox(f: RawFile, idx: int) -> list[Observation]:
    """Un .mbox contient N mails. Un Observation par message."""
    msgs = parse_mbox(f.path)
    out: list[Observation] = []
    for i, m in enumerate(msgs):
        out.append(Observation(
            obs_id=f"mail-{idx}-{i}",
            source_file=f"{f.path.name}#msg{i}",
            source_type="email",
            timestamp=m.get("timestamp") or m.get("timestamp_raw"),
            sender=m.get("from"),
            subject=m.get("subject"),
            text=m.get("body", ""),
        ))
    return out


def normalize_text_file(f: RawFile, idx: int) -> Observation:
    try:
        content = f.path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        content = ""
    return Observation(
        obs_id=f"txt-{idx}",
        source_file=str(f.path.name),
        source_type="text",
        timestamp=f.modified_at.isoformat() if f.modified_at else None,
        sender=None,
        subject=None,
        text=content[:5000],
    )


def normalize_data_file(f: RawFile, idx: int) -> Observation:
    """CSV/JSON/XLSX. Pour CSV planning, on load en pandas et on resume."""
    try:
        import pandas as pd
        suffix = f.path.suffix.lower()
        if suffix == ".csv":
            df = pd.read_csv(f.path, sep=None, engine="python", nrows=400)
        elif suffix == ".tsv":
            df = pd.read_csv(f.path, sep="\t", nrows=200)
        elif suffix == ".xlsx":
            df = pd.read_excel(f.path, nrows=200)
        elif suffix == ".json":
            content = f.path.read_text(encoding="utf-8", errors="ignore")
            return Observation(
                obs_id=f"json-{idx}",
                source_file=str(f.path.name),
                source_type="data",
                timestamp=f.modified_at.isoformat() if f.modified_at else None,
                sender=None,
                subject=None,
                text=f"[JSON] {content[:5000]}",
            )
        else:
            return normalize_text_file(f, idx)

        # Table complete en CSV : le LLM doit pouvoir croiser chaque reservation.
        summary = (
            f"[DATA TABLE] colonnes={list(df.columns)} lignes={len(df)}\n"
            f"{df.to_csv(index=False, sep=';')}"
        )
        return Observation(
            obs_id=f"data-{idx}",
            source_file=str(f.path.name),
            source_type="data",
            timestamp=f.modified_at.isoformat() if f.modified_at else None,
            sender=None,
            subject=None,
            text=summary,
            meta={"columns": list(df.columns), "row_count": len(df)},
        )
    except Exception as e:
        return Observation(
            obs_id=f"data-{idx}",
            source_file=str(f.path.name),
            source_type="data",
            timestamp=f.modified_at.isoformat() if f.modified_at else None,
            sender=None,
            subject=None,
            text=f"[DATA ERROR: {e}]",
        )


def normalize_all(files: list[RawFile], verbose: bool = True) -> list[Observation]:
    observations: list[Observation] = []
    idx = 0
    for f in files:
        idx += 1
        if verbose:
            print(f"  [{idx}/{len(files)}] {f.kind:>8} {f.path.name}")
        if f.kind == "audio":
            observations.append(normalize_audio(f, idx))
        elif f.kind == "image":
            observations.append(normalize_image(f, idx))
        elif f.kind == "pdf":
            observations.append(normalize_pdf(f, idx))
        elif f.kind == "email":
            obs = normalize_email(f, idx)
            if obs:
                observations.append(obs)
        elif f.kind == "mbox":
            observations.extend(normalize_mbox(f, idx))
        elif f.kind == "data":
            observations.append(normalize_data_file(f, idx))
        elif f.kind == "text":
            if "_chat" in f.path.name.lower() or "whatsapp" in f.path.name.lower():
                observations.extend(normalize_whatsapp_text(f, idx))
            else:
                observations.append(normalize_text_file(f, idx))
    return _stable_ids(_dedupe_messages(observations))


def _dedupe_messages(observations: list[Observation]) -> list[Observation]:
    """Une meme discussion WhatsApp peut etre exportee deux fois (fichier seul et zip).

    Deux messages identiques (meme auteur, meme horodatage, meme texte) ne sont gardes qu'une fois.
    """
    seen: set[tuple] = set()
    out: list[Observation] = []
    for o in observations:
        if o.source_type == "whatsapp":
            key = (o.sender, o.timestamp, o.text)
            if key in seen:
                continue
            seen.add(key)
        out.append(o)
    return out


def _stable_ids(observations: list[Observation]) -> list[Observation]:
    """Identifiants derives du contenu (fichier, horodatage, auteur, texte).

    Un message garde le meme identifiant d'une analyse a l'autre, meme si de nouveaux
    fichiers ou messages arrivent : c'est ce qui permet l'analyse incrementale.
    """
    import hashlib
    counts: dict[str, int] = {}
    for o in observations:
        # Photo ou vocal : l'identifiant vient du fichier, pas de sa description. Une meilleure
        # transcription ne doit pas faire passer le vocal pour un nouveau message.
        basis = (f"{o.source_file}|{o.timestamp}" if o.source_type in {"audio", "image"}
                 else f"{o.source_file}|{o.timestamp}|{o.sender}|{o.text}")
        digest = hashlib.sha1(basis.encode("utf-8")).hexdigest()[:8]
        n = counts.get(digest, 0)
        counts[digest] = n + 1
        prefix = o.obs_id.split("-")[0]
        o.obs_id = f"{prefix}-{digest}" + (f"-{n}" if n else "")
    return observations


def save_observations_json(observations: list[Observation], out_path: str | Path) -> None:
    data = [asdict(o) for o in observations]
    Path(out_path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


_WA_TS_RE = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})[,\s]+(\d{1,2}):(\d{2})(?::(\d{2}))?")


def _parse_any_timestamp(ts: str | None) -> datetime | None:
    """Best-effort : essaie ISO, RFC2822, puis format WhatsApp FR DD/MM/YYYY HH:MM[:SS].
    Retourne toujours un datetime NAIF (sans tzinfo) pour permettre la comparaison."""
    if not ts:
        return None
    dt = None
    try:
        dt = datetime.fromisoformat(ts)
    except Exception:
        try:
            dt = parsedate_to_datetime(ts)
        except Exception:
            dt = None
    if dt is None:
        m = _WA_TS_RE.search(ts)
        if m:
            d, mo, y, hh, mm, ss = m.groups()
            y_int = int(y)
            if y_int < 100:
                y_int += 2000
            try:
                dt = datetime(y_int, int(mo), int(d), int(hh), int(mm), int(ss or 0))
            except Exception:
                dt = None
    if dt is not None and dt.tzinfo is not None:
        dt = dt.replace(tzinfo=None)
    return dt


def filter_recent(
    observations: list[Observation],
    since: datetime,
    keep_untimestamped_types: set[str] | None = None,
) -> list[Observation]:
    """Garde les observations recentes (>= since) + les types sans timestamp pertinent
    comme les CSV planning et PDFs de reference."""
    keep_untimestamped_types = keep_untimestamped_types or {"data", "pdf"}
    out: list[Observation] = []
    for o in observations:
        dt = _parse_any_timestamp(o.timestamp)
        if dt is None:
            if o.source_type in keep_untimestamped_types:
                out.append(o)
            continue
        if dt >= since:
            out.append(o)
    return out
