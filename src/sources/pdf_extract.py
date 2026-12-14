"""Extraction de texte depuis PDFs."""

from pathlib import Path
from pypdf import PdfReader


def extract_pdf_text(pdf_path: str | Path, max_chars: int = 8000) -> str:
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        return ""
    try:
        reader = PdfReader(str(pdf_path))
        parts: list[str] = []
        total_len = 0
        for i, page in enumerate(reader.pages):
            try:
                t = page.extract_text() or ""
            except Exception:
                t = ""
            if not t:
                continue
            parts.append(f"--- Page {i + 1} ---\n{t}")
            total_len += len(t)
            if total_len >= max_chars:
                break
        return "\n\n".join(parts)[:max_chars]
    except Exception as e:
        return f"[PDF ERROR: {e}]"
