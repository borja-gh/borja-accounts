# API para agentes

La integración es una subaplicación independiente de FastAPI. No importa
`app.main`, no carga proveedores de IA y no sirve el frontend ni la
administración del propietario. Usa `BORJA_ACCOUNTS_DB`; su default es
`accounts.db` en la raíz del proyecto, igual que la aplicación local. Una
ruta relativa se interpreta desde el directorio de trabajo del proceso.
Ambos procesos deben recibir la misma ruta, preferiblemente absoluta.

```bash
export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/borja-accounts"
uv run --frozen uvicorn app.agent_api_server:app --host 127.0.0.1 --port 8002
```

El contrato OpenAPI está en `/api/v1/openapi.json` y la documentación
interactiva en `/api/v1/docs`. El listener de integración no monta rutas
del propietario. El acceso remoto necesita un túnel o proxy hacia este
listener; la configuración y publicación de ese transporte es externa a
la aplicación. El puerto del propietario permanece en loopback.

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
| `movements:read` | Listado y consulta de movimientos persistidos |
| `movements:create` | Alta de movimientos ordinarios |
| `movements:update` | Edición parcial de un movimiento ordinario |
| `balances:read` | Saldo de una cuenta |
| `expenses:read` | Gasto neto por concepto de una cuenta |

`GET /api/v1/accounts` devuelve exclusivamente las cuentas concedidas,
con `id`, `name`, `kind`, `currency` y sus permisos efectivos. No contiene
saldos, temas ni configuración del propietario.

## Lecturas

| Método | Ruta bajo `/api/v1` | Resultado |
| --- | --- | --- |
| GET | `/accounts` | Cuentas concedidas y permisos |
| GET | `/accounts/{account_id}/movements` | `items`, `total`, `offset`, `limit` |
| GET | `/accounts/{account_id}/movements/{uuid}` | Movimiento y cabecera `ETag` |
| GET | `/accounts/{account_id}/balance` | `account_id`, `currency`, `balance` |
| GET | `/accounts/{account_id}/expenses` | Gasto neto total y por concepto |

El listado admite `offset >= 0`, `limit` entre 1 y 200 (default 50),
`date_from`, `date_to`, `type` y `concept`. Los filtros de tipo y concepto
son exactos; las fechas son inclusivas. El orden es cronológico estable,
incluyendo microsegundos. Los informes de gastos aceptan las mismas
fechas y calculan `Gasto - Devolución` mediante la regla de dominio.

Las fechas de movimientos y filtros son fechas y horas locales sin zona
horaria, entre 1900 y 2200. El formato ISO con microsegundos conserva la
precisión del ledger. La caducidad de tokens sí exige zona horaria.

Los movimientos incluyen UUID, fecha, tipo, concepto, subconcepto,
importe, recurrencia, `editable` y `version`. No incluyen saldo acumulado,
tipo de cambio, enlace de transferencia ni identificadores de otras
cuentas. Las transferencias ocultan concepto y subconcepto para no
revelar su contraparte. `editable` requiere permiso de edición y un
movimiento ordinario sin enlace. No se exponen filas sintéticas de
holdings como movimientos persistidos. El saldo de inversión reutiliza
`build_investment_ledger`.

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
  "occurred_at": "2025-01-03T12:00:00.123456",
  "recurrent": false
}
```

Los tipos permitidos son `Gasto`, `Devolución`, `Ingreso` y `Nómina`,
limitados además por el tipo de cuenta mediante `LedgerService`.
`recurrent` solo decide la clasificación de un concepto de gasto nuevo;
si ya existe, se hereda su clasificación. Su default es `true`. El importe
debe ser finito y mayor que cero. Una devolución requiere un gasto origen
del mismo concepto y, cuando se indica, subconcepto.

La clave idempotente se aísla por token y cuenta. Repetirla con el mismo
cuerpo normalizado devuelve el recibo original, sin otra escritura ni
auditoría; reutilizarla con otro cuerpo devuelve `409`. No representa la
versión actual del movimiento tras escrituras posteriores.

`PATCH /accounts/{account_id}/movements/{uuid}` exige `If-Match` con el
ETag fuerte exacto obtenido al consultar el movimiento, incluidas las
comillas. Admite cualquier subconjunto no vacío de `type`, `concept`,
`subconcept`, `amount` y `occurred_at`. `subconcept: null` lo elimina;
otros campos no aceptan `null`. No admite `recurrent`: la recurrencia se
hereda según las reglas existentes de edición, sin reclasificar vecinos.
La edición no puede dejar devoluciones sin su gasto origen.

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

La composición local necesita:

```python
from app.agent_api import create_agent_api
from app.agent_admin import create_agent_admin_router

app.mount("/api/v1", create_agent_api(repository))
app.include_router(create_agent_admin_router(repository))
```

El componente aislado recibe las cuentas existentes:

```tsx
import { AgentTokensPanel } from './features/agent-access/AgentTokensPanel';

<AgentTokensPanel accounts={accounts} />
```

El panel no necesita contexto global ni cambios en el cliente compartido.
Permite emitir grants por cuenta, elegir caducidad, consultar metadata y
revocar. Mantiene el secreto solo en memoria y lo descarta al cerrar el
panel o confirmar que se ha guardado. Ofrece acciones separadas para
copiar secreto, conexión y documentación.

La UI existente identifica ediciones por `_idx`; la transacción evita
pérdida de escrituras del ledger, pero no identifica una fila de una vista
obsoleta si otra escritura cambia sus índices. La API de integración usa
UUID y ETag para resolver ambas situaciones. Extender esa protección a
la selección de filas de la UI requiere incorporar identidad y versión al
contrato local y a su cliente.
