"""Enriquecimiento OpenAPI de la API de agentes.

La documentación de cada operación vive aquí, no en los decoradores de
``agent_api.py``: una única tabla por ``operationId`` con grant exacto,
tipo de cuenta y requisito de pareja en transferencias, parámetros,
ejemplo sintético y el conjunto de errores realmente alcanzables por esa
operación. ``build_openapi`` genera el esquema con FastAPI y lo enriquece
sin tocar lógica ni persistencia. ``filter_openapi_for_token`` lo recorta
por token a las operaciones disponibles según esos metadatos y poda los
esquemas no alcanzables por las operaciones conservadas.

Los ejemplos son sintéticos y se validan contra los modelos Pydantic en
``tests/test_openapi_contract.py``. Los códigos de error ``400`` y los
``404`` de cierres/renombrado salen de ``DomainError`` (``business_rule``);
el resto, de ``AgentAPIError``.
"""

from copy import deepcopy
from fastapi.openapi.utils import get_openapi

# -- Constantes sintéticas ---------------------------------------------------

ACCOUNT = "synthetic-cash"
OTHER_ACCOUNT = "synthetic-other"
USD_ACCOUNT = "synthetic-usd"
INVESTMENT_ACCOUNT = "synthetic-investment"
MOVEMENT_ID = "11111111-1111-4111-8111-111111111111"
MOVEMENT_VERSION = "1"
BUDGET_ID = 7
HOLDING_ID = 3
HASH_VERSION = "0123456789abcdef"
REFERENCE = "2025-01-15T12:00:00"
PORTFOLIO = "Synthetic portfolio"
TICKER = "SYN"

# -- Ejemplos de respuesta ---------------------------------------------------


def _movement():
    return {
        "id": MOVEMENT_ID,
        "occurred_at": "2025-01-10T12:00:00",
        "type": "Gasto",
        "concept": "Synthetic market",
        "subconcept": "Market",
        "amount": 10.0,
        "currency": "EUR",
        "editable": True,
        "version": MOVEMENT_VERSION,
    }


def _budget():
    return {
        "id": BUDGET_ID, "account_id": ACCOUNT, "period_type": "month",
        "year": 2025, "month": 1, "amount": 500.0, "currency": "EUR",
        "version": HASH_VERSION,
    }


def _holding():
    return {
        "id": HOLDING_ID, "portfolio": PORTFOLIO, "ticker": TICKER,
        "company": "Synthetic company", "shares": 4.0, "price": 100.0,
        "capital": 401.5, "buy_commission": 1.5, "sale_commission": 0.0,
        "close_price": None, "current_price": None, "note": None,
        "contributed_at": "2025-01-02T10:00:00", "currency": "EUR",
        "pnl": None, "version": HASH_VERSION,
    }


def _monthly_section():
    summary = {"ingresos": 100.0, "gastosBrutos": 10.0, "devoluciones": 0.0,
               "gastosNetos": 10.0, "balance": 90.0}
    reconciliation = {"saldoInicial": 0.0, "resultado": 90.0,
                      "transferenciasEntrantes": 0.0, "transferenciasSalientes": 0.0,
                      "transferencias": 0.0, "otros": 0.0, "saldoFinal": 90.0}
    check = {"variacion": 90.0, "extracto": 90.0, "diferencia": 0.0,
             "estado": "exacto", "discrepancias": []}
    return {
        "currency": "EUR", "month": "2025-01", "previous": "2024-12",
        "summary": summary, "previousSummary": dict(summary), "byType": [],
        "entries": [{"fecha": "2025-01-10", "tipo": "Gasto",
                     "concepto": "Synthetic market", "subconcepto": "Market",
                     "importe": 10.0}],
        "reconciliation": reconciliation, "previousReconciliation": dict(reconciliation),
        "check": check, "previousCheck": dict(check),
    }


# -- Errores -----------------------------------------------------------------

ERROR_DEFAULTS = {
    401: ("Token ausente, inválido, revocado o caducado.",
          "invalid_token", "Envía Authorization: Bearer con un token vigente."),
    403: ("El token no concede el permiso en la cuenta indicada.",
          "permission_denied", "El token no concede esta operación en esta cuenta."),
    404: ("Recurso no encontrado en la cuenta indicada.",
          "movement_not_found", "Movimiento no encontrado en esta cuenta."),
    409: ("Conflicto con el estado actual del recurso.",
          "protected_movement", "Este movimiento se gestiona exclusivamente desde la aplicación local."),
    412: ("Versión obsoleta: el recurso cambió tras la lectura. Relee y reaplica con el nuevo ETag.",
          "stale_version", "El recurso ha cambiado. Lee de nuevo y reaplica el cambio con su nuevo ETag."),
    422: ("Petición inválida según el esquema o una regla de validación de la integración.",
          "validation_error", "Corrige la petición según el mensaje."),
    428: ("Falta el encabezado If-Match con el ETag del recurso.",
          "version_required", "Envía If-Match con el ETag obtenido al leer el recurso."),
}

# Descripciones de error 400 (siempre `business_rule`, vía DomainError).
BUSINESS_RULE = ("business_rule", "Corrige la regla financiera indicada por el mensaje.")


def _error_response(status, override=None):
    if override is not None:
        description, code, message = override
    else:
        description, code, message = ERROR_DEFAULTS[status]
    return {
        "description": description,
        "content": {"application/json": {
            "schema": {"$ref": "#/components/schemas/ErrorResponse"},
            "example": {"error": {"code": code, "message": message}},
        }},
    }


def _err(*statuses):
    return list(statuses)


def _override(description, code, message):
    return (description, code, message)


# -- Parámetros genéricos ----------------------------------------------------

