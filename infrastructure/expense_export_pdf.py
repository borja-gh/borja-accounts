import errno
import math
import os
import stat
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from domain.exceptions import ExpenseExportConflict, ExpenseExportError

INK = colors.HexColor("#0f172a")
MUTED = colors.HexColor("#475569")
LIGHT = colors.HexColor("#e2e8f0")
INCOME = colors.HexColor("#15803d")
EXPENSE = colors.HexColor("#b91c1c")
RETURN = colors.HexColor("#2563eb")
BALANCE = colors.HexColor("#0f172a")


def _money(amount: float, signed: bool = False) -> str:
    rounded = round(amount, 2) or 0
    pattern = "+,.2f" if signed and rounded else ",.2f"
    return format(rounded, pattern).translate(str.maketrans(",.", ".,"))


def _comparison(values: list[float]) -> list[str]:
    current, previous = (round(value, 2) for value in values)
    return [_money(current), _money(previous), _money(current - previous, signed=True)]


def _table(rows, widths, bold_rows=()):
    table = LongTable(rows, colWidths=widths, repeatRows=1, splitInRow=1)
    commands = [
        ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, 0), (-1, -1), 0.3, LIGHT),
    ]
    for row in bold_rows:
        commands.append(("FONTNAME", (0, row), (-1, row), "Helvetica-Bold"))
        commands.append(("BACKGROUND", (0, row), (-1, row), colors.HexColor("#f1f5f9")))
    table.setStyle(TableStyle(commands))
    return table


