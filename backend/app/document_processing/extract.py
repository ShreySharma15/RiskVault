"""Safe document text extraction adapters. File execution is never performed."""
from pathlib import Path
from typing import BinaryIO

MAX_BYTES = 25 * 1024 * 1024


def extract_text(filename: str, stream: BinaryIO) -> str:
    suffix = Path(filename).suffix.lower()
    data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Document exceeds 25 MB limit")
    if suffix == ".txt":
        return data.decode("utf-8", errors="replace")
    if suffix == ".pdf":
        import fitz
        with fitz.open(stream=data, filetype="pdf") as doc:
            text = "\n".join(page.get_text() for page in doc)
            if text.strip():
                return text
        # OCR adapter can be added behind this boundary for image-only PDFs.
        return ""
    if suffix == ".docx":
        from docx import Document
        import io
        doc = Document(io.BytesIO(data))
        return "\n".join(p.text for p in doc.paragraphs)
    if suffix == ".xlsx":
        from openpyxl import load_workbook
        import io
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        return "\n".join(" | ".join(str(c) if c is not None else "" for c in row) for ws in wb for row in ws.iter_rows(values_only=True))
    raise ValueError("Unsupported document type")
