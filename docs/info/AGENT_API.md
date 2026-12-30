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

El contrato OpenAPI está en `/api/v1/openapi.json` y exige el mismo
`Authorization: Bearer` que el resto de la API, en ambos listeners. La
respuesta es el contrato filtrado para ese token: sin credenciales,
inválidas, caducadas o revocadas responde `401` sin esquema. La página
`/api/v1/docs` no descarga el contrato por sí sola: pide un token, lo usa
solo en la pestaña para consultar `/openapi.json` y lo descarta. Usa la URL
que imprime el launcher para un agente remoto. Las rutas administrativas y
el frontend se sirven en el listener local de la aplicación.

## Contrato OpenAPI

`app/openapi_docs.py` enriquece el esquema generado por FastAPI a partir
de una tabla por `operationId`: cada una de las 32 operaciones declara su
grant exacto (en transferencias, en ambas cuentas), parámetros con
descripción y ejemplo, un ejemplo sintético de petición y/o respuesta
válido contra los modelos, y solo los errores alcanzables por esa
operación. Las lecturas no declaran `412`/`428` ni `409`; esos códigos
solo aparecen en las escrituras con `If-Match`, y `409` también en
altas idempotentes o cierres incompletos. Los borrados declaran `204`
sin cuerpo. Los ejemplos son sintéticos (`synthetic-*`) y se validan en
`tests/test_openapi_contract.py`. Los errores `400` y los `404` de
cierres o renombrado salen de `DomainError` con código `business_rule`;
el resto, de `AgentAPIError`. El FX del consolidado y de las
transferencias entre divisas es siempre explícito en la petición: no hay
refresco de precios ni de tipos de cambio, ni venta parcial de lotes.

Cada petición genera el esquema desde la tabla y lo recorta por token: una
operación solo aparece si el token concede su permiso en una cuenta
existente y, cuando aplica, de ese tipo (presupuestos y mensual en `CASH`;
cartera en `INVESTMENT`). Las transferencias de escritura exigen el
permiso en dos cuentas distintas o en una sola `MIXED`. Se podan los
esquemas que no quedan alcanzables por las operaciones conservadas, las
tags que no conservan operaciones y los metadatos de `401` sin esquema.
La respuesta lleva `Cache-Control: private, no-store` y
`Vary: Authorization`, y no se reutiliza entre peticiones. La
enumeración de `permissions` en `AccountResponse` y el ejemplo de
`GET /accounts` se ajustan a los permisos otorgados en cuentas existentes
para ese token, con ejemplo vacío y sin `enum` cuando no hay ninguno; en
perfiles de solo lectura, la descripción global no menciona escrituras.
No hay esquemas automáticos en la raíz ni `ReDoc`: `/api/v1/docs` es solo
una carcasa pública sin esquema, un formulario que pide el token y
consulta el JSON autenticado; la documentación útil en navegador vive en
Ajustes y consulta `/api/v1/openapi.json` con el token en memoria, sin URL
ni almacenamiento persistente. El launcher de Funnel comprueba la
preparación y la publicación con un `401` sin esquema, no descargando el
contrato.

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

Los permisos son opt-in: emitir un token nuevo no concede nada por
defecto y ningún token emitido antes conserva más permisos de los que se
le dieron. No hay migración de grants.

| Permiso | Superficie |
| --- | --- |
| `movements:read` | Listado y consulta de movimientos persistidos y de sus conceptos y subconceptos |
| `movements:create` | Alta de movimientos ordinarios |
| `movements:update` | Edición parcial de un movimiento ordinario |
| `movements:delete` | Borrado de un movimiento ordinario |
| `balances:read` | Saldo de una cuenta, también a una fecha `at` |
| `expenses:read` | Gasto neto por concepto de una cuenta |
| `budgets:read` | Presupuestos CASH y su estado |
| `budgets:write` | Alta/sustitución y edición del importe de presupuestos |
| `budgets:delete` | Borrado de presupuestos |
| `transfers:read` | Informe de transferencias enlazadas de la cuenta |
| `transfers:write` | Alta y edición de fecha/subconcepto de transferencias (ambas cuentas) |
| `transfers:delete` | Borrado de transferencias (ambas cuentas) |
| `holdings:read` | Lotes abiertos y cerrados, informe de carteras |
| `holdings:write` | Alta y edición de lotes, cierres de lote, ticker y cartera, renombrado |
| `kpis:read` | KPIs de la cuenta según su tipo |
| `consolidated:read` | Consolidado de las cuentas con este permiso |
| `monthly:read` | Datos del informe mensual de gastos (CASH), sin rutas de ficheros |

