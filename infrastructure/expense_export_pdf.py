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
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from domain.exceptions import ExpenseExportConflict, ExpenseExportError


def _money(amount: float, signed: bool = False) -> str:
    rounded = round(amount, 2) or 0
    pattern = "+,.2f" if signed and rounded else ",.2f"
    return format(rounded, pattern).translate(str.maketrans(",.", ".,"))


def _comparison(values: list[float]) -> list[str]:
    current, previous = (round(value, 2) for value in values)
    return [_money(current), _money(previous), _money(current - previous, signed=True)]


def render_expense_pdf(name: str, month: str, previous: str, sections: list[dict], export_id: str) -> bytes:
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=42, rightMargin=42, topMargin=42, bottomMargin=42,
        title=f"Gastos mensuales · {name} · {month}", subject=f"Exportación {export_id}",
    )
    styles = getSampleStyleSheet()
    detail_style = ParagraphStyle("Subconcept", parent=styles["BodyText"], leftIndent=12, textColor=colors.HexColor("#475569"))
    story = [
        Paragraph("Gastos mensuales", styles["Title"]),
        Paragraph(escape(f"{name} · {month}"), styles["BodyText"]),
        Spacer(1, 12),
    ]
    for section in sections:
        story.append(Paragraph(escape(section["currency"]), styles["Heading2"]))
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
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
            ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#f1f5f9")),
            ("FONTNAME", (0, 0), (-1, 1), "Helvetica-Bold"),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor("#e2e8f0")),
        ]))
        story.extend([table, Spacer(1, 12)])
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
