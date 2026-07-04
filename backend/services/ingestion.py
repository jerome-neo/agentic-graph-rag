from __future__ import annotations

import csv
import io
import json
import mimetypes
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pandas as pd
from bs4 import BeautifulSoup
from docx import Document
from pptx import Presentation
from pypdf import PdfReader

from backend.services.graph_store import GraphStore
from backend.services.llm_extractor import LLMExtractor
from backend.services.tabular_schema import heuristic_table_schema, sanitize_records

try:
    from ebooklib import epub
except Exception:  # pragma: no cover - optional dependency handling
    epub = None

SUPPORTED_EXTENSIONS = {
    ".csv",
    ".json",
    ".pdf",
    ".epub",
    ".azw3",
    ".docx",
    ".pptx",
    ".xlsx",
    ".md",
    ".html",
    ".xml",
    ".txt",
}

# Extraction kinds that carry row-shaped records and go through the
# schema-inferred tabular pipeline (see ingest_file).
TABULAR_KINDS = {"tabular", "tabular-fallback", "spreadsheet", "structured-json"}


def is_supported(filename: str) -> bool:
    return Path(filename).suffix.lower() in SUPPORTED_EXTENSIONS


def extract_text_and_records(path: Path) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    suffix = path.suffix.lower()
    metadata: dict[str, Any] = {"file_size": path.stat().st_size, "suffix": suffix}
    if suffix == ".csv":
        try:
            df = pd.read_csv(path)
            records = df.fillna("").to_dict(orient="records")
            return df.to_csv(index=False), records, metadata | {"kind": "tabular"}
        except Exception:
            text = path.read_text(encoding="utf-8", errors="ignore")
            records = list(csv.DictReader(io.StringIO(text)))
            return text, records, metadata | {"kind": "tabular-fallback"}
    if suffix == ".xlsx":
        df = pd.read_excel(path)
        records = df.fillna("").to_dict(orient="records")
        return df.to_csv(index=False), records, metadata | {"kind": "spreadsheet"}
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        records: list[dict[str, Any]] = []
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    records.append(item)
        elif isinstance(data, dict):
            records = [_flatten_dict(data)]
        return json.dumps(data, indent=2, ensure_ascii=False), records, metadata | {"kind": "structured-json"}
    if suffix == ".xml":
        raw = path.read_text(encoding="utf-8", errors="ignore")
        text = _xml_to_text(raw)
        return text, [{"content": text[:1000]}], metadata | {"kind": "structured-xml"}
    if suffix in {".html", ".htm"}:
        raw = path.read_text(encoding="utf-8", errors="ignore")
        soup = BeautifulSoup(raw, "html.parser")
        text = soup.get_text("\n", strip=True)
        return text, [{"content": text[:1000]}], metadata | {"kind": "document-html"}
    if suffix == ".md":
        text = path.read_text(encoding="utf-8", errors="ignore")
        return text, [{"content": text[:1000]}], metadata | {"kind": "document-markdown"}
    if suffix == ".docx":
        doc = Document(path)
        text = "\n".join(paragraph.text for paragraph in doc.paragraphs if paragraph.text.strip())
        return text, [{"content": text[:1000]}], metadata | {"kind": "document-docx"}
    if suffix == ".pptx":
        pres = Presentation(path)
        parts: list[str] = []
        for slide in pres.slides:
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    parts.append(shape.text.strip())
        text = "\n".join(parts)
        return text, [{"content": text[:1000]}], metadata | {"kind": "presentation"}
    if suffix == ".pdf":
        reader = PdfReader(str(path))
        parts = [page.extract_text() or "" for page in reader.pages]
        text = "\n".join(part.strip() for part in parts if part.strip())
        if not text:
            text = path.read_text(encoding="utf-8", errors="ignore")
        return text, [{"content": text[:1000]}], metadata | {"kind": "document-pdf"}
    if suffix in {".epub", ".azw3"} and epub is not None:
        try:
            book = epub.read_epub(str(path))
            parts = []
            for item in book.get_items():
                if item.get_type() == 9:  # ITEM_DOCUMENT
                    soup = BeautifulSoup(item.get_content(), "html.parser")
                    parts.append(soup.get_text("\n", strip=True))
            text = "\n".join(part for part in parts if part.strip())
            return text, [{"content": text[:1000]}], metadata | {"kind": "ebook"}
        except Exception:
            pass
    text = path.read_text(encoding="utf-8", errors="ignore")
    if not text.strip():
        text = _bytes_to_text(path.read_bytes())
    return text, [{"content": text[:1000]}], metadata | {"kind": "generic-text"}