`GET /api/v1/accounts` devuelve exclusivamente las cuentas concedidas,
con `id`, `name`, `kind`, `currency` y sus permisos efectivos. No contiene
saldos, temas ni configuración del propietario.

`currency` es `EUR`, `USD` o `MIXED`. En una cuenta mixta cada movimiento
tiene su propia moneda `EUR` o `USD`. Los permisos se conceden por cuenta
y abarcan ambas monedas.

## Lecturas

| Método | Ruta bajo `/api/v1` | Permiso | Resultado |
| --- | --- | --- | --- |
| GET | `/accounts` | — (token vigente) | Cuentas concedidas y permisos |
| GET | `/accounts/{account_id}/movements` | `movements:read` | `items`, `total`, `offset`, `limit` |
| GET | `/accounts/{account_id}/movements/{uuid}` | `movements:read` | Movimiento y cabecera `ETag` |
| GET | `/accounts/{account_id}/concepts` | `movements:read` | Conceptos y subconceptos únicos agrupados por tipo |
| GET | `/accounts/{account_id}/balance` | `balances:read` | `account_id`, `currency`, `balance` (`at` opcional) |
| GET | `/accounts/{account_id}/expenses` | `expenses:read` | Gasto neto total y por concepto |
| GET | `/accounts/{account_id}/budgets` | `budgets:read` | Presupuestos con `version` |
| GET | `/accounts/{account_id}/budgets/{id}` | `budgets:read` | Presupuesto y cabecera `ETag` |
| GET | `/accounts/{account_id}/budgets/status` | `budgets:read` | Gastado, restante y porcentaje del periodo |
| GET | `/accounts/{account_id}/transfers` | `transfers:read` | Totales de por vida y movimientos, sin contrapartes |
| GET | `/accounts/{account_id}/holdings` | `holdings:read` | Lotes abiertos, comisiones separadas |
| GET | `/accounts/{account_id}/holdings/closed` | `holdings:read` | Lotes cerrados, comisiones separadas y PnL |
| GET | `/accounts/{account_id}/holdings/{id}` | `holdings:read` | Lote y cabecera `ETag` |
| GET | `/accounts/{account_id}/portfolio` | `holdings:read` | Abiertas por cartera y cerradas con PnL |
| GET | `/accounts/{account_id}/kpis` | `kpis:read` | KPIs CASH o de inversión |
| GET | `/consolidated/kpis` | `consolidated:read` | Consolidado de cuentas autorizadas, FX explícito |
| GET | `/accounts/{account_id}/monthly/{AAAA-MM}` | `monthly:read` | Datos del informe mensual, sin rutas de ficheros |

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

El informe de transferencias no incluye etiquetas ni conceptos: solo
fecha, dirección, importe y totales. El informe mensual oculta el
concepto y el subconcepto de las patas enlazadas, así como los enlaces,
los tipos de cambio y el saldo de cada entrada. Reutiliza
`monthly_expense_section` (forma `summary`, `previousSummary`, `byType`,
`entries`, `reconciliation`, `previousReconciliation`, `check` y
`previousCheck`); la sanación se mantiene en la capa de integración y no
expone claves internas como `currentRaw`. No existe ninguna ruta de
archivos ni de ficheros PDF por la API de agentes.

El consolidado solo agrega cuentas con `consolidated:read` y exige
`fx_rates` explícito para cada divisa distinta de la destino, como
`{"USD": 1.08}` (tasa de la divisa origen a la destino). Sin tasa
explícita devuelve `422`; no se consulta ningún mercado. `kpi_type`
acepta `mes`, `trimestre`, `año` o `custom` (con `custom_range`).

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
`"currency": "EUR"` o `"USD"` al cuerpo del alta. Una devolución se
registra en su propia moneda, fecha, concepto y subconcepto, aunque el gasto
de origen quede fuera del historial de la cuenta.

La clave idempotente se aísla por token y cuenta (en transferencias, por la
cuenta de origen). Repetirla con el mismo cuerpo normalizado devuelve el recibo original,
sin otra escritura ni auditoría; reutilizarla con otro cuerpo devuelve `409`.
No representa la versión actual del movimiento tras escrituras posteriores.

