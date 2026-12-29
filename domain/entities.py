import uuid
from dataclasses import dataclass, field
from datetime import datetime

from domain.value_objects import AccountKind


@dataclass
class Movement:
    account_id: str
    occurred_at: datetime
    type: str
    concept: str
    amount: float
    balance: float = 0.0
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    exchange_rate: float | None = None
    """Tipo de cambio aplicado cuando este movimiento es una pata de una
    transferencia entre cuentas de distinta divisa: amount = importe de la
    otra pata * exchange_rate. None para cualquier movimiento que no sea
    una transferencia entre divisas distintas (incluida una transferencia
    entre dos cuentas de la misma divisa)."""
    transfer_link_id: uuid.UUID | None = None
    """UUID compartido por las dos patas de una transferencia. Un Ingreso
    solo es transferencia entrante si lleva este id; un concepto
    «Desde el trabajo» sin enlace cuenta como ingreso real."""
    subconcept: str | None = None
    currency: str | None = None


@dataclass
class Account:
    id: str
    name: str
    kind: AccountKind
    currency: str = "EUR"
    theme: str | None = None
    visible_panels: list[str] | None = None
    currency_origin: str | None = None
    second_currency_used: bool = False


@dataclass
class CashBudget:
    id: int
    account_id: str
    period_type: str
    year: int
    month: int
    amount: float
    currency: str | None = None


@dataclass
class PortfolioHolding:
    """Una fila de un CSV de carteras/ -- una aportación real a un ticker
    dentro de una cartera, en la fecha en que se hizo (no la fecha del
    nombre de fichero, que puede ser la de la última aportación).
    close_price_usd, note y current_price_usd son editables desde la UI.
    El PnL usa close_price_usd si ya se vendió; si no, current_price_usd
    (yfinance bajo demanda, no un stream en vivo). Los importes se expresan
    en la divisa nativa del lote (los campos con sufijo histórico _usd lo
    son también). capital_usd incluye la comisión de compra; fee_usd es
    metadato legado."""
    id: int
    account_id: str
    portfolio: str
    ticker: str
    company: str
    shares: float
    price_usd: float
    capital_usd: float
    contributed_at: str
    source_file: str
    fee_usd: float | None = None
    close_price_usd: float | None = None
    note: str | None = None
    current_price_usd: float | None = None
    """Último precio de mercado consultado (yfinance), solo informativo
    mientras la holding sigue abierta -- editable a mano o vía el refresh
    masivo (RefreshHoldingPricesUseCase). Deja de actualizarse una vez que
    close_price_usd tiene valor (la posición ya está cerrada)."""
    currency: str | None = None
    buy_commission: float = 0
    sale_commission: float = 0
