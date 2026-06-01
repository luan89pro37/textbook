from __future__ import annotations

import io
from typing import Optional

from pypdf import PdfReader, PdfWriter


def split_pdf_by_pages(source_pdf: bytes, start_page: int, end_page: int) -> bytes:
    """Return a PDF (bytes) containing pages start_page..end_page (1-based, inclusive).

    Raises ValueError for invalid ranges or empty PDFs.
    """
    reader = PdfReader(io.BytesIO(source_pdf))
    total = len(reader.pages)
    start = max(1, int(start_page))
    end = min(total, int(end_page))
    if total == 0:
        raise ValueError("Source PDF has no pages")
    if start > end:
        raise ValueError(f"Invalid page range {start}-{end} for PDF with {total} pages")

    writer = PdfWriter()
    for idx in range(start - 1, end):
        writer.add_page(reader.pages[idx])

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
