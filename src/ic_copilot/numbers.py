"""Number parsing, rounding and a small expression evaluator for deterministic calculations.

All arithmetic uses Python's decimal module on unrounded values. Rounding happens only for display.
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation, getcontext

getcontext().prec = 34

RUPEE_GLYPH = "`"  # the advertisement's font maps the rupee sign to a backtick in the text layer
FOOTNOTE_MARKS = "*#^@"
TWO_DP = Decimal("0.01")


_GROUPED = re.compile(
    r"^(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?$"  # plain, international or Indian grouping
)


def parse_number(text: str) -> tuple[Decimal, str]:
    """Parse a printed number such as '(3.20)*', '8,094.83*', '`665.00', '-3.20' or '20.40%'.

    Returns the value and any footnote markers. Parentheses mean a negative value and must balance.
    The whole token is validated: '12,34', '(3.20' and 'NaN' are rejected.
    """
    raw = text
    t = text.strip()
    if t[:1] in (RUPEE_GLYPH, "\u20b9"):  # one currency sign, only as a prefix
        t = t[1:]
    markers = ""
    while t and t[-1] in FOOTNOTE_MARKS:  # footnote markers only as a suffix
        markers = t[-1] + markers
        t = t[:-1]
    if t.endswith("%"):
        t = t[:-1]
    if t != t.strip():
        raise ValueError(f"unexpected whitespace in number: {raw!r}")
    negative = False
    if t.startswith("(") or t.endswith(")"):
        if not (t.startswith("(") and t.endswith(")")):
            raise ValueError(f"unbalanced parentheses: {raw!r}")
        t, negative = t[1:-1].strip(), True
    if t.startswith("-"):
        if negative:
            raise ValueError(f"double negative: {raw!r}")
        t, negative = t[1:], True
    if not _GROUPED.match(t):
        raise ValueError(f"not a number: {raw!r}")
    value = Decimal(t.replace(",", ""))
    return (-value if negative else value), markers


def round_half_up(value: Decimal, places: Decimal = TWO_DP) -> Decimal:
    return value.quantize(places, rounding=ROUND_HALF_UP)


def round_half_even(value: Decimal, places: Decimal = TWO_DP) -> Decimal:
    return value.quantize(places, rounding=ROUND_HALF_EVEN)


def fmt(value: Decimal | None, places: int = 2) -> str:
    if value is None:
        return "n/a"
    q = Decimal(1).scaleb(-places)
    return f"{value.quantize(q, rounding=ROUND_HALF_UP):,}"


def fmt_unrounded(value: Decimal | None, digits: int = 10) -> str:
    """Show a value with more precision than the display, trimming trailing zeros."""
    if value is None:
        return "n/a"
    q = Decimal(1).scaleb(-digits)
    s = f"{value.quantize(q, rounding=ROUND_HALF_UP):f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


# ---------------------------------------------------------------- expression evaluator
class CalcError(Exception):
    pass


class DivisionByZero(CalcError, ArithmeticError):
    pass


_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|\{([a-z0-9_]+)\}|(.))")


def placeholders(expr: str) -> list[str]:
    """Field IDs referenced in an expression, in first-use order."""
    seen: list[str] = []
    for name in re.findall(r"\{([a-z0-9_]+)\}", expr):
        if name not in seen:
            seen.append(name)
    return seen


def evaluate(expr: str, values: dict[str, Decimal]) -> tuple[Decimal, list[str]]:
    """Evaluate +, -, *, / and parentheses over Decimals.

    Returns the result and flags. A negative denominator is flagged rather than silently accepted;
    division by zero raises DivisionByZero.
    """
    tokens: list[tuple[str, object]] = []
    for num, name, op in _TOKEN.findall(expr):
        if num:
            tokens.append(("num", Decimal(num)))
        elif name:
            if name not in values:
                raise CalcError(f"missing input: {name}")
            tokens.append(("num", values[name]))
        elif op.strip():
            if op not in "+-*/()":
                raise CalcError(f"unexpected character {op!r} in {expr!r}")
            tokens.append(("op", op))
    flags: list[str] = []
    pos = 0

    def peek():
        return tokens[pos] if pos < len(tokens) else ("end", None)

    def take():
        nonlocal pos
        tok = tokens[pos]
        pos += 1
        return tok

    def primary() -> Decimal:
        kind, val = peek()
        if kind == "num":
            take()
            return val  # type: ignore[return-value]
        if kind == "op" and val == "(":
            take()
            v = add()
            if take() != ("op", ")"):
                raise CalcError("missing ')'")
            return v
        if kind == "op" and val == "-":
            take()
            return -primary()
        raise CalcError(f"unexpected token {val!r}")

    def mul() -> Decimal:
        v = primary()
        while peek() in (("op", "*"), ("op", "/")):
            _, op = take()
            rhs = primary()
            if op == "*":
                v = v * rhs
            else:
                if rhs == 0:
                    raise DivisionByZero("division by zero")
                if rhs < 0:
                    flags.append("negative-denominator")
                v = v / rhs
        return v

    def add() -> Decimal:
        v = mul()
        while peek() in (("op", "+"), ("op", "-")):
            _, op = take()
            rhs = mul()
            v = v + rhs if op == "+" else v - rhs
        return v

    try:
        result = add()
    except (InvalidOperation, ArithmeticError) as exc:
        if isinstance(exc, DivisionByZero):
            raise
        raise CalcError(f"arithmetic error in {expr!r}: {exc}") from exc
    if pos != len(tokens):
        raise CalcError(f"trailing tokens in {expr!r}")
    if not result.is_finite():
        raise CalcError(f"non-finite result in {expr!r}")
    return result, flags
