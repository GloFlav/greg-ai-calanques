"""Parse des mails EML et MBOX en structure exploitable."""

from pathlib import Path
from email import policy
from email.parser import BytesParser
from email.message import Message
from email.utils import parsedate_to_datetime
import mailbox


def _decode_header(value) -> str:
    """Decode les en-tetes MIME (=?utf-8?q?...?=) en texte lisible."""
    from email.header import decode_header, make_header
    try:
        return str(make_header(decode_header(str(value or ""))))
    except Exception:
        return str(value or "")


def _extract_pdf_attachments(msg) -> list[str]:
    """Extrait le texte des PDFs attaches a un email via pypdf."""
    extracted: list[str] = []
    if not msg.is_multipart():
        return extracted
    try:
        from pypdf import PdfReader
        import io
    except ImportError:
        return extracted

    for part in msg.walk():
        ctype = part.get_content_type()
        if ctype != "application/pdf":
            continue
        fname = part.get_filename() or "attachment.pdf"
        try:
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            reader = PdfReader(io.BytesIO(payload))
            parts_text = []
            for page in reader.pages:
                try:
                    parts_text.append(page.extract_text() or "")
                except Exception:
                    continue
            text = "\n".join(parts_text).strip()
            if text:
                extracted.append(f"[PIECE JOINTE PDF: {fname}]\n{text[:3000]}")
        except Exception:
            continue
    return extracted


def _extract_message(msg) -> dict:
    """Extrait un dict exploitable depuis un objet email.Message, PDFs attaches inclus."""
    body_text = ""
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            if ctype == "text/plain":
                try:
                    body_text += part.get_content() + "\n"
                except Exception:
                    try:
                        payload = part.get_payload(decode=True)
                        if payload:
                            body_text += payload.decode("utf-8", errors="ignore") + "\n"
                    except Exception:
                        pass
        if not body_text:
            for part in msg.walk():
                if part.get_content_type() == "text/html":
                    try:
                        body_text += part.get_content() + "\n"
                    except Exception:
                        pass
    else:
        try:
            body_text = msg.get_content()
        except Exception:
            try:
                payload = msg.get_payload(decode=True)
                body_text = payload.decode("utf-8", errors="ignore") if payload else ""
            except Exception:
                body_text = ""

    # Extraire PDFs attaches
    pdf_texts = _extract_pdf_attachments(msg)
    if pdf_texts:
        body_text = (body_text or "").strip() + "\n\n" + "\n\n".join(pdf_texts)

    ts_raw = msg.get("Date", "")
    try:
        dt = parsedate_to_datetime(ts_raw) if ts_raw else None
    except Exception:
        dt = None

    return {
        "from": _decode_header(msg.get("From", "")),
        "to": _decode_header(msg.get("To", "")),
        "subject": _decode_header(msg.get("Subject", "")),
        "timestamp_raw": ts_raw,
        "timestamp": dt.isoformat() if dt else None,
        "body": (body_text or "").strip()[:8000],
    }


def parse_eml(eml_path: str | Path) -> dict | None:
    eml_path = Path(eml_path)
    if not eml_path.exists():
        return None
    try:
        with open(eml_path, "rb") as f:
            msg = BytesParser(policy=policy.default).parse(f)
    except Exception:
        return None
    result = _extract_message(msg)
    result["source_file"] = str(eml_path)
    return result


def parse_mbox(mbox_path: str | Path) -> list[dict]:
    """Parse un fichier .mbox et retourne la liste de tous les messages."""
    mbox_path = Path(mbox_path)
    if not mbox_path.exists():
        return []
    results: list[dict] = []
    try:
        box = mailbox.mbox(str(mbox_path))
    except Exception:
        return []
    try:
        for i, msg in enumerate(box):
            try:
                data = _extract_message(msg)
                data["source_file"] = f"{mbox_path.name}#msg{i}"
                data["mbox_index"] = i
                results.append(data)
            except Exception:
                continue
    finally:
        try:
            box.close()
        except Exception:
            pass
    return results
