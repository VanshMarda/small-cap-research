"""Turn a filed document into one text file per page, which is what stage workers search, read
and cite (`D:<doc_id>#p<page>`). Pages with almost no text (scans) are OCR'd with tesseract and
marked `ocr` so their numbers are treated as lower confidence."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from bs4 import BeautifulSoup

from .. import paths
from ..util import write_json

OCR_MIN_CHARS = 60
OCR_MAX_PAGES = 150


def page_count(pdf: Path) -> int:
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, timeout=60).stdout
    m = re.search(r"Pages:\s+(\d+)", out)
    return int(m.group(1)) if m else 0


def _pdftotext(pdf: Path) -> list[str]:
    res = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(pdf), "-"], capture_output=True, timeout=600)
    text = res.stdout.decode("utf-8", errors="replace")
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    return pages


def _ocr_page(pdf: Path, page: int) -> str:
    if not shutil.which("tesseract") or not shutil.which("pdftoppm"):
        return ""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td) / "p"
        subprocess.run(["pdftoppm", "-r", "200", "-f", str(page), "-l", str(page), "-png", str(pdf), str(base)], capture_output=True, timeout=120)
        imgs = sorted(Path(td).glob("p*.png"))
        if not imgs:
            return ""
        res = subprocess.run(["tesseract", str(imgs[0]), "-", "--psm", "6"], capture_output=True, timeout=180)
        return res.stdout.decode("utf-8", errors="replace")


def extract_pdf(key: str, doc_id: str, pdf: Path, ocr: bool = True) -> dict:
    out_dir = paths.text_dir(key, doc_id)
    pages = _pdftotext(pdf)
    n = max(len(pages), page_count(pdf))
    ocr_pages: list[int] = []
    for i in range(n):
        txt = pages[i] if i < len(pages) else ""
        if ocr and len(txt.strip()) < OCR_MIN_CHARS and len(ocr_pages) < OCR_MAX_PAGES:
            o = _ocr_page(pdf, i + 1)
            if len(o.strip()) > len(txt.strip()):
                txt = o
                ocr_pages.append(i + 1)
        (out_dir / f"page_{i + 1:04d}.txt").write_text(txt)
    meta = {"doc_id": doc_id, "pages": n, "ocr_pages": ocr_pages, "chars": sum(len(p) for p in pages)}
    write_json(out_dir / "meta.json", meta)
    return meta


def extract_html(key: str, doc_id: str, html_file: Path) -> dict:
    """Rating rationales and web captures are HTML; they become a single 'page'."""
    soup = BeautifulSoup(html_file.read_text(errors="replace"), "lxml")
    for t in soup(["script", "style", "nav", "footer", "header"]):
        t.decompose()
    text = re.sub(r"\n\s*\n+", "\n\n", soup.get_text("\n"))
    out_dir = paths.text_dir(key, doc_id)
    (out_dir / "page_0001.txt").write_text(text)
    meta = {"doc_id": doc_id, "pages": 1, "ocr_pages": [], "chars": len(text)}
    write_json(out_dir / "meta.json", meta)
    return meta


def extract_text_file(key: str, doc_id: str, src: Path) -> dict:
    out_dir = paths.text_dir(key, doc_id)
    text = src.read_text(errors="replace")
    (out_dir / "page_0001.txt").write_text(text)
    meta = {"doc_id": doc_id, "pages": 1, "ocr_pages": [], "chars": len(text)}
    write_json(out_dir / "meta.json", meta)
    return meta


def read_page(key: str, doc_id: str, page: int) -> str:
    f = paths.docs_dir(key) / "text" / doc_id / f"page_{page:04d}.txt"
    return f.read_text() if f.exists() else ""


def doc_pages(key: str, doc_id: str) -> int:
    meta = paths.docs_dir(key) / "text" / doc_id / "meta.json"
    if not meta.exists():
        return 0
    import json
    return json.loads(meta.read_text()).get("pages", 0)