GENERIC_PARAMS = {
    "account_id": ("Cuenta por su identificador (slug) en la URL. Debe estar concedida por el token.",
                   ACCOUNT),
    "movement_id": ("UUID real del movimiento, tal como devuelve el listado o el recibo.",
                    MOVEMENT_ID),
    "budget_id": ("Identificador numérico del presupuesto, tal como devuelve el listado.",
                  BUDGET_ID),
    "holding_id": ("Identificador numérico del lote, tal como devuelve el listado.",
                   HOLDING_ID),
    "month": ("Mes del informe en formato AAAA-MM, por ejemplo 2025-01. Solo cuentas CASH.",
              "2025-01"),
    "currency": ("EUR o USD. En cuentas MIXED es obligatoria; en cuentas fijas debe coincidir "
                 "con su divisa. La divisa se elige por cuenta, no por token.", "EUR"),
    "offset": ("Primer movimiento a devolver (0-based).", 0),
    "limit": ("Máximo de movimientos por página, entre 1 y 200.", 50),
    "date_from": ("Fecha y hora local inclusiva, sin zona horaria, entre 1900 y 2200.",
                  "2025-01-01T00:00:00"),
    "date_to": ("Fecha y hora local inclusiva, sin zona horaria. Debe ser posterior o igual a date_from.",
                "2025-01-31T23:59:59"),
    "type": ("Tipo exacto: Gasto, Devolución, Ingreso, Nómina o Transferencia.", "Gasto"),
    "concept": ("Concepto exacto, sensible a mayúsculas y acentos.", "Synthetic market"),
    "at": ("Saldo hasta esta fecha y hora local, inclusiva. Sin `at`, saldo actual.", REFERENCE),
    "range": ("Ventana de meses de calendario: `all` (por defecto), `1m`, `3m`, `6m`, "
              "`year` (con `year`) o `custom` (con `year`=`AAAA-MM:AAAA-MM`).", "all"),
    "year": ("Año de la ventana cuando `range=year`; rango `AAAA-MM:AAAA-MM` cuando "
             "`range=custom`.", 2025),
    "reference": ("Instante de referencia de la ventana (UTC con zona). Sin él se usa el actual.",
                  REFERENCE + "+00:00"),
    "period_type": ("Periodo del presupuesto: `month` o `year`.", "month"),
    "kpi_type": ("Periodo de los KPIs: `mes` (por defecto), `trimestre`, `año` o `custom` "
                 "(requiere `custom_range`).", "mes"),
    "custom_range": ("Rango `AAAA-MM:AAAA-MM` inclusivo, solo con `kpi_type=custom`.",
                     "2025-01:2025-03"),
    "fx_rates": ("JSON de divisa origen a tasa explícita hacia la divisa destino, por ejemplo "
                 "`{\"USD\": 1.08}`. Obligatorio para cada divisa distinta de la destino; "
                 "nunca se consulta un mercado.", '{"USD": 1.08}'),
    "idempotency-key": ("Clave opcional en el esquema, obligatoria en la operación: 1 a 200 "
                        "caracteres. Se aísla por token y cuenta (en transferencias, por el "
                        "origen). Repetir la misma clave y cuerpo devuelve el recibo original; "
                        "otro cuerpo con la misma clave devuelve 409.", "synthetic-key-1"),
    "if-match": ("ETag fuerte exacto, entre comillas, obtenido al leer el recurso "
                 "(por ejemplo `\"1\"` o `\"0123456789abcdef\"`). Ausente: 428. Obsoleto: 412.",
                 '"1"'),
}


# -- Tabla de operaciones ----------------------------------------------------
# errors: solo los alcanzables. error_overrides: (descripción, código, mensaje)
# donde difieren del valor por defecto.