`PATCH /accounts/{account_id}/movements/{uuid}` exige `If-Match` con el
ETag fuerte exacto obtenido al consultar el movimiento, incluidas las
comillas. Admite cualquier subconjunto no vacío de `type`, `concept`,
`subconcept`, `amount`, `currency` y `occurred_at`. Cambiar la divisa
registra el importe indicado en la nueva moneda sin conversión. Omitirla
conserva la moneda del movimiento. `subconcept: null` lo elimina;
otros campos no aceptan `null`. No admite `recurrent`: el campo fue retirado
del producto y cualquier clave extra devuelve `422`.

`DELETE /accounts/{account_id}/movements/{uuid}` exige `movements:delete`
e `If-Match` y borra un movimiento ordinario. Aperturas, patas de
transferencia y movimientos ligados a lotes devuelven `409`.

El resultado de las escrituras de movimientos es `{id, version}` con cabecera
`ETag`. No devuelve saldo ni propiedades del movimiento que requieran lectura.

### Presupuestos

`GET /budgets`, `GET /budgets/{id}` y `GET /budgets/status` requieren
`budgets:read`. `POST /budgets` crea un presupuesto nuevo y requiere
`budgets:write` e `Idempotency-Key`; si ya existe uno para ese periodo y
divisa, devuelve `409` y hay que editarlo con `PATCH /budgets/{id}` e
`If-Match` (solo cambia `amount`). `DELETE /budgets/{id}` exige
`budgets:delete` e `If-Match` y devuelve `204`. La versión es un hash del
presupuesto almacenado, no una fila de versiones. El replay idempotente
tiene precedencia sobre el conflicto: repetir la misma clave y cuerpo
devuelve el recibo original aunque el presupuesto ya exista.

### Transferencias

`POST /accounts/{origen}/transfers` crea ambas patas en una transacción y
exige `transfers:write` en origen y destino e `Idempotency-Key`. El cuerpo
lleva `destination_account_id`, `amount`, `occurred_at` y, opcionalmente,
`origin_currency`, `destination_currency`, `exchange_rate` y `subconcept`.
Si las divisas difieren, `exchange_rate` es obligatorio y explícito: no se
consulta ningún mercado. La respuesta identifica cada pata con su versión.

`PATCH /accounts/{cuenta}/transfers/{uuid}` edita fecha o subconcepto de
ambas patas y exige `transfers:write` en ambas cuentas e `If-Match`.
`DELETE` borra ambas patas, exige `transfers:delete` en ambas cuentas e
`If-Match` y devuelve `204`. El importe, la divisa y el tipo no se pueden
cambiar: hay que borrar y recrear la transferencia. Las patas se
identifican por su UUID real: en una transferencia FX dentro de una
cuenta MIXED, origen y destino comparten cuenta y la respuesta incluye
las dos patas con identificadores distintos. Para actuar sobre
transferencias ya existentes, léelas con `movements:read` y usa su
`version` como `If-Match`.

### Cartera y lotes

`POST /accounts/{cuenta}/holdings` exige `holdings:write` e
`Idempotency-Key`. Basta con dos de títulos, precio e invertido; el tercero
se deriva. La compra se registra a coste y no mueve el saldo.

`PATCH /accounts/{cuenta}/holdings/{id}` exige `holdings:write` e
`If-Match` y admite una sola operación: edición de la compra
(títulos, precio, invertido, ticker, empresa, comisión de compra, fecha)
o edición de la venta (precio de cierre, comisión de venta, precio actual,
nota). Mezclar ambas devuelve `422`.

`POST /accounts/{cuenta}/holdings/{id}/close` vende el lote entero con
`close_price`, `sale_commission` y `occurred_at` explícitos, con
`holdings:write` e `If-Match`.

`POST /accounts/{cuenta}/portfolio/close` cierra todos los lotes abiertos
de una cartera, con precio de cierre y comisión por lote.
`POST /accounts/{cuenta}/portfolio/close-position` cierra todos los lotes
abiertos de un ticker de una cartera, con un único precio y comisión
repartida por importe bruto. Son operaciones distintas. Ambas exigen
`holdings:write` e `Idempotency-Key`, verifican que queden cerrados
exactamente los lotes que estaban abiertos al iniciar la transacción y
devuelven `closed_holdings` con el id y la versión de cada lote cerrado.
`POST /accounts/{cuenta}/portfolio/rename` renombra la cartera y sus
conceptos persistidos con los mismos requisitos.

No hay venta parcial de un lote por la API: cerrar un lote vende todas sus
fracciones. La propuesta para repartir coste y comisiones al vender una
fracción queda documentada en el directorio de entrega de v0.4.0 y no
está implementada.

