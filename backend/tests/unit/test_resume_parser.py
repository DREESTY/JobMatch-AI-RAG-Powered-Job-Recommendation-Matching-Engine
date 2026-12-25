import io

import pytest
from pypdf import PdfReader, PdfWriter

from app.core.errors import UnprocessableError, UnsupportedFileError
from app.resume.parser import extract_text
from app.utils.text import clean_text
from tests.builders import make_docx, make_pdf


def test_extracts_text_from_pdf():
    text = extract_text("cv.pdf", make_pdf())
    assert "PRIYA SHARMA" in text
    assert "- Built Tableau dashboards used by 40 store managers every week." in text


def test_extracts_paragraphs_and_tables_from_docx():
    text = extract_text("cv.DOCX", make_docx(table=[["Language", "Hindi"], ["Tool", "Looker"]]))
    assert "Data Analyst, Acme Retail" in text
    assert "Tool | Looker" in text


def test_rejects_unsupported_extension():
    with pytest.raises(UnsupportedFileError, match="PDF or DOCX"):
        extract_text("cv.txt", b"plain text resume")


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("cv.pdf", b"", "empty"),
        ("cv.pdf", b"this is not a pdf", "valid PDF"),
        ("cv.docx", make_pdf(), "valid DOCX"),
        ("cv.docx", b"PK\x03\x04 broken archive", "could not be read"),
        ("cv.pdf", b"%PDF-1.7\ngarbage", "could not be read"),
    ],
)
def test_rejects_malformed_files(name, content, message):
    with pytest.raises(UnprocessableError, match=message):
        extract_text(name, content)


def test_reports_documents_without_text():
    with pytest.raises(UnprocessableError, match="Scanned or image-only"):
        extract_text("scan.pdf", make_pdf(lines=[]))


def test_reports_password_protected_pdf():
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf())))
    writer.encrypt("secret", algorithm="RC4-128")
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(UnprocessableError, match="password protected"):
        extract_text("locked.pdf", buffer.getvalue())


def test_clean_text_normalises_bullets_hyphenation_and_whitespace():
    raw = "Skills\r\n•  Python\t and   SQL\u200b\n\n\n\nImple-\nmented ﬁlters"
    assert clean_text(raw) == "Skills\n- Python and SQL\n\nImplemented filters"