OPERATIONS = {
    "listGrantedAccounts": {
        "grant": None,
        "kind": None,
        "requires_pair": False,
        "summary": "Listar cuentas concedidas",
        "description": "Sin permiso concreto: basta un token vigente. Devuelve solo las cuentas "
                       "concedidas, con sus permisos efectivos. No incluye saldos ni configuración.",
        "tags": ["Cuentas"],
        "errors": _err(401),
        "response_example": [{
            "id": ACCOUNT, "name": "Synthetic cash", "kind": "CASH", "currency": "EUR",
            "permissions": ["movements:read", "balances:read"],
        }],
    },
    "listMovements": {
        "grant": 'movements:read',
        "kind": None,
        "requires_pair": False,
        "summary": "Listar movimientos de una cuenta",
        "description": "Requiere `movements:read` en la cuenta. Los filtros de fecha son inclusivos, "
                       "tipo y concepto son exactos y el orden es cronológico estable. Los "
                       "movimientos no incluyen saldo ni enlaces; las patas de transferencia "
                       "ocultan concepto y subconcepto. `editable` depende de `movements:update`.",
        "tags": ["Movimientos"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {400: _override(
            "Divisa incompatible con la cuenta o cuenta no encontrada.",
            *BUSINESS_RULE)},
        "response_example": {"items": [_movement()], "total": 1, "offset": 0, "limit": 50},
    },
    "createMovement": {
        "grant": 'movements:create',
        "kind": None,
        "requires_pair": False,
        "summary": "Crear un movimiento",
        "description": "Requiere `movements:create` en la cuenta e `Idempotency-Key`. Tipos: Gasto, "
                       "Devolución, Ingreso o Nómina; la cuenta puede restringirlos. En cuentas "
                       "MIXED el cuerpo debe llevar `currency` EUR o USD. Devuelve solo el recibo "
                       "`{id, version}` y la cabecera `ETag`; relee para ver el movimiento.",
        "tags": ["Movimientos"],
        "errors": _err(400, 401, 403, 409, 422),
        "error_overrides": {
            400: _override("Regla de negocio incumplida para la cuenta o el tipo.",
                           *BUSINESS_RULE),
            409: _override("La clave idempotente ya se usó con otro cuerpo.",
                           "idempotency_conflict",
                           "La clave ya se usó con otro cuerpo; usa una clave nueva."),
        },
        "request_example": {
            "type": "Gasto", "concept": "Synthetic market", "subconcept": "Market",
            "amount": 10.0, "currency": "EUR", "occurred_at": "2025-01-10T12:00:00",
        },
        "response_example": {"id": MOVEMENT_ID, "version": MOVEMENT_VERSION},
        "success": "Recibo del movimiento creado; la cabecera ETag es su versión.",
    },
    "getMovement": {
        "grant": 'movements:read',
        "kind": None,
        "requires_pair": False,
        "summary": "Consultar un movimiento",
        "description": "Requiere `movements:read` en la cuenta. Devuelve el movimiento y su versión "
                       "en la cabecera `ETag`; úsala como `If-Match` al editar o borrar.",
        "tags": ["Movimientos"],
        "errors": _err(401, 403, 404, 422),
        "error_overrides": {404: _override("Movimiento no encontrado en esta cuenta.",
                                           "movement_not_found",
                                           "Movimiento no encontrado en esta cuenta.")},
        "response_example": _movement(),
    },
    "updateMovement": {
        "grant": 'movements:update',
        "kind": None,
        "requires_pair": False,
        "summary": "Editar un movimiento ordinario",
        "description": "Requiere `movements:update` en la cuenta e `If-Match` con el ETag de la "
                       "lectura. Solo movimientos ordinarios sin enlace; aperturas, transferencias "
                       "y movimientos ligados a lotes devuelven 409. Subconjunto no vacío de "
                       "campos; `subconcept: null` lo elimina, el resto no admite null. Cambiar la "
                       "divisa registra el importe en la nueva moneda sin conversión.",
        "tags": ["Movimientos"],
        "errors": _err(400, 401, 403, 404, 409, 412, 422, 428),
        "error_overrides": {
            400: _override("Regla de negocio incumplida para la cuenta o el tipo.",
                           *BUSINESS_RULE),
            404: _override("Movimiento no encontrado en esta cuenta.",
                           "movement_not_found",
                           "Movimiento no encontrado en esta cuenta."),
            409: _override("Movimiento protegido: apertura, transferencia o ligado a un lote.",
                           "protected_movement",
                           "Este movimiento se gestiona exclusivamente desde la aplicación local."),
        },
        "request_example": {"amount": 13.5, "subconcept": "Synthetic market corrected"},
        "response_example": {"id": MOVEMENT_ID, "version": "2"},
        "success": "Recibo con la versión nueva; la cabecera ETag la repite.",
    },
    "deleteMovement": {
        "grant": 'movements:delete',
        "kind": None,
        "requires_pair": False,
        "summary": "Borrar un movimiento ordinario",
        "description": "Requiere `movements:delete` en la cuenta e `If-Match`. Borra solo "
                       "movimientos ordinarios; aperturas, patas de transferencia y movimientos "
                       "ligados a lotes devuelven 409. Éxito: 204 sin cuerpo. Tras un 412, relee "
                       "el movimiento antes de reintentar.",
        "tags": ["Movimientos"],
        "errors": _err(401, 403, 404, 409, 412, 422, 428),
        "error_overrides": {
            404: _override("Movimiento no encontrado en esta cuenta.",
                           "movement_not_found",
                           "Movimiento no encontrado en esta cuenta."),
            409: _override("Movimiento protegido: apertura, transferencia o ligado a un lote.",
                           "protected_movement",
                           "Aperturas y movimientos ligados a lotes no pueden borrarse por la API de agentes."),
        },
        "success": "Borrado. Sin cuerpo.",
    },
    "listMovementConcepts": {
        "grant": 'movements:read',
        "kind": None,
        "requires_pair": False,
        "summary": "Listar conceptos y subconceptos históricos",
        "description": "Requiere `movements:read` en la cuenta. Catálogo de todo el histórico, "
                       "agrupado por tipo; excluye transferencias y sus movimientos enlazados. "
                       "Los filtros `type` y `currency` son exactos.",
        "tags": ["Movimientos"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {400: _override(
            "Divisa incompatible con la cuenta o cuenta no encontrada.",
            *BUSINESS_RULE)},
        "response_example": [{"type": "Gasto", "concepts": [
            {"concept": "Synthetic market", "subconcepts": ["Market"]}]}],
    },
    "getAccountBalance": {
        "grant": 'balances:read',
        "kind": None,
        "requires_pair": False,
        "summary": "Consultar el saldo de una cuenta",
        "description": "Requiere `balances:read` en la cuenta. Saldo nativo, o hasta la fecha "
                       "`at` (inclusiva) si se envía. En cuentas MIXED, `currency` es obligatoria. "
                       "En cuentas INVESTMENT el saldo deriva del ledger de inversión.",
        "tags": ["Saldos"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {400: _override(
            "Divisa incompatible con la cuenta o cuenta no encontrada.",
            *BUSINESS_RULE)},
        "response_example": {"account_id": ACCOUNT, "currency": "EUR", "balance": 90.0,
                             "at": "2025-01-15T12:00:00"},
    },
    "getNetExpenses": {
        "grant": 'expenses:read',
        "kind": None,
        "requires_pair": False,
        "summary": "Gasto neto por concepto",
        "description": "Requiere `expenses:read` en la cuenta. Calcula Gasto menos Devolución en la "
                       "moneda seleccionada. Las transferencias enlazadas son neutras; en CASH las "
                       "salidas sin enlace se agrupan en `Transferencias externas`.",
        "tags": ["Saldos"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {400: _override(
            "Divisa incompatible con la cuenta o cuenta no encontrada.",
            *BUSINESS_RULE)},
        "response_example": {"account_id": ACCOUNT, "currency": "EUR", "total": 10.0,
                             "concepts": [{"concept": "Synthetic market",
                                           "net_expense": 10.0}]},
    },
    "listBudgets": {
        "grant": 'budgets:read',
        "kind": 'CASH',
        "requires_pair": False,
        "summary": "Listar presupuestos",
        "description": "Requiere `budgets:read` en la cuenta. Solo cuentas CASH. Cada "
                       "presupuesto incluye su `version` (hash del estado almacenado) para usar "
                       "como `If-Match`.",
        "tags": ["Presupuestos"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {400: _override(
            "Los presupuestos solo existen en cuentas CASH, o la divisa no es compatible.",
            *BUSINESS_RULE)},
        "response_example": [_budget()],
    },
    "createBudget": {
        "grant": 'budgets:write',
        "kind": 'CASH',
        "requires_pair": False,
        "summary": "Crear un presupuesto",
        "description": "Requiere `budgets:write` en la cuenta e `Idempotency-Key`. Solo cuentas "
                       "CASH. Si ya existe uno para ese periodo y divisa, devuelve 409: edítalo "
                       "con PATCH e If-Match. El replay con la misma clave y cuerpo tiene "
                       "precedencia sobre el conflicto.",
        "tags": ["Presupuestos"],
        "errors": _err(400, 401, 403, 409, 422),
        "error_overrides": {
            400: _override("Periodo o cuenta no válidos para un presupuesto.",
                           *BUSINESS_RULE),
            409: _override("Ya existe un presupuesto para ese periodo y divisa, o la clave "
                           "idempotente se reutilizó con otro cuerpo.",
                           "budget_exists",
                           "Ya existe un presupuesto para ese periodo y divisa; edítalo con PATCH e If-Match."),
        },
        "request_example": {"period_type": "month", "year": 2025, "month": 1,
                            "amount": 500.0, "currency": "EUR"},
        "response_example": _budget(),
        "success": "Presupuesto creado; la cabecera ETag es su versión.",
    },
    "getBudgetStatus": {
        "grant": 'budgets:read',
        "kind": 'CASH',
        "requires_pair": False,
        "summary": "Estado de un presupuesto",
        "description": "Requiere `budgets:read` en la cuenta. Solo cuentas CASH. Gastado, "
                       "restante y porcentaje del periodo indicado, con `reference` como fecha de "
                       "corte cuando se envía.",
        "tags": ["Presupuestos"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {400: _override(
            "Periodo o cuenta no válidos para un presupuesto.",
            *BUSINESS_RULE)},
        "response_example": {
            "periodType": "month", "year": 2025, "month": 1, "budgetId": BUDGET_ID,
            "budget": 500.0, "spent": 10.0, "remaining": 490.0, "percentage": 2.0,
            "overBudget": False,
        },
    },
    "getBudget": {
        "grant": 'budgets:read',
        "kind": 'CASH',
        "requires_pair": False,
        "summary": "Consultar un presupuesto",
        "description": "Requiere `budgets:read` en la cuenta. Devuelve el presupuesto y su versión "
                       "en la cabecera `ETag` para editarlo o borrarlo.",
        "tags": ["Presupuestos"],
        "errors": _err(400, 401, 403, 404, 422),
        "error_overrides": {
            400: _override("Divisa incompatible con la cuenta o cuenta no encontrada.",
                           *BUSINESS_RULE),
            404: _override("Presupuesto no encontrado en esta cuenta.",
                           "budget_not_found", "Presupuesto no encontrado en esta cuenta."),
        },
        "response_example": _budget(),
    },
    "updateBudget": {
        "grant": 'budgets:write',
        "kind": 'CASH',
        "requires_pair": False,
        "summary": "Cambiar el importe de un presupuesto",
        "description": "Requiere `budgets:write` en la cuenta e `If-Match`. Solo cambia "
                       "`amount`: periodo y divisa son fijos tras el alta.",
        "tags": ["Presupuestos"],
        "errors": _err(401, 403, 404, 412, 422, 428),
        "error_overrides": {404: _override("Presupuesto no encontrado en esta cuenta.",
                                           "budget_not_found",
                                           "Presupuesto no encontrado en esta cuenta.")},
        "request_example": {"amount": 550.0},
        "response_example": {**_budget(), "amount": 550.0},
        "success": "Presupuesto actualizado; la cabecera ETag es su versión nueva.",
    },
    "deleteBudget": {
        "grant": 'budgets:delete',
        "kind": 'CASH',
        "requires_pair": False,
        "summary": "Borrar un presupuesto",
        "description": "Requiere `budgets:delete` en la cuenta (no basta `budgets:write`) e "
                       "`If-Match`. Éxito: 204 sin cuerpo.",
        "tags": ["Presupuestos"],
        "errors": _err(401, 403, 404, 412, 422, 428),
        "error_overrides": {404: _override("Presupuesto no encontrado en esta cuenta.",
                                           "budget_not_found",
                                           "Presupuesto no encontrado en esta cuenta.")},
        "success": "Borrado. Sin cuerpo.",
    },
    "listTransfers": {
        "grant": 'transfers:read',
        "kind": None,
        "requires_pair": False,
        "summary": "Informe de transferencias enlazadas",
        "description": "Requiere `transfers:read` en la cuenta indicada. Totales de por vida y "
                       "movimientos de la ventana, sin etiquetas ni conceptos de la contraparte. "
                       "Solo transferencias enlazadas; las salidas sin enlace no aparecen.",
        "tags": ["Transferencias"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {400: _override(
            "Divisa incompatible con la cuenta o cuenta no encontrada.",
            *BUSINESS_RULE)},
        "response_example": {
            "lifetimeRec": 0.0, "lifetimeSent": 20.0, "lifetimeNet": -20.0,
            "totalCount": 1, "items": [{"fecha": "2025-01-04 10:00:00", "dir": "out",
                                        "total": 20.0}],
        },
    },
    "createTransfer": {
        "grant": 'transfers:write',
        "kind": None,
        "requires_pair": True,
        "summary": "Crear una transferencia entre cuentas",
        "description": "Requiere `transfers:write` en el origen **y** en el destino e "
                       "`Idempotency-Key` (aislada por token y origen). Crea ambas patas en una "
                       "transacción y devuelve el recibo con el UUID real y la versión de cada "
                       "pata. Si las divisas difieren, `exchange_rate` es obligatorio y explícito "
                       "(divisa origen → destino): nunca se consulta un mercado; sin él, 400.",
        "tags": ["Transferencias"],
        "errors": _err(400, 401, 403, 409, 422),
        "error_overrides": {
            400: _override("Transferencia inválida: FX explícito ausente entre divisas "
                           "distintas, destino o importe no válidos.",
                           *BUSINESS_RULE),
            409: _override("La clave idempotente ya se usó con otro cuerpo.",
                           "idempotency_conflict",
                           "La clave ya se usó con otro cuerpo; usa una clave nueva."),
        },
        "request_example": {
            "destination_account_id": USD_ACCOUNT, "amount": 20.0,
            "occurred_at": "2025-01-04T10:00:00", "origin_currency": "EUR",
            "destination_currency": "USD", "exchange_rate": 1.1, "subconcept": "Synthetic FX",
        },
        "response_example": {"legs": [
            {"account_id": ACCOUNT, "id": MOVEMENT_ID, "version": "1"},
            {"account_id": USD_ACCOUNT,
             "id": "22222222-2222-4222-8222-222222222222", "version": "1"},
        ]},
        "success": "Ambas patas creadas. No devuelve concepto ni subconcepto.",
    },
    "updateTransfer": {
        "grant": 'transfers:write',
        "kind": None,
        "requires_pair": True,
        "summary": "Editar fecha o subconcepto de una transferencia",
        "description": "Requiere `transfers:write` en ambas cuentas e `If-Match` con el ETag de "
                       "una pata. Edita fecha o subconcepto de ambas patas; importe, divisa y tipo "
                       "son fijos: para cambiarlos, borra y recrea. Identifica la pata por su "
                       "UUID real (también en transferencias FX dentro de una cuenta MIXED).",
        "tags": ["Transferencias"],
        "errors": _err(400, 401, 403, 404, 409, 412, 422, 428),
        "error_overrides": {
            400: _override("Regla de negocio incumplida al editar la pata.",
                           *BUSINESS_RULE),
            404: _override("Movimiento no encontrado en esta cuenta.",
                           "movement_not_found",
                           "Movimiento no encontrado en esta cuenta."),
            409: _override("El movimiento no es una pata enlazada o falta la contraparte.",
                           "protected_movement",
                           "Este movimiento no es una pata de transferencia enlazada."),
        },
        "request_example": {"subconcept": "Synthetic note corrected"},
        "response_example": {"id": MOVEMENT_ID, "version": "2"},
        "success": "Pata actualizada; la cabecera ETag es su versión nueva.",
    },
    "deleteTransfer": {
        "grant": 'transfers:delete',
        "kind": None,
        "requires_pair": True,
        "summary": "Borrar una transferencia",
        "description": "Requiere `transfers:delete` en ambas cuentas (no basta `transfers:write`) "
                       "e `If-Match`. Borra ambas patas en una transacción. Éxito: 204 sin cuerpo.",
        "tags": ["Transferencias"],
        "errors": _err(400, 401, 403, 404, 409, 412, 422, 428),
        "error_overrides": {
            400: _override("Regla de negocio incumplida al borrar la pata.",
                           *BUSINESS_RULE),
            404: _override("Movimiento no encontrado en esta cuenta.",
                           "movement_not_found",
                           "Movimiento no encontrado en esta cuenta."),
            409: _override("El movimiento no es una pata enlazada o falta la contraparte.",
                           "protected_movement",
                           "Este movimiento no es una pata de transferencia enlazada."),
        },
        "success": "Ambas patas borradas. Sin cuerpo.",
    },
    "listHoldings": {
        "grant": 'holdings:read',
        "kind": 'INVESTMENT',
        "requires_pair": False,
        "summary": "Listar lotes abiertos",
        "description": "Requiere `holdings:read` en la cuenta. Solo lotes sin precio de cierre; "
                       "comisión de compra y de venta separadas. Los precios y el FX nunca se "
                       "refrescan por esta API.",
        "tags": ["Cartera"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {400: _override(
            "Divisa incompatible con la cuenta o cuenta no encontrada.",
            *BUSINESS_RULE)},
        "response_example": [_holding()],
    },
    "createHolding": {
        "grant": 'holdings:write',
        "kind": 'INVESTMENT',
        "requires_pair": False,
        "summary": "Registrar una compra (lote)",
        "description": "Requiere `holdings:write` en la cuenta e `Idempotency-Key`. Solo cuentas "
                       "INVESTMENT. Basta con dos de `shares`, `price` y `capital`; el tercero se "
                       "deriva. La compra se registra a coste y no mueve el saldo. Devuelve solo "
                       "el recibo `{id, version}`.",
        "tags": ["Cartera"],
        "errors": _err(400, 401, 403, 409, 422),
        "error_overrides": {
            400: _override("Lote inválido para la cuenta o los importes.",
                           *BUSINESS_RULE),
            409: _override("La clave idempotente ya se usó con otro cuerpo.",
                           "idempotency_conflict",
                           "La clave ya se usó con otro cuerpo; usa una clave nueva."),
        },
        "request_example": {
            "portfolio": PORTFOLIO, "ticker": TICKER, "company": "Synthetic company",
            "shares": 4.0, "price": 100.0, "buy_commission": 1.5,
            "occurred_at": "2025-01-02T10:00:00", "currency": "EUR",
        },
        "response_example": {"id": HOLDING_ID, "version": HASH_VERSION},
        "success": "Lote creado; la cabecera ETag es su versión.",
    },
    "listClosedHoldings": {
        "grant": 'holdings:read',
        "kind": 'INVESTMENT',
        "requires_pair": False,
        "summary": "Listar lotes cerrados",
        "description": "Requiere `holdings:read` en la cuenta. Lotes con precio de cierre, "
                       "comisiones separadas, importe vendido y PnL.",
        "tags": ["Cartera"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {400: _override(
            "Divisa incompatible con la cuenta o cuenta no encontrada.",
            *BUSINESS_RULE)},
        "response_example": [{
            "id": HOLDING_ID, "portfolio": PORTFOLIO, "ticker": TICKER,
            "company": "Synthetic company", "shares": 4.0, "avgPrice": 100.0,
            "capital": 401.5, "closePrice": 121.005, "proceeds": 481.77,
            "buyCommission": 1.5, "saleCommission": 2.25, "pnl": 80.27,
            "pnlPct": 19.97, "contributedAt": "2025-01-02T10:00:00",
            "closedAt": "2025-01-04T10:00:00", "currency": "EUR",
        }],
    },
    "getPortfolioReport": {
        "grant": 'holdings:read',
        "kind": 'INVESTMENT',
        "requires_pair": False,
        "summary": "Informe de carteras",
        "description": "Requiere `holdings:read` en la cuenta. Posiciones abiertas por cartera y "
                       "posiciones cerradas con PnL, en la ventana indicada.",
        "tags": ["Cartera"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {400: _override(
            "Divisa incompatible con la cuenta o ventana no válida.",
            *BUSINESS_RULE)},
        "response_example": {
            "totalInv": 401.5, "totalCarteras": 1, "totalPnL": 0.0, "totalRoi": 0.0,
            "closedCount": 0, "openCount": 1, "openTotal": 401.5,
            "openPositions": [{"concepto": PORTFOLIO, "fi": "2025-01-02", "invertido": 401.5,
                               "pnl": None, "pnlPct": None, "holdings": [
                                   {"id": HOLDING_ID, "ticker": TICKER,
                                    "company": "Synthetic company", "shares": 4.0,
                                    "avgPrice": 100.0, "capital": 401.5,
                                    "buyCommission": 1.5, "saleCommission": 0.0,
                                    "closePrice": None, "currentPrice": None,
                                    "pnl": None, "pnlPct": None, "note": None}]}],
            "closedPositions": [],
        },
    },
    "getHolding": {
        "grant": 'holdings:read',
        "kind": 'INVESTMENT',
        "requires_pair": False,
        "summary": "Consultar un lote",
        "description": "Requiere `holdings:read` en la cuenta. Devuelve el lote y su versión en la "
                       "cabecera `ETag` para editarlo o cerrarlo.",
        "tags": ["Cartera"],
        "errors": _err(401, 403, 404, 422),
        "error_overrides": {404: _override("Lote no encontrado en esta cuenta.",
                                           "holding_not_found",
                                           "Lote no encontrado en esta cuenta.")},
        "response_example": _holding(),
    },
    "updateHolding": {
        "grant": 'holdings:write',
        "kind": 'INVESTMENT',
        "requires_pair": False,
        "summary": "Editar la compra o la venta de un lote",
        "description": "Requiere `holdings:write` en la cuenta e `If-Match`. Una sola operación "
                       "por petición: edición de la compra (títulos, precio, invertido, ticker, "
                       "empresa, comisión de compra, fecha) o de la venta (precio de cierre, "
                       "comisión de venta, precio actual, nota). Mezclar ambas devuelve 422. No "
                       "hay venta parcial: cerrar un lote vende todas sus fracciones.",
        "tags": ["Cartera"],
        "errors": _err(400, 401, 403, 404, 412, 422, 428),
        "error_overrides": {
            400: _override("Edición inválida para el estado del lote.",
                           *BUSINESS_RULE),
            404: _override("Lote no encontrado en esta cuenta.",
                           "holding_not_found", "Lote no encontrado en esta cuenta."),
        },
        "request_example": {"price": 101.0},
        "response_example": {"id": HOLDING_ID, "version": "fedcba9876543210"},
        "success": "Lote actualizado; la cabecera ETag es su versión nueva.",
    },
    "closeHolding": {
        "grant": 'holdings:write',
        "kind": 'INVESTMENT',
        "requires_pair": False,
        "summary": "Cerrar un lote (venta total)",
        "description": "Requiere `holdings:write` en la cuenta e `If-Match`. Vende el lote entero "
                       "con precio de cierre, comisión de venta y fecha explícitos. Un lote ya "
                       "cerrado devuelve 409.",
        "tags": ["Cartera"],
        "errors": _err(400, 401, 403, 404, 409, 412, 422, 428),
        "error_overrides": {
            400: _override("Cierre inválido para el lote.",
                           *BUSINESS_RULE),
            404: _override("Lote no encontrado en esta cuenta.",
                           "holding_not_found", "Lote no encontrado en esta cuenta."),
            409: _override("El lote ya está cerrado.",
                           "protected_movement", "El lote ya está cerrado."),
        },
        "request_example": {"close_price": 121.005, "sale_commission": 2.25,
                            "occurred_at": "2025-01-04T10:00:00"},
        "response_example": {"id": HOLDING_ID, "version": "fedcba9876543210",
                             "proceeds": 481.77},
        "success": "Lote cerrado; la cabecera ETag es su versión nueva.",
    },
    "closePortfolio": {
        "grant": 'holdings:write',
        "kind": 'INVESTMENT',
        "requires_pair": False,
        "summary": "Cerrar todos los lotes abiertos de una cartera",
        "description": "Requiere `holdings:write` en la cuenta e `Idempotency-Key`. Debe incluirse "
                       "exactamente una cotización por cada lote abierto de la cartera en la "
                       "divisa indicada; si falta una, 400 y no se cierra nada. No equivale a "
                       "cerrar un ticker. Devuelve `closed_holdings` con id y versión de cada lote.",
        "tags": ["Cartera"],
        "errors": _err(400, 401, 403, 404, 409, 422),
        "error_overrides": {
            400: _override("Faltan precios de cierre o alguno es inválido.",
                           *BUSINESS_RULE),
            404: _override("No hay posiciones abiertas en la cartera indicada.",
                           "business_rule",
                           "No hay posiciones abiertas en la cartera 'Synthetic portfolio'"),
            409: _override("Cierre incompleto o clave idempotente reutilizada con otro cuerpo.",
                           "close_incomplete",
                           "Algunas posiciones abiertas no quedaron cerradas; no se aplicó el cierre."),
        },
        "request_example": {
            "portfolio": PORTFOLIO,
            "prices": [{"holding_id": HOLDING_ID, "close_price": 121.0,
                        "sale_commission": 2.25}],
            "occurred_at": "2025-01-04T10:00:00", "currency": "EUR",
        },
        "response_example": {
            "ok": True, "portfolio": PORTFOLIO, "closed": 1,
            "closed_holdings": [{"id": HOLDING_ID, "version": "fedcba9876543210"}],
        },
        "success": "Cartera cerrada; `closed_holdings` identifica cada lote cerrado.",
    },
    "closePosition": {
        "grant": 'holdings:write',
        "kind": 'INVESTMENT',
        "requires_pair": False,
        "summary": "Cerrar todos los lotes abiertos de un ticker",
        "description": "Requiere `holdings:write` en la cuenta e `Idempotency-Key`. Un único "
                       "precio de cierre y comisión para todos los lotes abiertos del ticker en "
                       "la cartera; la comisión se reparte por importe bruto. No equivale a "
                       "cerrar la cartera. Devuelve `closed_holdings` con id y versión.",
        "tags": ["Cartera"],
        "errors": _err(400, 401, 403, 404, 409, 422),
        "error_overrides": {
            400: _override("Precio o fecha de cierre inválidos.",
                           *BUSINESS_RULE),
            404: _override("No hay posiciones abiertas de ese ticker en la cartera.",
                           "business_rule",
                           "No hay posiciones abiertas de 'SYN' en la cartera 'Synthetic portfolio'"),
            409: _override("Cierre incompleto o clave idempotente reutilizada con otro cuerpo.",
                           "close_incomplete",
                           "Algunas posiciones abiertas no quedaron cerradas; no se aplicó el cierre."),
        },
        "request_example": {
            "portfolio": PORTFOLIO, "ticker": TICKER, "close_price": 121.0,
            "sale_commission": 2.25, "occurred_at": "2025-01-04T10:00:00",
            "currency": "EUR",
        },
        "response_example": {
            "ok": True, "portfolio": PORTFOLIO, "ticker": TICKER, "closed": 1,
            "shares": 4.0,
            "closed_holdings": [{"id": HOLDING_ID, "version": "fedcba9876543210"}],
        },
        "success": "Posición cerrada; `closed_holdings` identifica cada lote cerrado.",
    },
    "renamePortfolio": {
        "grant": 'holdings:write',
        "kind": 'INVESTMENT',
        "requires_pair": False,
        "summary": "Renombrar una cartera",
        "description": "Requiere `holdings:write` en la cuenta e `Idempotency-Key`. Renombra la "
                       "cartera y sus conceptos persistidos. El nuevo nombre no puede contener "
                       "` · ` ni coincidir con otra cartera existente (400).",
        "tags": ["Cartera"],
        "errors": _err(400, 401, 403, 404, 409, 422),
        "error_overrides": {
            400: _override("Nombre inválido o ya en uso.",
                           *BUSINESS_RULE),
            404: _override("No existe la cartera indicada.",
                           "business_rule",
                           "No existe la cartera 'Synthetic portfolio'"),
            409: _override("La clave idempotente ya se usó con otro cuerpo.",
                           "idempotency_conflict",
                           "La clave ya se usó con otro cuerpo; usa una clave nueva."),
        },
        "request_example": {"portfolio": PORTFOLIO, "new_name": "Renamed portfolio"},
        "response_example": {"ok": True, "portfolio": "Renamed portfolio", "holdings": 1},
        "success": "Cartera renombrada; `holdings` cuenta los lotes afectados.",
    },
    "getAccountKpis": {
        "grant": 'kpis:read',
        "kind": None,
        "requires_pair": False,
        "summary": "KPIs de una cuenta",
        "description": "Requiere `kpis:read` en la cuenta. KPIs CASH o de inversión según el tipo "
                       "de cuenta, en la divisa indicada (obligatoria en MIXED).",
        "tags": ["KPIs"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {400: _override(
            "Divisa incompatible con la cuenta o ventana no válida.",
            *BUSINESS_RULE)},
        "response_example": {
            "account_id": ACCOUNT, "kind": "CASH", "currency": "EUR",
            "period_type": "mes", "saldo": 90.0, "ingresos": 100.0,
            "ingresos_delta": 0.0, "gastos": 10.0, "gastos_delta": 0.0,
            "gastos_brutos": 10.0, "gastos_brutos_delta": 0.0,
            "devoluciones": 0.0, "devoluciones_delta": 0.0, "balance": 90.0,
            "balance_delta": 0.0,
        },
    },
    "getConsolidatedKpis": {
        "grant": 'consolidated:read',
        "kind": None,
        "requires_pair": False,
        "summary": "KPIs consolidados de las cuentas concedidas",
        "description": "Requiere `consolidated:read` en al menos una cuenta; solo se agregan las "
                       "cuentas con ese permiso, nunca todas las del token. Para cada divisa "
                       "distinta de la destino, `fx_rates` debe llevar la tasa explícita "
                       "(origen → destino); sin ella, 422 `explicit_fx_required`. No se consulta "
                       "ningún mercado. El desglose incluye el tipo de cambio aplicado por cuenta.",
        "tags": ["KPIs"],
        "errors": _err(401, 403, 422),
        "error_overrides": {
            403: _override("El token no concede consolidated:read en ninguna cuenta.",
                           "permission_denied",
                           "El token no concede consolidated:read en ninguna cuenta."),
            422: _override("Falta una tasa FX explícita, el JSON es inválido o el periodo no es válido.",
                           "explicit_fx_required",
                           "Envía tasas explícitas en fx_rates para: USD."),
        },
        "response_example": {
            "currency": "EUR", "ingresos": 100.0, "ingresos_cash": 100.0,
            "ingresos_pnl": 0.0, "gastos": 10.0, "balance": 90.0,
            "ingresos_delta": 0.0, "ingresos_cash_delta": 0.0,
            "ingresos_pnl_delta": 0.0, "gastos_delta": 0.0,
            "gastos_brutos": 10.0, "gastos_brutos_delta": 0.0,
            "devoluciones": 0.0, "devoluciones_delta": 0.0, "balance_delta": 0.0,
            "historical_average": None,
            "desglose": [{
                "account_id": ACCOUNT, "name": "Synthetic cash", "kind": "CASH",
                "currency": "EUR", "rate": 1.0, "ingresos_cash": 100.0,
                "ingresos_pnl": 0.0, "gastos_brutos": 10.0, "devoluciones": 0.0,
                "gastos": 10.0, "balance": 90.0, "balance_convertido": 90.0,
                "conciliacion": {"saldo_inicial": 0.0, "transferencias_entrantes": 0.0,
                                 "transferencias_salientes": 0.0, "otros": 90.0,
                                 "saldo_final": 90.0},
            }],
        },
    },
    "getMonthlyReport": {
        "grant": 'monthly:read',
        "kind": 'CASH',
        "requires_pair": False,
        "summary": "Informe mensual de gastos",
        "description": "Requiere `monthly:read` en la cuenta. Solo cuentas CASH. Datos del "
                       "informe (resumen, por tipo, entradas y conciliación), sin rutas de "
                       "ficheros ni PDF. Oculta conceptos y subconceptos de patas enlazadas, "
                       "enlaces y tipos de cambio.",
        "tags": ["Informes"],
        "errors": _err(400, 401, 403, 422),
        "error_overrides": {
            400: _override("Divisa incompatible con la cuenta o cuenta no encontrada.",
                           *BUSINESS_RULE),
            422: _override("Mes no válido en formato AAAA-MM o cuenta no CASH.",
                           "validation_error", "El mes debe tener formato AAAA-MM."),
        },
        "response_example": {
            "account_id": ACCOUNT, "month": "2025-01", "sections": [_monthly_section()],
        },
    },
}

# -- Descripciones de esquemas y campos --------------------------------------

SCHEMA_DESCRIPTIONS = {
    "AccountResponse": "Cuenta concedida por el token, con sus permisos efectivos. Sin saldos.",
    "MovementResponse": "Movimiento persistido. Sin saldo ni enlaces; patas de transferencia "
                        "con concepto y subconcepto en null.",
    "MovementPage": "Página de movimientos: `items`, `total` filtrado y ventana pedida.",
    "MovementReceipt": "Recibo de una escritura de movimiento: solo `id` y `version`.",
    "MovementCreate": "Alta de un movimiento ordinario. En cuentas MIXED, `currency` es obligatoria.",
    "MovementPatch": "Edición parcial: al menos un campo. Solo `subconcept` admite null.",
    "BudgetResponse": "Presupuesto con `version` (hash del estado) para usar como If-Match.",
    "BudgetCreate": "Alta de un presupuesto nuevo. `month=0` con `period_type=year`.",
    "BudgetPatch": "Solo el importe: periodo y divisa son fijos tras el alta.",
    "BudgetStatusResponse": "Gastado, restante y porcentaje de un periodo.",
    "TransferCreate": "Transferencia entre cuentas. FX explícito obligatorio si las divisas difieren.",
    "TransferPatch": "Solo fecha y/o subconcepto de ambas patas.",
    "TransferReceipt": "Recibo con el UUID real y la versión de cada pata.",
    "HoldingResponse": "Lote abierto o cerrado con comisiones de compra y venta separadas.",
    "ClosedHoldingResponse": "Lote cerrado con importe vendido, comisiones separadas y PnL.",
    "HoldingCreate": "Compra a coste. Basta con dos de shares, price y capital; el tercero se deriva.",
    "HoldingPatch": "Una sola operación: edición de la compra o de la venta, nunca ambas.",
    "HoldingClose": "Venta total de un lote: precio de cierre y comisión de venta explícitos.",
    "HoldingCloseReceipt": "Recibo de cierre de lote, con el importe vendido cuando procede.",
    "PortfolioClose": "Cierre de una cartera: exactamente una cotización por lote abierto.",
    "PositionClose": "Cierre de un ticker: un único precio y comisión para todos sus lotes.",
    "PortfolioRename": "Renombre de cartera y sus conceptos persistidos.",
    "PortfolioReportResponse": "Informe de carteras: abiertas por cartera y cerradas con PnL.",
    "AccountKpiResponse": "KPIs de una cuenta según su tipo (CASH o inversión).",
    "ConsolidatedKpisResponse": "Consolidado con FX explícito y desglose por cuenta concedida.",
    "MonthlyReportResponse": "Informe mensual sin rutas de ficheros. Solo cuentas CASH.",
    "ErrorResponse": "Cuerpo de error único: `{error: {code, message}}`.",
    "ErrorDetail": "Código estable de error y mensaje en español.",
}

FIELD_DESCRIPTIONS = {
    ("MovementResponse", "version"): "Versión entera como texto (\"1\", \"2\", …). Se envía en ETag.",
    ("MovementResponse", "editable"): "True solo con permiso de edición y movimiento ordinario sin enlace.",
    ("MovementCreate", "currency"): "Obligatoria en cuentas MIXED; en cuentas fijas debe coincidir con su divisa.",
    ("MovementCreate", "occurred_at"): "Fecha y hora local sin zona horaria, entre 1900 y 2200.",
    ("MovementPatch", "subconcept"): "null elimina el subconcepto; los demás campos no admiten null.",
    ("BudgetCreate", "month"): "Mes 1-12 para `period_type=month`; 0 para `year`.",
    ("BudgetCreate", "currency"): "Obligatoria en cuentas MIXED; en cuentas fijas debe coincidir con su divisa.",
    ("TransferCreate", "exchange_rate"): "Tasa explícita divisa origen → destino, obligatoria si difieren; no se consulta ningún mercado.",
    ("TransferCreate", "occurred_at"): "Fecha y hora local sin zona horaria, entre 1900 y 2200.",
    ("HoldingCreate", "shares"): "Basta con dos de shares, price y capital; el tercero se deriva.",
    ("HoldingCreate", "price"): "Basta con dos de shares, price y capital; el tercero se deriva.",
    ("HoldingCreate", "capital"): "Basta con dos de shares, price y capital; el tercero se deriva.",
    ("HoldingCreate", "fee"): "Comisión de compra cuando no se usa `buy_commission`.",
    ("HoldingPatch", "close_price"): "Campo de venta: usarlo con otros campos de venta, no con los de compra.",
    ("PortfolioClose", "prices"): "Exactamente una entrada por cada lote abierto de la cartera.",
    ("ConsolidatedKpisResponse", "desglose"): "Solo cuentas con `consolidated:read`, con el tipo de cambio aplicado.",
}

# -- Construcción ------------------------------------------------------------


def _enrich_parameters(operation, spec):
    for param in operation.get("parameters", []):
        name = param["name"]
        if name in GENERIC_PARAMS:
            description, example = GENERIC_PARAMS[name]
            param.setdefault("description", description)
            param["schema"].setdefault("example", example)
        if name == "if-match":
            param["schema"]["example"] = '"1"'


def _enrich_operation(operation, spec):
    operation["summary"] = spec["summary"]
    operation["description"] = spec["description"]
    operation["tags"] = spec["tags"]
    operation["security"] = [{"AgentBearer": []}]
    _enrich_parameters(operation, spec)
    if "request_example" in spec and "requestBody" in operation:
        operation["requestBody"]["content"]["application/json"]["example"] = deepcopy(
            spec["request_example"])
    responses = {}
    for status in sorted(operation.get("responses", {}), key=lambda code: int(code)):
        response = deepcopy(operation["responses"][status])
        if status in ("204",):
            response = {"description": spec.get("success", "Sin cuerpo.")}
        elif "response_example" in spec and status in ("200", "201"):
            response.setdefault("description", spec.get("success", "Éxito."))
            content = response.setdefault("content", {}).setdefault(
                "application/json", {})
            content.setdefault("example", deepcopy(spec["response_example"]))
        responses[status] = response
    for status in spec["errors"]:
        responses[str(status)] = _error_response(
            status, spec.get("error_overrides", {}).get(status))
    operation["responses"] = {key: responses[key] for key in sorted(
        responses, key=lambda code: int(code))}


def _enrich_schemas(schema):
    components = schema.get("components", {}).get("schemas", {})
    for name, description in SCHEMA_DESCRIPTIONS.items():
        if name in components:
            components[name].setdefault("description", description)
    for (schema_name, field), description in FIELD_DESCRIPTIONS.items():
        if schema_name in components:
            properties = components[schema_name].get("properties", {})
            if field in properties:
                properties[field].setdefault("description", description)


def build_openapi(api):
    schema = get_openapi(
        title=api.title, version=api.version, description=api.description,
        routes=api.routes,
        servers=[{"url": "/api/v1"}],
    )
    for path_item in schema["paths"].values():
        for operation in path_item.values():
            spec = OPERATIONS.get(operation.get("operationId"))
            if spec is not None:
                _enrich_operation(operation, spec)
    _inject_error_schemas(schema)
    _enrich_schemas(schema)
    return schema


def _inject_error_schemas(schema):
    # Sin `responses` globales, FastAPI no emite ErrorResponse/ErrorDetail:
    # las respuestas de error se añaden aquí, tras la generación.
    from .agent_api import ErrorDetail, ErrorResponse

    components = schema.setdefault("components", {}).setdefault("schemas", {})
    components["ErrorDetail"] = ErrorDetail.model_json_schema(
        ref_template="#/components/schemas/{model}")
    generated = ErrorResponse.model_json_schema(
        ref_template="#/components/schemas/{model}")
    components["ErrorResponse"] = {key: value for key, value in generated.items()
                                   if key != "$defs"}


def _account_value(account, attribute):
    value = getattr(account, attribute, None)
    return value.value if hasattr(value, "value") else value


def operation_available(operation_id, grants, accounts_by_id):
    spec = OPERATIONS.get(operation_id)
    if spec is None:
        return False
    grant = spec.get("grant")
    if grant is None:
        return True
    kind = spec.get("kind")
    matching = [
        accounts_by_id[account_id] for account_id, permissions in grants.items()
        if grant in permissions and account_id in accounts_by_id
        and (kind is None or _account_value(accounts_by_id[account_id], "kind") == kind)
    ]
    if not matching:
        return False
    if spec.get("requires_pair"):
        # Una transferencia necesita el permiso en origen y destino: dos
        # cuentas distintas, o una sola MIXED con divisas distintas.
        return len(matching) >= 2 or any(
            _account_value(account, "currency") == "MIXED" for account in matching)
    return True


def _collect_refs(node, refs):
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            refs.add(ref.rsplit("/", 1)[-1])
        for value in node.values():
            _collect_refs(value, refs)
    elif isinstance(node, list):
        for value in node:
            _collect_refs(value, refs)


WRITE_PERMISSIONS = frozenset({
    "movements:create", "movements:update", "movements:delete",
    "budgets:write", "budgets:delete",
    "transfers:write", "transfers:delete", "holdings:write",
})
READ_ONLY_DESCRIPTION = (
    "API de integración con grants explícitos por cuenta. Authorization: Bearer. "
    "Fechas locales sin zona. Las lecturas no modifican datos. Los movimientos no incluyen saldo "
    "y las transferencias ocultan concepto y subconcepto de la contraparte."
)


def _granted_permissions(grants, accounts_by_id):
    return sorted({
        permission for account_id, permissions in grants.items()
        if account_id in accounts_by_id for permission in permissions
    })


def _restrict_account_response(schema, permissions):
    items = (schema.get("components", {}).get("schemas", {})
             .get("AccountResponse", {}).get("properties", {})
             .get("permissions", {}).get("items", {}))
    if permissions:
        items["enum"] = list(permissions)
    else:
        items.pop("enum", None)
    example = [{"id": ACCOUNT, "name": "Synthetic cash", "kind": "CASH",
                "currency": "EUR", "permissions": list(permissions)}] if permissions else []
    response = schema.get("paths", {}).get("/accounts", {}).get("get", {}).get("responses", {}).get("200", {})
    content = response.get("content", {}).get("application/json", {})
    if content:
        content["example"] = example


def filter_openapi_for_token(schema, grants, accounts_by_id):
    permissions = _granted_permissions(grants, accounts_by_id)
    if not WRITE_PERMISSIONS.intersection(permissions):
        schema.setdefault("info", {})["description"] = READ_ONLY_DESCRIPTION
    kept_paths = {}
    for path, methods in schema.get("paths", {}).items():
        kept = {
            method: operation for method, operation in methods.items()
            if operation_available(operation.get("operationId"), grants, accounts_by_id)
        }
        if kept:
            kept_paths[path] = kept
    schema["paths"] = kept_paths
    components = schema.get("components", {})
    schemas = components.get("schemas", {})
    if schemas:
        refs = set()
        _collect_refs(kept_paths, refs)
        while True:
            expanded = set(refs)
            for name in refs:
                _collect_refs(schemas.get(name, {}), expanded)
            if expanded == refs:
                break
            refs = expanded
        components["schemas"] = {name: node for name, node in schemas.items() if name in refs}
    _restrict_account_response(schema, permissions)
    return schema
