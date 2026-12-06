"""Field extraction with page-level citations.

This proof of concept uses layout locators (a table region, a row label and a column's x-range, or a
pattern on a text line) instead of a language model. Every value keeps the page, the bounding box of
the words it came from, and, for table cells, the row and column it was read from.

Fields the documents do not contain are recorded as missing and never filled in. A locator that
matches nothing, or more than once, records the field as not-located instead of guessing.
"""
from __future__ import annotations

import re
import tomllib
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pymupdf

from .models import Citation, Field
from .numbers import parse_number

Word = tuple[float, float, float, float, str]


def _lines(page: pymupdf.Page, clip: tuple[float, float, float, float] | None = None) -> list[list[Word]]:
    """Group words into text lines by vertical centre, left to right."""
    raw = page.get_text("words", clip=pymupdf.Rect(*clip) if clip else None)
    words = sorted(((w[0], w[1], w[2], w[3], w[4]) for w in raw), key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines: list[list[Word]] = []
    centre = None
    for w in words:
        c = (w[1] + w[3]) / 2
        if centre is None or abs(c - centre) > 2.5:
            lines.append([w])
            centre = c
        else:
            lines[-1].append(w)
    return [sorted(line, key=lambda w: w[0]) for line in lines]


def union(words: list[Word]) -> tuple[float, float, float, float]:
    return (
        round(min(w[0] for w in words), 1),
        round(min(w[1] for w in words), 1),
        round(max(w[2] for w in words), 1),
        round(max(w[3] for w in words), 1),
    )


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


class ExtractionError(Exception):
    pass


def open_pdf(source) -> pymupdf.Document:
    """Open a source given as verified bytes (the normal case) or as a path (tests and tools)."""
    if isinstance(source, (bytes, bytearray)):
        return pymupdf.open(stream=bytes(source), filetype="pdf")
    return pymupdf.open(source)


def locate_table_cell(page: pymupdf.Page, loc: dict) -> tuple[str, list[Word]]:
    """Find the words in the cell at (row label, column x-range) inside a table region."""
    clip = tuple(loc["table_clip"])
    x0, x1 = loc["column_x"]
    lx0, lx1 = loc["label_x"]
    target = _norm(loc["row_label"])
    matches = []
    for line in _lines(page, clip):
        label = " ".join(w[4] for w in line if lx0 <= (w[0] + w[2]) / 2 <= lx1)
        if _norm(label) == target:
            matches.append(line)
    if len(matches) != 1:
        raise ExtractionError(f"row {loc['row_label']!r}: expected 1 match, found {len(matches)}")
    cell = [w for w in matches[0] if x0 <= (w[0] + w[2]) / 2 <= x1]
    if not cell:
        raise ExtractionError(f"row {loc['row_label']!r}: empty cell in column x={x0}-{x1}")
    return " ".join(w[4] for w in cell), cell


def locate_line_pattern(page: pymupdf.Page, loc: dict) -> tuple[str, list[Word]]:
    """Find exactly one regex capture across all text lines; return the words that make it up."""
    pattern = re.compile(loc["pattern"])
    clip = tuple(loc["clip"]) if "clip" in loc else None
    group = loc.get("group", 1)
    hits = []
    for line in _lines(page, clip):
        text, spans, pos = "", [], 0
        for w in line:
            if text:
                text += " "
                pos += 1
            spans.append((pos, pos + len(w[4]), w))
            text += w[4]
            pos += len(w[4])
        for m in pattern.finditer(text):
            s, e = m.span(group)
            hits.append((m.group(group), [w for (a, b, w) in spans if a < e and b > s]))
    if len(hits) != 1:
        raise ExtractionError(f"pattern {loc['pattern']!r}: expected 1 match, found {len(hits)}")
    return hits[0]


def to_value(text: str, kind: str) -> tuple[Decimal | str, str]:
    """Convert located text to a typed value. Raises ValueError for text that does not parse."""
    if kind == "number":
        return parse_number(text)
    if kind == "date":
        t = text.strip()
        try:
            return date.fromisoformat(t).isoformat(), ""
        except ValueError:
            return datetime.strptime(t.title(), "%B %d, %Y").date().isoformat(), ""
    if not text.strip():
        raise ValueError("empty text")
    return text.strip(), ""


def load_field_specs(path: Path) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def locate(page: pymupdf.Page, loc: dict) -> tuple[str, list[Word]]:
    if loc["type"] == "table_cell":
        return locate_table_cell(page, loc)
    if loc["type"] == "line_pattern":
        return locate_line_pattern(page, loc)
    raise ExtractionError(f"unknown locator type {loc['type']}")


def extract_fields(specs: dict, doc_paths: dict[str, bytes | Path]) -> list[Field]:
    fields: list[Field] = []
    opened: dict[str, pymupdf.Document] = {}
    try:
        for spec in specs["field"]:
            loc = spec.get("locator")
            kind = spec.get("kind", "number")
            common = dict(field_id=spec["id"], name=spec["name"], unit=spec.get("unit", ""),
                          period=spec.get("period", ""), category=spec.get("category", ""),
                          critical=spec.get("critical", False), kind=kind)
            if loc is None:
                fields.append(Field(value=None, citation=None, confidence=0.0, status="missing",
                                    note=spec.get("expected_source", "not in the ingested documents"), **common))
                continue
            doc_id = loc["doc_id"]
            if doc_id not in opened:
                opened[doc_id] = open_pdf(doc_paths[doc_id])
            pdf = opened[doc_id]
            try:
                if not 1 <= loc["page"] <= pdf.page_count:
                    raise ExtractionError(f"page {loc['page']} outside 1-{pdf.page_count}")
                text, words = locate(pdf[loc["page"] - 1], loc)
                value, markers = to_value(text, kind)
            except (ExtractionError, ValueError) as exc:
                fields.append(Field(value=None, citation=Citation(doc_id=doc_id, page=loc["page"],
                                                                  table=loc.get("table", "")),
                                    confidence=0.0, status="not-located", note=f"locator failed: {exc}", **common))
                continue
            confidence = 0.98 if loc["type"] == "table_cell" else 0.95
            if markers:
                confidence -= 0.05  # a footnote can change how the value should be read
            citation = Citation(
                doc_id=doc_id, page=loc["page"], bbox=union(words), table=loc.get("table", ""),
                row=loc.get("row_label", ""), column=loc.get("column", ""), raw_text=text,
                column_x_range=tuple(loc["column_x"]) if "column_x" in loc else None,
            )
            fields.append(Field(value=value, citation=citation, confidence=round(confidence, 2), status="extracted",
                                footnote_markers=markers, note=spec.get("note", ""), **common))
    finally:
        for d in opened.values():
            d.close()
    return fields


def apply_scenario(fields: list[Field], scenario: dict, doc_paths: dict[str, bytes | Path]) -> list[Field]:
    """Overwrite fields with labelled test data, simulating an extraction error.

    The replacement can point its citation at a different cell, as a mis-read table would.
    """
    by_id = {f.field_id: f for f in fields}
    for inj in scenario.get("inject", []):
        f = by_id[inj["field_id"]]
        value, markers = parse_number(inj["value"])
        cite = f.citation
        if "cite_row" in inj:
            with open_pdf(doc_paths[cite.doc_id]) as pdf:
                loc = {"table_clip": inj["cite_table_clip"], "row_label": inj["cite_row"],
                       "column_x": inj["cite_column_x"], "label_x": inj["cite_label_x"]}
                text, words = locate_table_cell(pdf[cite.page - 1], loc)
            cite = Citation(doc_id=cite.doc_id, page=cite.page, bbox=union(words), table=cite.table,
                            row=cite.row, column=cite.column, raw_text=text, column_x_range=cite.column_x_range)
        f.value = value
        f.citation = cite
        f.confidence = inj.get("confidence", 0.62)
        f.footnote_markers = markers
        f.test_data = True
        f.note = inj.get("note", "test data")
    return fields


def extract_lists(specs: dict, doc_paths: dict[str, bytes | Path]) -> dict:
    """Extract repeated items, such as numbered risk-factor headings, each with its own citation."""
    out: dict = {}
    for spec in specs.get("list", []):
        pattern = re.compile(spec["pattern"])
        items = []
        with open_pdf(doc_paths[spec["doc_id"]]) as pdf:
            for pno in spec["pages"]:
                for line in _lines(pdf[pno - 1]):
                    text = " ".join(w[4] for w in line)
                    m = pattern.match(text)
                    if m:
                        items.append({"number": m.group(1), "title": m.group(2).strip(),
                                      "citation": Citation(doc_id=spec["doc_id"], page=pno, bbox=union(line),
                                                           raw_text=text[:120])})
        out[spec["id"]] = {"name": spec["name"], "items": items, "expected_count": spec.get("expected_count")}
    return out
