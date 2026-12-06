"""Record types. They mirror the output objects listed in AU's PS2 brief (section 5)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Any


@dataclass
class SourceDocument:
    doc_id: str
    file_name: str
    doc_type: str
    version_date: str
    source_owner: str
    confidentiality: str
    sha256: str
    ingested_at: str
    pages: int
    hierarchy_rank: int
    hierarchy_label: str
    note: str = ""


@dataclass
class Citation:
    doc_id: str
    page: int
    bbox: tuple[float, float, float, float] | None = None
    table: str = ""
    row: str = ""
    column: str = ""
    raw_text: str = ""
    # x-range of the column the value was read from (used to check cell placement)
    column_x_range: tuple[float, float] | None = None

    def short(self) -> str:
        where = f"p. {self.page}"
        if self.table:
            where += f", {self.table}"
        if self.row and self.column:
            where += f" > {self.row} > {self.column}"
        return where


@dataclass
class Field:
    """Extracted Field Record: name, value, unit, period, source, page, confidence, status."""

    field_id: str
    name: str
    value: Decimal | str | None
    unit: str
    period: str
    citation: Citation | None
    confidence: float
    status: str  # extracted | cross-checked | needs-review | corrected | missing
    category: str = ""
    critical: bool = False
    note: str = ""
    footnote_markers: str = ""
    test_data: bool = False
    original_value: Decimal | str | None = None


@dataclass
class Metric:
    """Calculated Metric Record: metric, result, formula, inputs, period, unit, exception status."""

    metric_id: str
    name: str
    expr: str
    formula: str
    inputs: list[str]
    result: Decimal | None
    display: str
    unit: str
    period: str
    status: str  # ok | mismatch | not-meaningful | missing-input | error
    printed_field: str | None = None
    printed_value: Decimal | None = None
    matches_printed: bool | None = None
    flags: list[str] = field(default_factory=list)
    note: str = ""


@dataclass
class PolicyResult:
    """Compliance Test Record: rule, policy clause, threshold, actual value, status, reviewer note."""

    rule_id: str
    name: str
    clause: str
    operator: str
    operator_source: str
    threshold: str
    actual: str
    status: str  # PASS | FAIL | CONDITIONAL | MANUAL_REVIEW
    note: str = ""
    reviewer_note: str = ""
    utilisation: str = ""
    headroom: str = ""


@dataclass
class ExceptionItem:
    exc_id: str
    kind: str
    severity: str  # critical | major | minor
    subject: str
    detail: str
    refs: list[str] = field(default_factory=list)
    status: str = "open"  # open | resolved
    resolution: str = ""
    test_data: bool = False


def to_plain(obj: Any) -> Any:
    """Convert records to JSON-safe structures (Decimals become strings)."""
    if hasattr(obj, "__dataclass_fields__"):
        return {k: to_plain(v) for k, v in asdict(obj).items()}
    if isinstance(obj, dict):
        return {k: to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_plain(v) for v in obj]
    if isinstance(obj, Decimal):
        return str(obj)
    return obj
