# API para agentes

La API de integración está disponible en `http://127.0.0.1:8001/api/v1` al
arrancar la app. Para publicar la integración por HTTPS, activa Tailscale
Funnel cuando lo pregunte `./run.sh`. El launcher arranca un proceso separado
en `127.0.0.1:8002` con las rutas de integración y la misma base SQLite que el
panel local. `BORJA_ACCOUNTS_DB` fija esa ruta y su valor predeterminado es
`accounts.db` en la raíz del proyecto.

```bash
export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/borja-accounts"
uv run --frozen uvicorn app.agent_api_server:app --host 127.0.0.1 --port 8002
```

El contrato OpenAPI está en `/api/v1/openapi.json` y la documentación
interactiva en `/api/v1/docs`. Usa la URL que imprime el launcher para un
agente remoto. Las rutas administrativas y el frontend se sirven en el
listener local de la aplicación.

## Autorización

Cada petición usa `Authorization: Bearer <secret>`. El secreto aleatorio
se muestra únicamente al emitirlo; SQLite conserva su SHA-256. No se
acepta el secreto en URLs, cookies ni parámetros de consulta. No se
actualiza un campo de último uso durante las lecturas.

Los grants son pares explícitos de cuenta y permiso. No hay wildcard ni
herencia a cuentas nuevas. Borrar una cuenta elimina sus grants mediante
clave foránea; recrear el mismo slug no recupera acceso. La revocación y
caducidad se validan en cada petición, dentro de la misma transacción que
la operación.

| Permiso | Superficie |
| --- | --- |
| `movements:read` | Listado y consulta de movimientos persistidos y de sus conceptos y subconceptos |
| `movements:create` | Alta de movimientos ordinarios |
| `movements:update` | Edición parcial de un movimiento ordinario |
| `balances:read` | Saldo de una cuenta |
| `expenses:read` | Gasto neto por concepto de una cuenta |

`GET /api/v1/accounts` devuelve exclusivamente las cuentas concedidas,
con `id`, `name`, `kind`, `currency` y sus permisos efectivos. No contiene
saldos, temas ni configuración del propietario.

`currency` es `EUR`, `USD` o `MIXED`. En una cuenta mixta cada movimiento
tiene su propia moneda `EUR` o `USD`. Los permisos se conceden por cuenta
y abarcan ambas monedas.

## Lecturas

| Método | Ruta bajo `/api/v1` | Resultado |
| --- | --- | --- |
| GET | `/accounts` | Cuentas concedidas y permisos |
| GET | `/accounts/{account_id}/movements` | `items`, `total`, `offset`, `limit` |
| GET | `/accounts/{account_id}/movements/{uuid}` | Movimiento y cabecera `ETag` |
| GET | `/accounts/{account_id}/concepts` | Conceptos y subconceptos únicos agrupados por tipo |
| GET | `/accounts/{account_id}/balance` | `account_id`, `currency`, `balance` |
| GET | `/accounts/{account_id}/expenses` | Gasto neto total y por concepto |

El listado admite `offset >= 0`, `limit` entre 1 y 200 (default 50),
`date_from`, `date_to`, `type`, `concept` y `currency`. Los filtros de tipo y concepto
son exactos; las fechas son inclusivas. El orden es cronológico estable,
incluyendo microsegundos. Los informes de gastos aceptan las mismas
fechas y calculan `Gasto - Devolución` mediante la regla de dominio. En cuentas
CASH, una `Transferencia` sin enlace (salida externa) también computa como
gasto y se agrupa bajo la etiqueta fija `Transferencias externas`, sin revelar
su concepto ni subconcepto. Las transferencias enlazadas son neutras y las
salidas sin enlace de cuentas INVESTMENT no computan como gasto. El saldo
y el gasto requieren `?currency=EUR` o `?currency=USD` en cuentas mixtas y
devuelven el resultado en esa moneda. Las cuentas fijas usan su propia divisa.

El catálogo de conceptos consulta todo el histórico de la cuenta y admite
los filtros exactos `type` y `currency`. Cada grupo tiene la forma
`{type, concepts: [{concept, subconcepts: [string]}]}`. Los movimientos
sin subconcepto aportan su concepto y los valores nulos se omiten de
`subconcepts`. El catálogo excluye las transferencias y sus movimientos
enlazados. Si el tipo solicitado no tiene conceptos, devuelve `[]`.

Las fechas de movimientos y filtros son fechas y horas locales sin zona
horaria, entre 1900 y 2200. El formato ISO con microsegundos conserva la
precisión del ledger. La caducidad de tokens sí exige zona horaria.

Los movimientos incluyen UUID, fecha, tipo, concepto, subconcepto,
importe, `currency`, `editable` y `version`. No incluyen saldo acumulado,
tipo de cambio, enlace de transferencia ni identificadores de otras
cuentas. Las transferencias ocultan concepto y subconcepto para no
revelar su contraparte. `editable` requiere permiso de edición y un
movimiento ordinario sin enlace. No se exponen filas sintéticas de
holdings como movimientos persistidos. El saldo de inversión reutiliza
`build_investment_ledger`.

En cuentas INVESTMENT, `movements:read` devuelve `Inversión` por el coste
con comisión de compra e `Inversión_r` por el cobro neto de la comisión de
venta. Los importes de lotes se liquidan a céntimos en la divisa nativa
del lote. `balances:read` refleja la diferencia entre ambos importes al
cerrar. Los movimientos históricos conservan el importe guardado. La
integración expone esos movimientos y el saldo con sus permisos vigentes.

