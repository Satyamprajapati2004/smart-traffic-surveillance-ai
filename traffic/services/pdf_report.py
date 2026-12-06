"""PDF report builder (reportlab). Pure function of plain data so it can be tested without Django."""
from datetime import datetime
from typing import Any, Dict, List, Sequence


def build_summary_pdf(out, title: str, subtitle: str, sections: Sequence[Dict[str, Any]]) -> None:
    """sections: [{"heading": str, "table": [[header...], [row...]...], "note": str(optional)}]"""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title=title)
    story: List[Any] = [Paragraph(title, styles["Title"]), Paragraph(subtitle, styles["Normal"]),
                        Paragraph("Generated " + datetime.now().strftime("%Y-%m-%d %H:%M"), styles["Normal"]),
                        Spacer(1, 8 * mm)]
    for sec in sections:
        story.append(Paragraph(sec["heading"], styles["Heading2"]))
        if sec.get("note"):
            story.append(Paragraph(sec["note"], styles["Italic"]))
        rows = [[str(c) for c in r] for r in sec.get("table", [])]
        if len(rows) > 1:
            width = (A4[0] - 30 * mm) / max(len(rows[0]), 1)
            cells = [[Paragraph(c.replace("&", "&amp;").replace("<", "&lt;"), styles["BodyText"]) for c in r] for r in rows]
            t = Table(cells, colWidths=[width] * len(rows[0]), repeatRows=1)
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b2447")),
                                   ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                   ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                                   ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef3fb")]),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story.append(t)
        else:
            story.append(Paragraph("No data for this section.", styles["Italic"]))
        story.append(Spacer(1, 6 * mm))
    doc.build(story)
