"""
Document Parsing & Overlapping Chunking for the Enterprise Document Vault.
Supports .pdf, .docx, .csv, and .txt (max 10 MB per file).
"""

import csv
import io
import os
import re
import zipfile
import zlib
from typing import Any, Dict, List, Tuple
from xml.etree import ElementTree as ET

MAX_ENTERPRISE_DOC_BYTES = 10 * 1024 * 1024  # 10 MB
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".csv", ".txt"}


class DocumentParseError(Exception):
    """Raised when a document violates size/format constraints or yields unreadable content."""


def detect_extension(filename: str, content_type: str = "") -> str:
    ext = os.path.splitext(str(filename or ""))[1].strip().lower()
    if ext in SUPPORTED_EXTENSIONS:
        return ext
    ct = str(content_type or "").split(";")[0].strip().lower()
    mime_map = {
        "application/pdf": ".pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
        "text/csv": ".csv",
        "application/csv": ".csv",
        "text/plain": ".txt",
    }
    return mime_map.get(ct, ext)


def _clean_extracted_text(text: str) -> str:
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    out: List[str] = []
    blank_streak = 0
    for ln in lines:
        if not ln:
            blank_streak += 1
            if blank_streak <= 1:
                out.append("")
        else:
            blank_streak = 0
            out.append(ln)
    return "\n".join(out).strip()


def _extract_txt(file_bytes: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return file_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return file_bytes.decode("utf-8", errors="replace")


def _extract_csv(file_bytes: bytes) -> str:
    raw_text = _extract_txt(file_bytes)
    reader = csv.reader(io.StringIO(raw_text))
    rows = [row for row in reader if any(str(cell).strip() for cell in row)]
    if not rows:
        return ""
    headers = [str(c).strip() for c in rows[0]]
    formatted: List[str] = [" | ".join(headers)]
    for row in rows[1:]:
        pairs = []
        for idx, val in enumerate(row):
            clean_val = str(val).strip()
            if not clean_val:
                continue
            col = headers[idx] if idx < len(headers) and headers[idx] else f"Col {idx + 1}"
            pairs.append(f"{col}: {clean_val}")
        if pairs:
            formatted.append("; ".join(pairs))
    return "\n".join(formatted)


def _extract_docx(file_bytes: bytes) -> str:
    try:
        import docx  # type: ignore

        doc = docx.Document(io.BytesIO(file_bytes))
        parts: List[str] = []
        for para in doc.paragraphs:
            txt = (para.text or "").strip()
            if txt:
                parts.append(txt)
        for table in doc.tables:
            for row in table.rows:
                row_txt = " | ".join((cell.text or "").strip() for cell in row.cells if (cell.text or "").strip())
                if row_txt:
                    parts.append(row_txt)
        if parts:
            return "\n".join(parts)
    except ImportError:
        pass
    except Exception:
        pass

    # Pure-stdlib DOCX OOXML extraction fallback
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
            xml_names = [
                name
                for name in ("word/document.xml", "word/header1.xml", "word/footer1.xml")
                if name in zf.namelist()
            ]
            if not xml_names:
                raise DocumentParseError("Invalid DOCX file: word/document.xml not found.")
            chunks: List[str] = []
            w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            for xml_name in xml_names:
                root = ET.fromstring(zf.read(xml_name))
                for para in root.iter(f"{w_ns}p"):
                    texts = [el.text for el in para.iter(f"{w_ns}t") if el.text]
                    joined = "".join(texts).strip()
                    if joined:
                        chunks.append(joined)
            return "\n".join(chunks)
    except DocumentParseError:
        raise
    except zipfile.BadZipFile as exc:
        raise DocumentParseError("Corrupted or invalid DOCX archive.") from exc
    except Exception as exc:
        raise DocumentParseError(f"Unable to parse DOCX document: {exc}") from exc


def _decode_pdf_literal_string(raw: str) -> str:
    out: List[str] = []
    i = 0
    n = len(raw)
    escapes = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "(": "(", ")": ")", "\\": "\\"}
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if nxt in ("0", "1", "2", "3", "4", "5", "6", "7"):
                oct_digits = nxt
                j = i + 2
                while j < n and len(oct_digits) < 3 and raw[j] in "01234567":
                    oct_digits += raw[j]
                    j += 1
                try:
                    out.append(chr(int(oct_digits, 8)))
                except ValueError:
                    pass
                i = j
                continue
            if nxt in ("\r", "\n"):
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_text_from_pdf_stream(stream_bytes: bytes) -> List[str]:
    text_str = stream_bytes.decode("latin-1", errors="ignore")
    blocks = re.findall(r"BT\b(.*?)\bET", text_str, flags=re.DOTALL)
    candidates = blocks if blocks else [text_str]
    collected: List[str] = []

    for blk in candidates:
        parts: List[str] = []
        # Match literal strings inside (...)Tj or [...]TJ arrays
        for m in re.finditer(r"\[(.*?)\]\s*TJ|\(((?:\\.|[^\\()])*)\)\s*(?:Tj|'|\" )", blk, flags=re.DOTALL):
            arr_body, single_lit = m.group(1), m.group(2)
            if single_lit is not None:
                val = _decode_pdf_literal_string(single_lit)
                if val:
                    parts.append(val)
            elif arr_body is not None:
                seg_pieces = [
                    _decode_pdf_literal_string(lit)
                    for lit in re.findall(r"\(((?:\\.|[^\\()])*)\)", arr_body, flags=re.DOTALL)
                ]
                joined = "".join(seg_pieces)
                if joined:
                    parts.append(joined)
        if not parts:
            # Simpler fallback matching any (...) preceding Tj or TJ
            for lit in re.findall(r"\(((?:\\.|[^\\()])*)\)", blk):
                decoded = _decode_pdf_literal_string(lit).strip()
                if decoded and any(c.isalnum() for c in decoded):
                    parts.append(decoded)
        line = " ".join(p.strip() for p in parts if p.strip())
        if line:
            collected.append(line)
    return collected