def ingest_file(
    graph: GraphStore,
    path: Path,
    original_name: str,
    llm_extractor: LLMExtractor | None = None,
    graph_name: str = "graph_rag",
    mode: str = "auto",
) -> dict[str, Any]:
    """Ingest one file into the graph.

    ``mode`` selects the pipeline:
    - ``auto`` (default): tabular files (CSV/XLSX/JSON arrays) become typed
      entity graphs via schema inference; everything else becomes a
      document/chunk/entity graph.
    - ``tabular``: force the schema-inferred tabular pipeline.
    - ``document``: force the document pipeline (chunking + LLM extraction).
    """
    if not is_supported(original_name):
        raise ValueError(f"Unsupported file type: {original_name}")
    if mode not in {"auto", "tabular", "document"}:
        raise ValueError(f"Unknown ingest mode: {mode!r}")

    text, records, metadata = extract_text_and_records(path)
    title = Path(original_name).stem
    metadata = metadata | {
        "content_type": mimetypes.guess_type(original_name)[0] or "application/octet-stream"
    }

    is_tabular = metadata.get("kind") in TABULAR_KINDS and len(records) >= 2
    if mode == "tabular" or (mode == "auto" and is_tabular):
        rows = sanitize_records(records)
        if not rows:
            raise ValueError(f"No usable rows found in {original_name}")
        if llm_extractor is not None and llm_extractor.is_available():
            schema = llm_extractor.infer_table_schema(title, rows)
        else:
            schema = heuristic_table_schema(title, rows)
        nodes, edges = graph.ingest_tabular_document(
            source_file=original_name,
            title=title,
            records=rows,
            schema=schema,
            metadata=metadata,
            graph_name=graph_name,
        )
        detail = (
            f"Mapped {len(rows)} rows to :{schema['primary_label']} nodes"
            + (
                f" with categorical links to {sorted(set(schema['categorical_nodes'].values()))}"
                if schema["categorical_nodes"]
                else ""
            )
        )
    else:
        nodes, edges = graph.ingest_document(
            source_file=original_name,
            title=title,
            content=text,
            metadata=metadata,
            records=None,
            llm_extractor=llm_extractor,
            graph_name=graph_name,
        )
        detail = f"Chunked document into {sum(1 for n in nodes if n.label == 'Chunk')} chunks"
        if llm_extractor is not None and llm_extractor.is_available():
            detail += " with LLM entity extraction"

    return {
        "filename": original_name,
        "nodes_created": len(nodes),
        "edges_created": len(edges),
        "status": "ok",
        "detail": detail,
    }


def _flatten_dict(data: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    items: dict[str, Any] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            items.update(_flatten_dict(value, full_key))
        elif isinstance(value, list):
            items[full_key] = json.dumps(value, ensure_ascii=False)
        else:
            items[full_key] = value
    return items


def _xml_to_text(raw: str) -> str:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return raw
    parts: list[str] = []
    for element in root.iter():
        if element.text and element.text.strip():
            parts.append(element.text.strip())
        if element.tail and element.tail.strip():
            parts.append(element.tail.strip())
    return "\n".join(parts)


def _bytes_to_text(payload: bytes) -> str:
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return payload.decode(encoding)
        except Exception:
            continue
    return payload.decode("utf-8", errors="ignore")

