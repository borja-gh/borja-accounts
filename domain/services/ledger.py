"""
Invariantes del "libro mayor" de una cuenta: recálculo de saldo y validación
tipo/concepto. Traducido literalmente desde app.py (Flask) — no importa
pandas, FastAPI ni nada de application/infrastructure: es dominio puro,
testeable sin un framework HTTP ni un DataFrame de por medio.
"""
from domain.entities import Movement
from domain.exceptions import (
    AlreadyClosedBetError,
    EmptyConceptError,
    InvalidMovementTypeError,
    InvalidTransferError,
    MissingSourceMovementError,
)
from domain.value_objects import AccountKind, TIPOS_POR_KIND, TIPOS_POSITIVOS


class LedgerService:
    def __init__(self, positive_types=TIPOS_POSITIVOS, types_by_kind=TIPOS_POR_KIND):
        self.positive_types = positive_types
        self.types_by_kind = types_by_kind

    def recalculate_balances(self, movements: list[Movement]) -> list[Movement]:
        """Barrido completo desde cero, en el orden dado (el llamador es
        responsable de ordenar por fecha antes). Redondeo por fila, no del
        acumulador — preserva el comportamiento exacto de recalcular_saldo()
        del app.py original.

        Inversión/Inversión_r son un par especial, no una clasificación
        positivo/negativo simple (ver el comentario en value_objects.py):
        abrir una posición no toca el saldo -- se acumula el invertido por
        concepto -- y cerrarla solo mueve el saldo por la ganancia/pérdida
        neta (lo devuelto menos lo invertido en ese concepto), nunca por el
        importe devuelto bruto."""
        balances: dict[str | None, float] = {}
        invested: dict[tuple[str | None, str], float] = {}
        for m in movements:
            saldo = balances.get(m.currency, 0.0)
            key = (m.currency, m.concept)
            if m.type == "Inversión":
                invested[key] = invested.get(key, 0.0) + m.amount
            elif m.type == "Inversión_r":
                saldo += m.amount - invested.get(key, 0.0)
            elif m.type in self.positive_types:
                saldo += m.amount
            else:
                saldo -= m.amount
            balances[m.currency] = saldo
            m.balance = round(saldo, 2)
        return movements

    def validate_type_and_concept(
        self, kind: AccountKind, movements: list[Movement], tipo: str, concepto: str,
        subconcepto: str | None = None, exclude_id=None, *, currency: str | None = None,
    ) -> None:
        """Lanza una DomainError si la combinación tipo/concepto no es válida
        para este kind de cuenta. exclude_id excluye ese movimiento de la
        comprobación (útil al editar)."""
        if tipo not in self.types_by_kind.get(kind, []):
            raise InvalidMovementTypeError(f"Tipo '{tipo}' no válido para esta cuenta")
        if not concepto:
            raise EmptyConceptError("El concepto no puede estar vacío")
        check = [
            m for m in movements
            if m.id != exclude_id and (currency is None or m.currency == currency)
        ]

        if tipo in ("Inversión_r", "Apuestas_r"):
            tipo_origen = "Inversión" if tipo == "Inversión_r" else "Apuestas"
            key_matches = lambda m: m.concept == concepto and (tipo != "Apuestas_r" or m.subconcept == subconcepto)
            if not any(m.type == tipo_origen and key_matches(m) for m in check):
                raise MissingSourceMovementError(f"No existe '{tipo_origen}' con concepto '{concepto}'")
            if tipo == "Apuestas_r" and any(m.type == "Apuestas_r" and key_matches(m) for m in check):
                raise AlreadyClosedBetError(f"La apuesta '{concepto}' ya tiene retorno registrado")

    def validate_edit(self, kind: AccountKind, movements: list[Movement], original: Movement, edited: Movement) -> None:
        if edited.type != original.type and (
            original.transfer_link_id is not None or "Transferencia" in (original.type, edited.type)
        ) and not (
            kind == AccountKind.CASH and original.type == "Transferencia"
            and original.transfer_link_id is None and edited.type == "Gasto"
        ):
            raise InvalidTransferError("Las transferencias no se pueden reclasificar")

        self.validate_type_and_concept(
            kind, movements, edited.type, edited.concept, edited.subconcept,
            exclude_id=original.id, currency=edited.currency,
        )
        if original.type in ("Apuestas", "Inversión"):
            def matches(m: Movement) -> bool:
                return (m.currency, m.concept) == (original.currency, original.concept) and (
                    original.type != "Apuestas" or m.subconcept == original.subconcept
                )

            if edited.type == original.type and matches(edited):
                return
            if any(m.type == original.type + "_r" and matches(m) for m in movements) and not any(
                m.id != original.id and m.type == original.type and matches(m) for m in movements
            ):
                raise MissingSourceMovementError(f"La edición dejaría un retorno de '{original.concept}' sin su movimiento de origen")