def _summary_table(section: dict, width: float):
    current, previous = section["summary"], section["previousSummary"]
    rows = [["", section["month"], section["previous"], "Diferencia"]]
    for label, key in (
        ("Ingresos ordinarios", "ingresos"),
        ("Gastos brutos", "gastosBrutos"),
        ("Devoluciones", "devoluciones"),
        ("Gastos netos", "gastosNetos"),
        ("Balance", "balance"),
    ):
        rows.append([label, *_comparison([current[key], previous[key]])])
    table = _table(rows, [width - 255, 85, 85, 85], bold_rows=(4, 5))
    table.setStyle(TableStyle([
        ("FONTNAME", (1, 1), (1, -1), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
    ]))
    return table


def _truncate(text: str, max_width: float, size: int = 8) -> str:
    if stringWidth(text, "Helvetica", size) <= max_width:
        return text
    for cut in range(len(text), 0, -1):
        candidate = text[:cut].rstrip() + "…"
        if stringWidth(candidate, "Helvetica", size) <= max_width:
            return candidate
    return "…"


def _legend_drawing(items: list[tuple[str, object, str]], width: float) -> Drawing:
    drawing = Drawing(width, 12)
    x = 0
    for kind, color, label in items:
        if kind == "line":
            drawing.add(Line(x, 7, x + 22, 7, strokeColor=color, strokeWidth=1.5))
        else:
            drawing.add(Rect(x, 3, 12, 9, fillColor=color, strokeColor=None))
        x += 27
        drawing.add(String(x, 4, label, fontSize=8, fillColor=INK))
        x += stringWidth(label, "Helvetica", 8) + 14
    return drawing


def _evolution_drawing(section: dict, width: float) -> Drawing:
    height = 110
    left, right, bottom, top = 52, 8, 20, 6
    plot_width = width - left - right
    plot_height = height - bottom - top
    values = [value for entry in section["evolution"] for key in ("ingresos", "gastosNetos", "balance") for value in (entry[key],)]
    scale = max(1.0, max(abs(value) for value in values))
    zero_y = bottom + plot_height / 2
    to_y = lambda value: zero_y + value / scale * (plot_height / 2)
    drawing = Drawing(width, height)
    drawing.add(Line(left, zero_y, width - right, zero_y, strokeColor=INK, strokeWidth=1))
    drawing.add(Line(left, to_y(scale), width - right, to_y(scale), strokeColor=LIGHT, strokeWidth=0.5))
    drawing.add(Line(left, to_y(-scale), width - right, to_y(-scale), strokeColor=LIGHT, strokeWidth=0.5))
    drawing.add(String(4, to_y(scale) - 3, _money(scale), fontSize=7, fillColor=MUTED))
    drawing.add(String(4, to_y(-scale) - 3, _money(-scale), fontSize=7, fillColor=MUTED))
    group = plot_width / 6
    points = []
    for index, entry in enumerate(section["evolution"]):
        center = left + group * (index + 0.5)
        for offset, key, color, sign in ((-9, "ingresos", INCOME, 1), (9, "gastosNetos", EXPENSE, -1)):
            value = entry[key] * sign
            y = min(zero_y, to_y(value))
            drawing.add(Rect(center + offset - 7, y, 14, abs(to_y(value) - zero_y), fillColor=color, strokeColor=None))
        points.append((center, to_y(entry["balance"])))
        drawing.add(String(center - 14, 8, entry["month"], fontSize=7, fillColor=MUTED))
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        drawing.add(Line(x1, y1, x2, y2, strokeColor=BALANCE, strokeWidth=1.5))
    return drawing


def _ranking_drawing(section: dict, width: float) -> Drawing | None:
    current = [
        (concept, sum(values[0] for values in details.values()))
        for concept, details in section["concepts"].items()
    ]
    current = [(concept, value) for concept, value in current if value != 0]
    if not current:
        return None
    shown = sorted(sorted(current, key=lambda item: (-abs(item[1]), item[0].casefold()))[:8],
                   key=lambda item: (-item[1], item[0].casefold()))
    max_abs = max(1.0, max(abs(value) for _, value in shown))
    name_width, amount_width = 160, 58
    plot_left, plot_right = name_width + 15, width - amount_width - 15
    zero_x = (plot_left + plot_right) / 2
    max_half = (plot_right - plot_left) / 2
    row_height, bar_height = 16, 9
    height = row_height * len(shown) + 4
    drawing = Drawing(width, height)
    drawing.add(Line(zero_x, 2, zero_x, height - 2, strokeColor=INK, strokeWidth=1))
    for index, (concept, value) in enumerate(shown):
        y = height - 14 - index * row_height
        half = math.sqrt(abs(value) / max_abs) * max_half
        x = zero_x if value >= 0 else zero_x - half
        drawing.add(Rect(x, y, half, bar_height, fillColor=EXPENSE if value >= 0 else RETURN, strokeColor=None))
        drawing.add(String(0, y + 3, _truncate(concept, name_width - 5), fontSize=8, fillColor=INK))
        drawing.add(String(width - 5, y + 3, _money(value, signed=True), fontSize=8, fillColor=INK, textAnchor="end"))
    return drawing


def _conciliation_table(section: dict, width: float):
    rec = section["reconciliation"]
    rows = [
        ["Conciliación de saldo", "Importe"],
        ["Saldo inicial", _money(rec["saldoInicial"])],
        ["Resultado", _money(rec["resultado"], signed=True)],
        ["Transferencias entrantes", _money(rec["transferenciasEntrantes"], signed=True)],
        ["Transferencias salientes", _money(rec["transferenciasSalientes"], signed=True)],
        ["Otros movimientos", _money(rec["otros"], signed=True)],
        ["Saldo final", _money(rec["saldoFinal"])],
    ]
    table = LongTable(rows, colWidths=[width - 180, 180], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 6), (-1, 6), "Helvetica-Bold"),
        ("BACKGROUND", (0, 6), (-1, 6), colors.HexColor("#f1f5f9")),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, 0), (-1, -1), 0.3, LIGHT),
    ]))
    return table


