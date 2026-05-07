"""PDF parsing.

Primary path: ``docling`` (preserves section structure, tables, math).
Fallback: ``pymupdf`` (faster, less structure).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ragcore.logging import get_logger

log = get_logger(__name__)


@dataclass(slots=True)
class ParsedSection:
    title: str
    level: int  # 1..6
    text: str
    path: list[str]  # ["3. Methods", "3.2 Training"]


@dataclass(slots=True)
class ParsedDocument:
    full_text: str
    sections: list[ParsedSection]
    parser: str  # "docling" or "pymupdf"
    n_pages: int


def parse_pdf(path: Path | bytes, *, prefer: str = "docling") -> ParsedDocument:
    """Parse a PDF file or bytes; pick the best available parser."""
    if prefer == "docling":
        try:
            return _parse_with_docling(path)
        except Exception as e:
            log.warning("docling.failed_fallback_to_pymupdf", error=str(e))
    return _parse_with_pymupdf(path)


def _parse_with_docling(path: Path | bytes) -> ParsedDocument:
    """Structure-aware parsing via docling."""
    from docling.document_converter import DocumentConverter

    if isinstance(path, bytes):
        # docling needs a path; write to a temp file.
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(path)
            p = Path(f.name)
    else:
        p = path

    converter = DocumentConverter()
    result = converter.convert(str(p))
    doc = result.document

    sections: list[ParsedSection] = []
    path_stack: list[str] = []
    for item, level in doc.iterate_items(with_groups=False):  # type: ignore[attr-defined]
        # docling exposes ``DocItemLabel`` with section_header / paragraph / etc.
        label = getattr(item, "label", None)
        text = getattr(item, "text", "") or ""
        if not text:
            continue
        if label and "section_header" in str(label).lower():
            heading_level = max(1, min(6, level + 1))
            path_stack = path_stack[: heading_level - 1] + [text.strip()]
            sections.append(
                ParsedSection(title=text.strip(), level=heading_level, text="", path=list(path_stack))
            )
        else:
            if not sections:
                sections.append(ParsedSection(title="", level=1, text=text, path=[]))
            else:
                sections[-1] = ParsedSection(
                    title=sections[-1].title,
                    level=sections[-1].level,
                    text=(sections[-1].text + "\n\n" + text).strip(),
                    path=sections[-1].path,
                )

    full_text = doc.export_to_markdown()
    n_pages = getattr(doc, "num_pages", lambda: 0)() if callable(getattr(doc, "num_pages", None)) else 0
    return ParsedDocument(full_text=full_text, sections=sections, parser="docling", n_pages=n_pages)


def _parse_with_pymupdf(path: Path | bytes) -> ParsedDocument:
    import fitz  # pymupdf

    if isinstance(path, bytes):
        doc = fitz.open(stream=path, filetype="pdf")
    else:
        doc = fitz.open(str(path))

    sections: list[ParsedSection] = []
    full_chunks: list[str] = []
    current_path: list[str] = []
    for page in doc:
        text = page.get_text("text")
        full_chunks.append(text)
        # crude heading detection: short bold lines at start of blocks
        for line in text.splitlines():
            stripped = line.strip()
            if 4 <= len(stripped) <= 80 and stripped[:1].isupper() and stripped.endswith(":") is False:
                # skip — too noisy as a heuristic. Instead just treat the whole page as one chunk.
                pass
        sections.append(ParsedSection(title="", level=1, text=text, path=list(current_path)))
    full_text = "\n\n".join(full_chunks)
    return ParsedDocument(full_text=full_text, sections=sections, parser="pymupdf", n_pages=len(doc))