Cada lectura usa una instantánea SQLite con `PRAGMA query_only = ON`.
El backfill histórico de enlaces se ejecuta al abrir el repositorio y en
las escrituras del propietario; las lecturas y escrituras de agentes no
lo ejecutan. Todas las respuestas de integración llevan
`Cache-Control: no-store`.

## Escrituras

`POST /accounts/{account_id}/movements` exige `Idempotency-Key` y un cuerpo:

```json
{
  "type": "Gasto",
  "concept": "Compra sintética",
  "subconcept": "Ejemplo",
  "amount": 12.5,
  "occurred_at": "2025-01-03T12:00:00.123456"
}
```

Los tipos permitidos son `Gasto`, `Devolución`, `Ingreso` y `Nómina`,
limitados además por el tipo de cuenta mediante `LedgerService`. El importe
debe ser finito y mayor que cero. Las cuentas mixtas requieren añadir
`"currency": "EUR"` o `"currency": "USD"` al cuerpo del alta. Una devolución se
registra en su propia moneda, fecha, concepto y subconcepto, aunque el gasto
de origen quede fuera del historial de la cuenta.

La clave idempotente se aísla por token y cuenta. Repetirla con el mismo
cuerpo normalizado devuelve el recibo original, sin otra escritura ni
auditoría; reutilizarla con otro cuerpo devuelve `409`. No representa la
versión actual del movimiento tras escrituras posteriores.

`PATCH /accounts/{account_id}/movements/{uuid}` exige `If-Match` con el
ETag fuerte exacto obtenido al consultar el movimiento, incluidas las
comillas. Admite cualquier subconjunto no vacío de `type`, `concept`,
`subconcept`, `amount`, `currency` y `occurred_at`. Cambiar la divisa
registra el importe indicado en la nueva moneda sin conversión. Omitirla
conserva la moneda del movimiento. `subconcept: null` lo elimina;
otros campos no aceptan `null`. No admite `recurrent`: el campo fue retirado
del producto y cualquier clave extra devuelve `422`.

El resultado de ambas escrituras es `{id, version}` con cabecera `ETag`.
No devuelve saldo ni propiedades del movimiento que requieran lectura.
Los saldos iniciales, movimientos enlazados, posiciones y filas
sintéticas no pueden editarse mediante esta API. No hay borrados,
transferencias, gestión de cuentas, carteras, reconciliación ni SQL.

## Atomicidad y versiones

`SQLiteMovementRepository.transaction()` mantiene una conexión por hilo y
admite anidamiento. Las escrituras adquieren `BEGIN IMMEDIATE` antes de
leer. `atomic_write` envuelve los casos de uso mutadores de la UI, que
comparten ese contrato con la integración. Las transferencias y sus dos
patas, y las escrituras combinadas de movimientos y holdings, conservan
un único commit o rollback. Los adaptadores sin transacciones conservan
su comportamiento existente.

La creación y edición del agente incluyen autorización, validación,
recálculo completo, persistencia, auditoría e idempotencia dentro de la
misma transacción. Los triggers SQLite incrementan versiones persistentes
al insertar o actualizar movimientos. Una sustitución del ledger puede
invalidar las versiones de todos los movimientos de la cuenta aunque
sus campos individuales no cambien. Un cliente debe releer tras un
conflicto; no debe reintentar un PATCH ciegamente.

`agent_audit` identifica token, cuenta, UUID, operación, instante UTC y
campos enviados de cada escritura confirmada. No almacena el secreto.
Un fallo de auditoría revierte también el movimiento y la idempotencia.
Las tablas y triggers se añaden al migrar una base antigua bajo un bloqueo
de escritura; las aperturas simultáneas serializan esa migración.

| Estado | Código | Acción |
| --- | --- | --- |
| 400 | `business_rule` | Corregir la regla financiera indicada |
| 401 | `invalid_token` | Pedir un token vigente al propietario |
| 403 | `permission_denied` | Pedir permiso para la operación y cuenta |
| 404 | `movement_not_found` | Verificar UUID y cuenta |
| 409 | `protected_movement` | Gestionar el movimiento desde la UI local |
| 409 | `idempotency_conflict` | Usar una nueva clave para un cuerpo distinto |
| 412 | `stale_version` | Releer y reaplicar con el nuevo ETag |
| 422 | `validation_error` / `amount_overflow` | Corregir cuerpo, fechas o cantidades |
| 428 | `version_required` | Enviar `If-Match` |

El cuerpo de error tiene forma `{error: {code, message}}`.

## Administración local e integración

`create_agent_admin_router(repository)` solo se incluye en `app.main`.
Expone `GET` y `POST /api/agent-tokens` y
`POST /api/agent-tokens/{uuid}/revoke`. El alta recibe `name`, `grants`
como mapa de cuenta a lista de permisos y `expires_at` con zona horaria.
La respuesta del alta incluye `secret`; el listado nunca lo incluye.
Las mutaciones de navegador exigen Host loopback y un Origin idéntico al
de la aplicación. Se rechazan peticiones `Sec-Fetch-Site` cruzadas. Los
clientes locales sin Origin se consideran el propietario local.

**Acceso para agentes** permite elegir cuentas, permisos y caducidad, y
revocar tokens emitidos. El panel mantiene el secreto en memoria hasta que
se cierra o confirmas que lo has guardado. Puedes copiar por separado el
token, la URL base y el enlace OpenAPI.

La tabla local solicita `GET /api/data/{cuenta}?include_identity=true`.
Recibe `_etag`, que incorpora la identidad y la versión de cada fila
persistida. Lo envía en `If-Match` al editar o borrar esa selección. Si una
escritura del agente cambia el orden o la versión, la operación se rechaza
con `412` y el usuario puede recargar la tabla y volver a seleccionar.
