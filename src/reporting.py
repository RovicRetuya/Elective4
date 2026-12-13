"""CSV, Excel, and PDF exports for BAISKET user reports."""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import datetime

import pandas as pd
from fpdf import FPDF
from openpyxl.styles import Font, PatternFill


def _cell_text(value, limit: int = 500) -> str:
    if isinstance(value, (list, tuple, set)):
        value = ", ".join(map(str, value))
    elif pd.isna(value):
        return ""
    return str(value)[:limit]


def csv_bytes(report: dict) -> bytes:
    """Export all report sections in one UTF-8 CSV with a section column."""
    sections = [pd.DataFrame([{"Metric": key, "Value": value} for key, value in report["summary"].items()]).assign(**{"Report section": "Summary"})]
    for name, frame in report["tables"].items():
        sections.append(frame.copy().assign(**{"Report section": name}))
    table = pd.concat(sections, ignore_index=True, sort=False) if sections else pd.DataFrame()
    return table.to_csv(index=False).encode("utf-8-sig")


def xlsx_bytes(report: dict) -> bytes:
    stream = io.BytesIO()
    summary = pd.DataFrame([{"Metric": key.replace("_", " ").title(), "Value": value} for key, value in report["summary"].items()])
    with pd.ExcelWriter(stream, engine="openpyxl") as writer:
        (summary if not summary.empty else pd.DataFrame([{"Metric": "Report", "Value": report["title"]}])).to_excel(writer, sheet_name="Summary", index=False)
        for name, table in report["tables"].items():
            safe_name = re.sub(r"[\\/*?:\[\]]", " ", name).strip()[:31] or "Data"
            table.to_excel(writer, sheet_name=safe_name, index=False)
        for sheet in writer.book.worksheets:
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
            for cell in sheet[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="124536")
            for cells in sheet.columns:
                letter = cells[0].column_letter
                max_length = max((len(_cell_text(cell.value, 80)) for cell in cells[:1000]), default=10)
                sheet.column_dimensions[letter].width = min(max(max_length + 2, 12), 42)
    return stream.getvalue()


def pdf_bytes(report: dict) -> bytes:
    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=13)
    pdf.set_title(report["title"])
    pdf.set_author("BAISKET")

    def latin(value) -> str:
        text = unicodedata.normalize("NFKD", _cell_text(value))
        return text.encode("latin-1", "replace").decode("latin-1")

    pdf.add_page()
    pdf.set_font("Helvetica", "B", 18)
    pdf.multi_cell(0, 9, latin(report["title"]))
    pdf.set_font("Helvetica", size=8)
    pdf.cell(0, 6, latin(f"Generated {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M %Z')}"), new_x="LMARGIN", new_y="NEXT")

    def draw_table(title: str, frame: pd.DataFrame, row_limit: int = 300) -> None:
        pdf.set_font("Helvetica", "B", 12)
        pdf.ln(4)
        pdf.multi_cell(0, 7, latin(title))
        columns = [str(column) for column in frame.columns]
        if not columns:
            pdf.set_font("Helvetica", size=8)
            pdf.multi_cell(0, 6, "No rows to report.")
            return
        usable_width = pdf.epw
        weights = [max(7, min(len(column), 24)) for column in columns]
        widths = [usable_width * weight / sum(weights) for weight in weights]
        pdf.set_font("Helvetica", "B", 7)

        def header_row():
            for name, width in zip(columns, widths):
                approx = max(4, int(width * 1.35))
                pdf.cell(width, 6, latin(name)[:approx], border=1)
            pdf.ln()

        header_row()
        pdf.set_font("Helvetica", size=6.5)
        visible = frame.head(row_limit)
        for values in visible.itertuples(index=False, name=None):
            if pdf.get_y() > pdf.h - 16:
                pdf.add_page()
                pdf.set_font("Helvetica", "B", 7)
                header_row()
                pdf.set_font("Helvetica", size=6.5)
            for value, width in zip(values, widths):
                approx = max(3, int(width * 1.55))
                text = latin(value).replace("\n", " ")[:approx]
                pdf.cell(width, 5, text, border=1)
            pdf.ln()
        if len(frame) > row_limit:
            pdf.set_font("Helvetica", "I", 8)
            pdf.multi_cell(0, 6, latin(f"PDF preview includes {row_limit} of {len(frame)} rows. CSV and Excel exports include all rows."))

    if report["summary"]:
        summary_frame = pd.DataFrame([{"Metric": key.replace("_", " ").title(), "Value": value} for key, value in report["summary"].items()])
        draw_table("Summary", summary_frame)
    for name, frame in report["tables"].items():
        draw_table(name, frame)
    return bytes(pdf.output())
