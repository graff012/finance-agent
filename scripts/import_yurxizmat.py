"""Import official public templates from Uzbekistan's Ministry of Justice portal (yurxizmat.uz).

Usage:
    .venv/bin/python scripts/import_yurxizmat.py 120 25 2403 831 2593 2474
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import httpx
from docx import Document

OUT_DIR = Path(__file__).resolve().parent.parent / "templates" / "yurxizmat"


def fetch_yurxizmat_doc(doc_id: int, lang: str = "ru") -> tuple[str, list[str]]:
    url = f"https://yurxizmat.uz/{lang}/document/{doc_id}"
    with httpx.Client(timeout=20.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
        resp = client.get(url)
        resp.raise_for_status()
        html = resp.text

    title_m = re.search(r"<h1[^>]*>(.*?)</h1>", html, flags=re.S)
    title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", title_m.group(1))).strip() if title_m else f"yurxizmat_{doc_id}"

    # Extract main preview body between PDF button and 'Часто используют'
    cleaned = re.sub(r"<script.*?</script>|<style.*?</style>", "", html, flags=re.S)
    text = re.sub(r"<[^>]+>", "\n", cleaned)
    text = re.sub(r"[ \t]+", " ", text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    start_idx = 0
    for idx, ln in enumerate(lines):
        if ln == "PDF":
            start_idx = idx + 1
            break
    end_idx = len(lines)
    for idx in range(start_idx, len(lines)):
        if "Часто используют" in lines[idx] or "Отзывы и оценки" in lines[idx] or "Ko‘p foydalaniladi" in lines[idx]:
            end_idx = idx
            break

    body_lines = lines[start_idx:end_idx]
    return title, body_lines


def save_as_docx(doc_id: int, title: str, lines: list[str], lang: str = "ru") -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(f"Source: https://yurxizmat.uz/{lang}/document/{doc_id} (Ministry of Justice of Uzbekistan)")
    for ln in lines:
        doc.add_paragraph(ln)
    out_path = OUT_DIR / f"yurxizmat_{lang}_{doc_id}.docx"
    doc.save(out_path)
    return out_path


def main() -> None:
    ids = [int(a) for a in sys.argv[1:] if a.isdigit()] or [120, 25, 831, 2593, 2474]
    for doc_id in ids:
        try:
            title, lines = fetch_yurxizmat_doc(doc_id, lang="ru")
            path = save_as_docx(doc_id, title, lines, lang="ru")
            print(f"[OK] {doc_id}: {title} -> {path} ({len(lines)} lines)")
        except Exception as exc:
            print(f"[ERR] {doc_id}: {exc}")


if __name__ == "__main__":
    main()
