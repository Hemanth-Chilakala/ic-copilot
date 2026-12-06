"""Recalculate the exported IPO Working in a spreadsheet engine and compare with the Python engine.

Usage:  python scripts/verify_excel.py out/tonbo/v1/IPO_Working.xlsx

Uses Microsoft Excel through COM on Windows, or LibreOffice (soffice) in headless mode elsewhere.
Exits 0 only if every row the engine computed holds a live formula whose result equals the engine's
unrounded result (to 1e-9), and no row the engine rejected holds a formula.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path


def recalc_with_excel(path: Path) -> dict[str, float]:
    import win32com.client  # type: ignore

    xl = win32com.client.DispatchEx("Excel.Application")
    xl.Visible = False
    xl.DisplayAlerts = False
    try:
        wb = xl.Workbooks.Open(str(path.resolve()), ReadOnly=True)
        xl.CalculateFull()
        ws = wb.Worksheets("Calculations")
        out = {}
        row = 2
        while ws.Cells(row, 1).Value:
            out[ws.Cells(row, 1).Value] = ws.Cells(row, 4).Value
            row += 1
        wb.Close(SaveChanges=False)
        return out
    finally:
        xl.Quit()


def recalc_with_libreoffice(path: Path) -> dict[str, float]:
    from openpyxl import load_workbook

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("neither Excel nor LibreOffice is available")
    tmp = Path(tempfile.mkdtemp())
    subprocess.run([soffice, "--headless", "--calc", "--convert-to", "xlsx", "--outdir", str(tmp), str(path)],
                   check=True, capture_output=True, timeout=180)
    wb = load_workbook(tmp / path.name, data_only=True)
    ws = wb["Calculations"]
    return {r[0].value: r[3].value for r in ws.iter_rows(min_row=2) if r[0].value}


def main(argv: list[str]) -> int:
    path = Path(argv[1])
    try:
        values, engine_name = recalc_with_excel(path), "Microsoft Excel"
    except Exception:
        values, engine_name = recalc_with_libreoffice(path), "LibreOffice"
    from openpyxl import load_workbook

    ws = load_workbook(path)["Calculations"]
    checked = failed = 0
    for r in ws.iter_rows(min_row=2):
        mid, engine, cell = r[0].value, r[4].value, r[3].value
        if not mid:
            continue
        if engine in (None, "n/a"):
            if isinstance(cell, str) and cell.startswith("="):
                failed += 1
                checked += 1
                print(f"MISMATCH {mid}: the engine rejected this calculation but the sheet still has a formula")
            continue
        checked += 1
        if not (isinstance(cell, str) and cell.startswith("=")):
            failed += 1
            print(f"MISMATCH {mid}: the engine computed this row but the sheet holds a fixed value, not a formula")
            continue
        sheet_value = values.get(mid)
        ok = sheet_value is not None and abs(Decimal(str(sheet_value)) - Decimal(engine)) <= Decimal("1e-9") * max(
            Decimal(1), abs(Decimal(engine)))
        if not ok:
            failed += 1
            print(f"MISMATCH {mid}: spreadsheet {sheet_value} vs engine {engine}")
    print(f"{engine_name}: {checked - failed}/{checked} formula results equal the engine's unrounded results")
    return 1 if failed or not checked else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
