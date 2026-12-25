from decimal import ROUND_HALF_EVEN, Decimal
import errno
import os
import stat
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import (KeepTogether, LongTable, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, TableStyle)

from domain.exceptions import ExpenseExportConflict, ExpenseExportError

INK = colors.HexColor("#0f172a")
MUTED = colors.HexColor("#475569")
LIGHT = colors.HexColor("#e2e8f0")


def _money(amount, signed: bool = False) -> str:
    if isinstance(amount, Decimal):
        scale = max(2, -amount.as_tuple().exponent) if amount.as_tuple().exponent < 0 else 2
        rounded = amount
    else:
        rounded = Decimal(str(round(amount, 2) or 0))
        scale = 2
    pattern = ("+," if signed and rounded else ",") + f".{scale}f"
    return format(rounded, pattern).translate(str.maketrans(",.", ".,"))


def _comparison(values) -> list[str]:
    current, previous = values
    return [_money(current), _money(previous), _money(current - previous, signed=True)]


def _signed_comparison(current, previous) -> list[str]:
    return [_money(current, signed=True), _money(previous, signed=True), _money(current - previous, signed=True)]


def _table(rows, widths, bold_rows=()):
    table = LongTable(rows, colWidths=widths, repeatRows=1, splitInRow=1)
    commands = [
        ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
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


def _q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def _by_type_table(section: dict, width: float):
    rows = [["Tipo", section["month"], section["previous"], "Diferencia"]]
    for entry in section["byType"]:
        rows.append([entry["label"], *_signed_comparison(entry["current"], entry["previous"])])
    total_current = _q2(sum((entry["currentRaw"] for entry in section["byType"]), Decimal("0")))
    total_previous = _q2(sum((entry["previousRaw"] for entry in section["byType"]), Decimal("0")))
    rows.append(["Total", *_signed_comparison(total_current, total_previous)])
    return _table(rows, [width - 255, 85, 85, 85], bold_rows=(len(rows) - 1,))


def _detail_tables(section: dict, width: float, styles):
    cell = ParagraphStyle("ExtractoCell", parent=styles["BodyText"], fontSize=9, leading=11)
    sub_style = ParagraphStyle("ExtractoSub", parent=cell, leftIndent=12, textColor=MUTED)
    story = []
    for entry in section["byType"]:
        story.append(Paragraph(escape(entry["label"]), styles["Heading4"]))
        rows = [["Concepto / subconcepto", section["month"], section["previous"], "Diferencia"]]
        for concepto in entry["conceptos"]:
            rows.append([Paragraph(f"<b>{escape(concepto['concepto'])}</b>", cell),
                         *_signed_comparison(concepto["current"], concepto["previous"])])
            if not (len(concepto["details"]) == 1 and concepto["details"][0]["subconcepto"] is None):
                for detail in concepto["details"]:
                    sublabel = detail["subconcepto"] or "Sin subconcepto"
                    rows.append([Paragraph(escape(sublabel), sub_style),
                                 *_signed_comparison(detail["current"], detail["previous"])])
        table = LongTable(rows, colWidths=[width - 255, 85, 85, 85], repeatRows=1, splitInRow=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("LINEBELOW", (0, 0), (-1, -1), 0.3, LIGHT),
        ]))
        story.append(table)
        story.append(Spacer(1, 6))
    return story


def _balances_block(section: dict, width: float, styles, heading3) -> list:
    rec, prev = section["reconciliation"], section["previousReconciliation"]
    check, prev_check = section["check"], section["previousCheck"]
    rows = [
        ["", section["month"], section["previous"]],
        ["Saldo inicial", _money(rec["saldoInicial"]), _money(prev["saldoInicial"])],
        ["Resultado económico", _money(rec["resultado"], signed=True), _money(prev["resultado"], signed=True)],
        ["Transferencias entrantes", _money(rec["transferenciasEntrantes"], signed=True), _money(prev["transferenciasEntrantes"], signed=True)],
        ["Transferencias salientes", _money(rec["transferenciasSalientes"], signed=True), _money(prev["transferenciasSalientes"], signed=True)],
        ["Otros movimientos", _money(rec["otros"], signed=True), _money(prev["otros"], signed=True)],
        ["Saldo final", _money(rec["saldoFinal"]), _money(prev["saldoFinal"])],
        ["Variación de saldo", _money(check["variacion"], signed=True), _money(prev_check["variacion"], signed=True)],
        ["Extracto (suma de apuntes)", _money(check["extracto"], signed=True), _money(prev_check["extracto"], signed=True)],
        ["Comprobación (extracto − variación)", _money(check["diferencia"], signed=True), _money(prev_check["diferencia"], signed=True)],
    ]
    table = LongTable(rows, colWidths=[width - 170, 85, 85])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 6), (-1, 6), "Helvetica-Bold"),
        ("BACKGROUND", (0, 6), (-1, 6), colors.HexColor("#f1f5f9")),
        ("FONTNAME", (0, 9), (-1, 9), "Helvetica-Bold"),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 0), (-1, -1), 0.3, LIGHT),
    ]))
    note = (
        "El resultado económico incluye gastos y salidas sin vínculo (como Gasto); "
        "solo las transferencias enlazadas son neutrales. Las apuestas y aperturas no "
        "entran en el resultado, pero sí varían el saldo."
    )
    for label, month_check, month_label in (
        ("actual", check, section["month"]), ("anterior", prev_check, section["previous"]),
    ):
        if month_check["estado"] == "discrepancia":
            first = month_check["discrepancias"][0]
            note += (
                f" Discrepancia en el mes {label} ({month_label}): {len(month_check['discrepancias'])} saldo(s) "
                f"no coinciden con la suma acumulada de los importes; el primero es {first['fecha']}, "
                f"{first['concepto']}: registrado {_money(first['registrado'])} frente a {_money(first['esperado'])} esperado."
            )
        elif month_check["diferencia"] != 0:
            note += (
                f" En el mes {label} ({month_label}) la suma de apuntes difiere {_money(month_check['diferencia'], signed=True)} "
                "solo por redondeo de importes con subcentavos a céntimos en los saldos."
            )
    return [KeepTogether([Paragraph("Saldos y resultado", heading3), table,
                          Paragraph(note, styles["BodyText"])])]