La gestión de tokens sigue siendo local y no existe por la API de agentes.
No hay borrado de cuentas ni persistencia de conciliaciones.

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

`agent_audit` identifica token, cuenta, tipo y id de recurso, operación,
instante UTC y campos enviados de cada escritura confirmada. No almacena
el secreto. Un fallo de auditoría revierte también el movimiento y la
idempotencia. Las tablas y triggers se añaden al migrar una base antigua
bajo un bloqueo de escritura; las aperturas simultáneas serializan esa
migración.

| Estado | Código | Acción |
| --- | --- | --- |
| 400 | `business_rule` | Corregir la regla financiera indicada |
| 401 | `invalid_token` | Pedir un token vigente al propietario |
| 403 | `permission_denied` | Pedir permiso para la operación y cuenta |
| 404 | `movement_not_found` / `budget_not_found` / `holding_not_found` | Verificar el identificador y la cuenta |
| 409 | `protected_movement` | Gestionar el recurso desde su ruta propia o desde la UI local |
| 409 | `idempotency_conflict` | Usar una nueva clave para un cuerpo distinto |
| 412 | `stale_version` | Releer y reaplicar con el nuevo ETag |
| 422 | `validation_error` / `amount_overflow` / `explicit_fx_required` | Corregir cuerpo, fechas, cantidades o tasas |
| 428 | `version_required` | Enviar `If-Match` |

El cuerpo de error tiene forma `{error: {code, message}}`.

## Administración local e integración

`create_agent_admin_router(repository)` solo se incluye en `app.main`.
Expone `GET` y `POST /api/agent-tokens`, `PUT /api/agent-tokens/{uuid}`,
`POST /api/agent-tokens/{uuid}/rotate` y
`POST /api/agent-tokens/{uuid}/revoke`. El alta recibe `name`, `grants`
como mapa de cuenta a lista de permisos y `expires_at` con zona horaria.
La respuesta del alta incluye `secret`; el listado nunca lo incluye.
Las mutaciones de navegador exigen Host loopback y un Origin idéntico al
de la aplicación. Se rechazan peticiones `Sec-Fetch-Site` cruzadas. Los
clientes locales sin Origin se consideran el propietario local.

`PUT /api/agent-tokens/{uuid}` sustituye los `grants` de un token activo
en una única transacción: cada cuenta debe existir y llevar al menos un
permiso explícito y válido. No cambia el nombre, la caducidad ni el
secreto, y no devuelve el secreto. `POST .../rotate` genera un nuevo
secreto con el mismo patrón (`ba_` más 32 bytes de `secrets.token_urlsafe`)
y sustituye solo su SHA-256 en SQLite, de modo que el anterior deja de
servir de inmediato; conserva identidad, nombre, caducidad y `grants`, y
devuelve el nuevo secreto una sola vez. Editar o rotar un token revocado o
caducado devuelve `409`; un identificador desconocido devuelve `404`.
Ninguna de estas rutas existe en `/api/v1` ni en el listener de agentes.

**Acceso para agentes** permite elegir cuentas, permisos y caducidad, y
revocar tokens emitidos. La lista separa los tokens vigentes de un
historial plegado de revocados: quitar un revocado de la vista o limpiar
todos solo oculta los IDs públicos en una preferencia local del
navegador; las filas y los grants se conservan en SQLite y no se reactiva
nada. En un token activo, **Editar permisos** precarga sus grants y al
guardar los sustituye de inmediato para los endpoints y el OpenAPI
filtrado; **Rotar secreto** exige confirmación de que el anterior dejará
de servir y muestra el nuevo una vez. Al revocar, editar o rotar, el
panel limpia la documentación y las consultas pendientes para que no
queden permisos ni secretos antiguos. El panel mantiene el secreto en
memoria hasta que se cierra o confirmas que lo has guardado. Puedes copiar
por separado el token, la URL base y el enlace OpenAPI, y consultar la
documentación filtrada con un token vigente: el panel lo envía solo en la
petición, sin ponerlo en la URL ni en almacenamiento persistente.

La tabla local solicita `GET /api/data/{cuenta}?include_identity=true`.
Recibe `_etag`, que incorpora la identidad y la versión de cada fila
persistida. Lo envía en `If-Match` al editar o borrar esa selección. Si una
escritura del agente cambia el orden o la versión, la operación se rechaza
con `412` y el usuario puede recargar la tabla y volver a seleccionar.
