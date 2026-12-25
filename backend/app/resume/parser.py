"""Turn an uploaded PDF or DOCX file into clean text."""

import io
import logging
import zipfile
from pathlib import PurePath

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from app.core.errors import UnprocessableError, UnsupportedFileError
from app.utils.text import clean_text

logger = logging.getLogger(__name__)

MIN_TEXT_LENGTH = 50
MAX_PDF_PAGES = 30
MAX_DOCX_UNCOMPRESSED = 50 * 1024 * 1024


def detect_format(filename: str, content: bytes) -> str:
    """Identify the format from the extension and confirm it from the file signature."""
    extension = PurePath(filename).suffix.lower()
    if extension not in {".pdf", ".docx"}:
        raise UnsupportedFileError("Unsupported file type. Upload a PDF or DOCX resume.")
    if not content:
        raise UnprocessableError("The uploaded file is empty.")
    # Some PDF generators put a few bytes in front of the header.
    if extension == ".pdf" and b"%PDF-" in content[:1024]:
        return "pdf"
    if extension == ".docx" and content.startswith(b"PK"):
        return "docx"
    raise UnprocessableError(
        f"The file does not look like a valid {extension[1:].upper()} document."
    )


def extract_text(filename: str, content: bytes) -> str:
    file_format = detect_format(filename, content)
    try:
        raw = _pdf_text(content) if file_format == "pdf" else _docx_text(content)
    except UnprocessableError:
        raise
    except Exception as exc:  # third-party parsers raise many types on corrupt input
        logger.warning("Could not parse %s resume: %s", file_format, type(exc).__name__)
        raise UnprocessableError(
            "The document could not be read. It may be corrupt; try exporting it again."
        ) from exc

    text = clean_text(raw)
    if len(text) < MIN_TEXT_LENGTH:
        raise UnprocessableError(
            "Almost no text was found in the document. Scanned or image-only resumes are not "
            "supported; upload a text-based PDF or DOCX."
        )
    return text


def _pdf_text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    if reader.is_encrypted and not reader.decrypt(""):
        raise UnprocessableError("The PDF is password protected. Remove the password and retry.")
    if len(reader.pages) > MAX_PDF_PAGES:
        raise UnprocessableError(f"The PDF has more than {MAX_PDF_PAGES} pages.")
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _docx_text(content: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > MAX_DOCX_UNCOMPRESSED:
            raise UnprocessableError("The DOCX file is too large once unpacked.")
    lines: list[str] = []
    for block in Document(io.BytesIO(content)).iter_inner_content():
        if isinstance(block, Paragraph):
            is_list = block.style is not None and (block.style.name or "").startswith("List")
            lines.append(f"- {block.text}" if is_list and block.text.strip() else block.text)
        elif isinstance(block, Table):
            # Many resume templates are laid out as tables; merged cells repeat.
            for row in block.rows:
                cells = dict.fromkeys(c.text.strip() for c in row.cells if c.text.strip())
                lines.append(" | ".join(cells))
    return "\n".join(lines)