def render_expense_pdf(name: str, month: str, previous: str, sections: list[dict], export_id: str) -> bytes:
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=42, rightMargin=42, topMargin=42, bottomMargin=42,
        title=f"Informe mensual · {name} · {month}", subject=f"Exportación {export_id}",
    )
    styles = getSampleStyleSheet()
    detail_style = ParagraphStyle("Subconcept", parent=styles["BodyText"], leftIndent=12, textColor=MUTED)
    heading3 = ParagraphStyle("InformeHeading3", parent=styles["Heading3"], spaceBefore=6, spaceAfter=4)
    story = [
        Paragraph("Informe mensual", styles["Title"]),
        Paragraph(escape(f"{name} · {month}"), styles["BodyText"]),
        Spacer(1, 6),
    ]
    for section_index, section in enumerate(sections):
        story.append(Paragraph(escape(section["currency"]), styles["Heading2"]))
        story.append(Paragraph("Resumen ejecutivo", heading3))
        story.append(_summary_table(section, document.width))
        story.append(Spacer(1, 5))
        story.append(Paragraph("Evolución de 6 meses", heading3))
        story.append(_legend_drawing([
            ("rect", INCOME, "Ingresos"),
            ("rect", EXPENSE, "Gastos netos: positivo baja, negativo sube"),
            ("line", BALANCE, "Balance"),
        ], document.width))
        story.append(_evolution_drawing(section, document.width))
        story.append(Spacer(1, 5))
        story.append(Paragraph("Ranking de conceptos", heading3))
        story.append(_legend_drawing([
            ("rect", EXPENSE, "Gasto neto positivo — a la derecha"),
            ("rect", RETURN, "Devolución neta — a la izquierda"),
        ], document.width))
        ranking = _ranking_drawing(section, document.width)
        if ranking is None:
            story.append(Paragraph("Sin conceptos de gasto en este mes.", styles["BodyText"]))
        else:
            story.append(ranking)
            active = sum(
                1 for details in section["concepts"].values()
                if sum(values[0] for values in details.values()) != 0
            )
            if active > 8:
                story.append(Paragraph(f"Se muestran los 8 conceptos de mayor magnitud del mes; el resto aparece en el desglose.", styles["BodyText"]))
        story.append(Spacer(1, 5))
        story.append(Paragraph("Conciliación de saldo", heading3))
        story.append(_conciliation_table(section, document.width))
        story.append(PageBreak())
        story.append(Paragraph(escape(f"{section['currency']} · Desglose"), styles["Heading2"]))
        rows = [
            ["Concepto / subconcepto", month, previous, "Diferencia"],
            ["Total neto", *_comparison(section["totals"])],
        ]
        for concept, details in sorted(section["concepts"].items(), key=lambda item: item[0].casefold()):
            subtotals = [sum(values[index] for values in details.values()) for index in (0, 1)]
            rows.append([Paragraph(f"<b>{escape(concept)}</b>", styles["BodyText"]), *_comparison(subtotals)])
            for subconcept, values in sorted(details.items(), key=lambda item: (item[0] is None, (item[0] or "").casefold())):
                label = subconcept or "Sin subconcepto"
                rows.append([Paragraph(escape(label), detail_style), *_comparison(values)])
        table = LongTable(rows, colWidths=[document.width - 255, 85, 85, 85], repeatRows=1, splitInRow=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
            ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#f1f5f9")),
            ("FONTNAME", (0, 0), (-1, 1), "Helvetica-Bold"),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("LINEBELOW", (0, 1), (-1, -1), 0.3, LIGHT),
        ]))
        story.append(table)
        if section_index != len(sections) - 1:
            story.append(PageBreak())
    document.build(story)
    return buffer.getvalue()


def resolve_export_folder(folder: str) -> str:
    try:
        path = Path(folder.strip()).expanduser()
        if not path.is_absolute():
            raise ExpenseExportError("Indica la ruta absoluta de una carpeta local")
        path = path.resolve(strict=True)
        if not path.is_dir() or not os.access(path, os.W_OK | os.X_OK):
            raise ExpenseExportError("Selecciona una carpeta local existente con permiso de escritura")
    except (OSError, RuntimeError, ValueError) as exc:
        raise ExpenseExportError("Selecciona una carpeta local existente con permiso de escritura") from exc
    return str(path)


def _already_published(directory: int, filename: str, pdf: bytes) -> bool:
    try:
        descriptor = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except FileNotFoundError:
        return False
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ExpenseExportConflict("Ya existe un archivo con ese nombre. Muévelo o elige otra carpeta") from exc
        raise

    try:
        if stat.S_ISREG(os.fstat(descriptor).st_mode):
            with os.fdopen(descriptor, "rb", closefd=False) as file:
                if file.read(len(pdf) + 1) == pdf:
                    return True
    finally:
        os.close(descriptor)
    raise ExpenseExportConflict("Ya existe un archivo con ese nombre. Muévelo o elige otra carpeta")


def publish_expense_pdf(path: str, pdf: bytes) -> None:
    target = Path(path)
    directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        if not _already_published(directory, target.name, pdf):
            _publish_new_pdf(directory, target, pdf)
        os.fsync(directory)
    finally:
        os.close(directory)


def _publish_new_pdf(directory: int, target: Path, pdf: bytes) -> None:
    published = False
    try:
        with NamedTemporaryFile(dir=target.parent, prefix=".gastos-", suffix=".tmp") as temporary:
            temporary.write(pdf)
            temporary.flush()
            os.fsync(temporary.fileno())
            try:
                os.link(temporary.name, target.name, dst_dir_fd=directory, follow_symlinks=False)
            except FileExistsError:
                if not _already_published(directory, target.name, pdf):
                    raise OSError("The destination changed during publication")
            published = True
    except OSError as exc:
        if published:
            raise
        raise ExpenseExportError("No se pudo escribir el PDF. Comprueba los permisos y el espacio de la carpeta") from exc