def _entries_table(section: dict, width: float, styles):
    cell = ParagraphStyle("ApunteCell", parent=styles["BodyText"], fontSize=8, leading=10)
    widths = [78, 82, 102, 72, 62, 62, width - 458]
    rows = [["Fecha", "Tipo", "Concepto", "Subconcepto", "Importe", "Saldo", "Vínculo / FX"]]
    for entry in section["entries"]:
        date, _, time = entry["fecha"].partition(" ")
        ref_parts = []
        if entry["transfer_link_id"]:
            ref_parts.append("Vínculo " + entry["transfer_link_id"][:8])
        if entry["exchange_rate"] is not None:
            scale = max(4, -entry["exchange_rate"].as_tuple().exponent) if entry["exchange_rate"].as_tuple().exponent < 0 else 4
            ref_parts.append("FX " + format(entry["exchange_rate"], f",.{scale}f").translate(str.maketrans(".", ",")))
        rows.append([
            Paragraph(f"{escape(date)}<br/>{escape(time)}", cell),
            Paragraph(escape(entry["tipo"]), cell),
            Paragraph(escape(entry["concepto"]), cell),
            Paragraph(escape(entry["subconcepto"] or "Sin subconcepto"), cell),
            Paragraph(_money(entry["importe"], signed=True), cell),
            Paragraph(_money(entry["saldo"]), cell),
            Paragraph("<br/>".join(escape(part) for part in ref_parts), cell),
        ])
    if not section["entries"]:
        rows.append(["Sin apuntes en este mes.", "", "", "", "", "", ""])
    table = LongTable(rows, colWidths=widths, repeatRows=1, splitInRow=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (4, 0), (5, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 0), (-1, -1), 0.3, LIGHT),
    ]))
    return table


class _ExtractTemplate(SimpleDocTemplate):
    def __init__(self, *args, account: str, month: str, **kwargs):
        super().__init__(*args, **kwargs)
        self.account = account
        self.month = month
        self.current_currency = None

    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and flowable.style.name == "Heading2":
            text = flowable.getPlainText()
            if text in ("EUR", "USD"):
                self.current_currency = text

    def afterPage(self):
        canvas = self.canv
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        label = f"{self.account} · {self.month}"
        if self.current_currency:
            label += f" · {self.current_currency}"
        canvas.drawString(self.leftMargin, 26, label)
        canvas.drawRightString(self.pagesize[0] - self.rightMargin, 26, f"Página {canvas.getPageNumber()}")
        canvas.restoreState()


def render_expense_pdf(name: str, month: str, previous: str, sections: list[dict], export_id: str) -> bytes:
    buffer = BytesIO()
    document = _ExtractTemplate(
        buffer, pagesize=A4, leftMargin=42, rightMargin=42, topMargin=42, bottomMargin=42,
        title=f"Extracto mensual · {name} · {month}", subject=f"Exportación {export_id}",
        account=name, month=month,
    )
    styles = getSampleStyleSheet()
    heading3 = ParagraphStyle("ExtractoHeading3", parent=styles["Heading3"], spaceBefore=6, spaceAfter=4)
    story = [
        Paragraph("Extracto mensual", styles["Title"]),
        Paragraph(escape(f"{name} · {month}"), styles["BodyText"]),
        Spacer(1, 6),
    ]
    for section_index, section in enumerate(sections):
        story.append(Paragraph(escape(section["currency"]), styles["Heading2"]))
        story.append(Paragraph("Resumen económico", heading3))
        story.append(_summary_table(section, document.width))
        story.append(Spacer(1, 6))
        story.append(Paragraph("Resumen por tipo", heading3))
        story.append(Paragraph("Importes firmados según su efecto en el saldo.", styles["BodyText"]))
        if section["byType"]:
            story.append(_by_type_table(section, document.width))
        else:
            story.append(Paragraph("Sin apuntes en este mes.", styles["BodyText"]))
        story.append(Spacer(1, 6))
        story.append(Paragraph("Desglose por concepto y subconcepto", heading3))
        if section["byType"]:
            story.extend(_detail_tables(section, document.width, styles))
        else:
            story.append(Paragraph("Sin apuntes en este mes.", styles["BodyText"]))
        story.extend(_balances_block(section, document.width, styles, heading3))
        story.append(Spacer(1, 6))
        story.append(Paragraph("Extracto de apuntes", heading3))
        story.append(_entries_table(section, document.width, styles))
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
