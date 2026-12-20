"""Extract study documents, split them into chunks, and find useful passages."""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from typing import Any


SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".docx"}

_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for",
    "from", "how", "i", "in", "is", "it", "of", "on", "or", "that",
    "the", "this", "to", "what", "when", "where", "which", "with", "you",
}


def extract_document_pages(filename: str, file_bytes: bytes) -> list[dict[str, Any]]:
    """Extract text from a PDF, DOCX, TXT, or Markdown file."""

    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise ValueError(f"Unsupported document type. Choose one of: {allowed}")
    if not file_bytes:
        raise ValueError("The uploaded document is empty")

    if extension == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError(
                "Install PDF support with: python -m pip install pypdf"
            ) from exc

        try:
            reader = PdfReader(BytesIO(file_bytes))
            if reader.is_encrypted:
                raise ValueError("This PDF is password-protected and cannot be read")
            pages = [
                {"page": index + 1, "text": page.extract_text() or ""}
                for index, page in enumerate(reader.pages)
            ]
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Could not read this PDF file") from exc

    elif extension == ".docx":
        try:
            from docx import Document
        except ImportError as exc:
            raise RuntimeError(
                "Install Word document support with: "
                "python -m pip install python-docx"
            ) from exc

        try:
            document = Document(BytesIO(file_bytes))
            paragraphs = [paragraph.text for paragraph in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    paragraphs.append(" | ".join(cell.text for cell in row.cells))
            pages = [{"page": None, "text": "\n".join(paragraphs)}]
        except Exception as exc:
            raise ValueError("Could not read this Word document") from exc

    else:
        try:
            text = file_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("This text file must use UTF-8 encoding") from exc
        pages = [{"page": None, "text": text}]

    if not any(str(page["text"]).strip() for page in pages):
        if extension == ".pdf":
            raise ValueError(
                "No selectable text was found in this PDF. Scanned-image PDFs "
                "need OCR before LearnLoop can read them."
            )
        raise ValueError("No readable text was found in this document")

    return pages


def _clean_pdf_text(text: str) -> str:
    """Replace broken PDF glyph bullets/control chars with clean readable text."""
    # Common Private-Use-Area / broken box glyphs from PDFs
    cleaned = re.sub(r"[\uf000-\uf8ff□■▪▸‣]+", " • ", text)
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", cleaned)
    cleaned = re.sub(r"\s*•\s*", " • ", cleaned)
    cleaned = re.sub(r"(?:•\s*){2,}", "• ", cleaned)
    return " ".join(cleaned.split()).strip(" •")


def chunk_document(
    pages: list[dict[str, Any]],
    source_name: str,
    *,
    chunk_size: int = 1200,
    overlap: int = 150,
) -> list[dict[str, Any]]:
    """Split extracted text into overlapping chunks while keeping source data."""

    if chunk_size < 100:
        raise ValueError("chunk_size must be at least 100 characters")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be at least 0 and smaller than chunk_size")

    safe_source_name = Path(source_name).name or "study-material"
    chunks: list[dict[str, Any]] = []

    for page in pages:
        text = _clean_pdf_text(str(page.get("text", "")))
        if not text:
            continue

        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            if end < len(text):
                boundary = text.rfind(" ", start, end)
                if boundary > start:
                    end = boundary

            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks.append(
                    {
                        "chunk_id": len(chunks) + 1,
                        "source": safe_source_name,
                        "page": page.get("page"),
                        "text": chunk_text,
                    }
                )

            if end >= len(text):
                break

            next_start = max(start + 1, end - overlap)
            while next_start < len(text) and text[next_start].isspace():
                next_start += 1
            start = next_start

    if not chunks:
        raise ValueError("This document did not contain any text to study")
    return chunks


def _words(text: str) -> set[str]:
    return {
        word
        for word in re.findall(r"[\w'-]+", text.casefold())
        if word not in _STOP_WORDS and len(word) > 1
    }


def retrieve_relevant_chunks(
    question: str,
    chunks: list[dict[str, Any]],
    *,
    top_k: int = 4,
) -> list[dict[str, Any]]:
    """Rank chunks by shared words with a question and return the best matches."""

    if top_k < 1:
        raise ValueError("top_k must be at least 1")

    question_words = _words(question)
    if not question_words:
        return []

    ranked: list[tuple[float, int, dict[str, Any]]] = []
    for position, chunk in enumerate(chunks):
        chunk_words = _words(str(chunk.get("text", "")))
        matched_words = question_words & chunk_words
        if not matched_words:
            continue

        score = len(matched_words) / len(question_words)
        ranked.append((score, position, chunk))

    ranked.sort(key=lambda item: (-item[0], item[1]))
    results = []
    for citation_number, (score, _, chunk) in enumerate(ranked[:top_k], start=1):
        result = dict(chunk)
        result["citation_id"] = f"S{citation_number}"
        result["relevance"] = round(score, 3)
        results.append(result)
    return results


def format_passages_for_prompt(chunks: list[dict[str, Any]]) -> str:
    """Format passages so the AI prompt can refer to their source IDs."""

    passages = []
    for chunk in chunks:
        citation_id = chunk.get("citation_id", "S?")
        source = chunk.get("source", "study material")
        page = chunk.get("page")
        page_label = f", page {page}" if page is not None else ""
        passages.append(
            f"[{citation_id}] {source}{page_label}\n{chunk.get('text', '')}"
        )
    return "\n\n".join(passages)