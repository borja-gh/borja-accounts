import csv
import io
from decimal import Decimal

HEADERS = (
    "Cuenta", "Fecha", "Moneda", "Tipo", "Tipo original", "Concepto",
    "Subconcepto", "Importe", "Saldo", "ID", "TransferLinkId", "ExchangeRate",
)


def _plain(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _amount(value: Decimal, signed: bool) -> str:
    text = _plain(value)
    return f"+{text}" if signed and value >= 0 else text


def render_extract_csv(account_id: str, month: str, entries: list[dict]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=";", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(HEADERS)
    for entry in entries:
        writer.writerow([
            account_id,
            entry["fecha"],
            entry["moneda"] or "",
            entry["tipo"],
            entry["tipoOriginal"],
            entry["concepto"],
            entry["subconcepto"] or "",
            _amount(entry["importe"], signed=True),
            _plain(entry["saldo"]),
            entry["id"],
            entry["transfer_link_id"] or "",
            _plain(entry["exchange_rate"]) if entry["exchange_rate"] is not None else "",
        ])
    return ("\ufeff" + output.getvalue()).encode("utf-8")