def _extract_pdf(file_bytes: bytes) -> str:
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(io.BytesIO(file_bytes))
            pages_text = [(page.extract_text() or "").strip() for page in reader.pages]
            joined = "\n\n".join(p for p in pages_text if p)
            if joined.strip():
                return joined
        except ImportError:
            continue
        except Exception:
            continue

    # Pure-stdlib PDF stream extractor (supports uncompressed and FlateDecode content streams)
    if not file_bytes.lstrip().startswith(b"%PDF"):
        raise DocumentParseError("Invalid PDF header.")

    lines: List[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", file_bytes, flags=re.DOTALL):
        raw_stream = match.group(1)
        decompressed = None
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS, zlib.MAX_WBITS | 32):
            try:
                decompressed = zlib.decompress(raw_stream, wbits)
                break
            except Exception:
                continue
        candidate = decompressed if decompressed is not None else raw_stream
        lines.extend(_extract_text_from_pdf_stream(candidate))

    if not lines:
        lines.extend(_extract_text_from_pdf_stream(file_bytes))

    return "\n".join(lines)


def extract_document_text(file_bytes: bytes, filename: str, content_type: str = "") -> Tuple[str, str]:
    """
    Validates file size & extension, extracts clean text, and returns `(normalized_ext, cleaned_text)`.
    """
    if not file_bytes:
        raise DocumentParseError("Uploaded file is empty.")
    if len(file_bytes) > MAX_ENTERPRISE_DOC_BYTES:
        raise DocumentParseError("File size must be 10 MB or smaller.")

    ext = detect_extension(filename, content_type=content_type)
    if ext not in SUPPORTED_EXTENSIONS:
        raise DocumentParseError("Unsupported file format. Allowed: .pdf, .docx, .csv, .txt.")

    if ext == ".txt":
        raw_text = _extract_txt(file_bytes)
    elif ext == ".csv":
        raw_text = _extract_csv(file_bytes)
    elif ext == ".docx":
        raw_text = _extract_docx(file_bytes)
    else:
        raw_text = _extract_pdf(file_bytes)

    cleaned = _clean_extracted_text(raw_text)
    if not cleaned:
        raise DocumentParseError(
            f"No readable text could be extracted from '{os.path.basename(filename)}'. "
            "Scanned image-only PDFs are not supported without embedded text."
        )
    return ext.lstrip("."), cleaned


def chunk_text(text: str, chunk_size: int = 900, overlap: int = 150) -> List[Dict[str, Any]]:
    """
    Splits `text` into ~800-1000 char overlapping chunks while trying to break on paragraph/sentence boundaries.
    """
    clean = str(text or "").strip()
    if not clean:
        return []

    n = len(clean)
    if n <= chunk_size:
        return [
            {
                "chunk_index": 0,
                "content": clean,
                "metadata": {"char_start": 0, "char_end": n, "word_count": len(clean.split())},
            }
        ]

    chunks: List[Dict[str, Any]] = []
    start = 0
    idx = 0
    while start < n:
        end = min(n, start + chunk_size)
        if end < n:
            window = clean[start:end]
            break_pos = max(window.rfind("\n\n"), window.rfind("\n"), window.rfind(". "), window.rfind("; "))
            if break_pos > int(chunk_size * 0.55):
                end = start + break_pos + 1
            else:
                space_pos = window.rfind(" ")
                if space_pos > int(chunk_size * 0.55):
                    end = start + space_pos + 1

        piece = clean[start:end].strip()
        if piece:
            chunks.append(
                {
                    "chunk_index": idx,
                    "content": piece,
                    "metadata": {
                        "char_start": start,
                        "char_end": end,
                        "word_count": len(piece.split()),
                    },
                }
            )
            idx += 1

        if end >= n:
            break
        next_start = max(start + 1, end - overlap)
        if next_start <= start:
            next_start = end
        start = next_start

    return chunks
