# Golden master

Congela el comportamiento financiero del backend (`app/main.py`) contra un
fixture sintético, para que ningún cambio futuro rompa el cálculo de KPIs,
saldo, apuestas o carteras sin que alguien lo note y lo revise a propósito.
Nació para proteger el refactor Flask+vanilla → FastAPI+React
(bloques 0-5, ya cerrados; los bloques 6-7 no se implementaron — ver `docs/info/BACKLOG.md`). Hoy es la suite de regresión normal del backend, no
infraestructura temporal.

La mitad que comparaba contra el vanilla (`index.html`, `run_frontend_harness.mjs`,
`test_frontend_matches_snapshot`) se retiró: ya no aportaba nada que los
tests de componentes React (`frontend/src/**/*.test.tsx`) no cubrieran, y
comparaba contra una tecnología que ya no se sirve. `snapshot_frontend.json`
y `snapshot_frontend_values.json` se conservan como fixtures **congelados y
definitivos** -- ya no tienen generador vivo, pero siguen siendo el
"expected" que consumen esos tests de componentes (ver
`frontend/src/test/goldenMaster.ts` y `extract_frontend_values.py`).

## Piezas

- **`build_fixture.py`** — genera `cash1.example.csv`/`investment1.example.csv` (versionados) a partir de un dataset sintético declarado en el propio script. Cubre: gastos mensuales en 4+ conceptos a través de 7 meses, nómina, ingreso puntual, devolución sobre un gasto existente, una apuesta abierta y dos cerradas (una ganadora, una perdedora con pérdida total), una inversión abierta y dos cerradas (una ganadora, una perdedora), una transferencia entre cuentas con su ingreso emparejado, y dos movimientos con timestamp idéntico (valida la estabilidad del `mergesort`). Roto desde que `app.py` (Flask original) se eliminó en el Bloque 1 -- ver la nota al principio del propio script.
- **`scenario.py`** — `run_scenario()`: ejecuta una secuencia determinista contra `app/main.py` (FastAPI) real (vía `TestClient`, nunca un servidor HTTP real) sobre una **copia** del fixture en un directorio temporal. Nunca toca `cash1.csv`/`investment1.csv` reales. También siembra `portfolio_holdings` ("Cartera Prueba": AAPL abierta; MSFT se vende por `UpdatePortfolioHoldingUseCase`, hecho de caja) para ejercitar el modelo de carteras por ticker (sin `current_price_usd` en el fixture -- el refresco vía yfinance queda fuera del harness a propósito). Los nombres `Openbank`/`IBKR` de `_FIXTURE_ACCOUNTS` (líneas 46-58 del propio script) se mantienen a propósito, no es deuda de branding pendiente: `domain/services/transfers.py` deriva el label de transferencia del `Concepto` literal del CSV del fixture (`build_fixture.py`, roto desde el Bloque 1 y no regenerable hoy), no de `name` — cambiar uno sin el otro rompería esa coincidencia por accidente.
- **`generate_snapshot.py`** — congela `snapshot_backend.json` a partir de `run_scenario()`. Solo se ejecuta a mano cuando un cambio de comportamiento es intencional.
- **`extract_frontend_values.py`** — histórico: así se obtuvo `snapshot_frontend_values.json` a partir del ya retirado `snapshot_frontend.json`. Ya no es re-ejecutable de fondo a fondo (no hay generador vivo de `snapshot_frontend.json`); se conserva como documentación de origen.
- **`test_golden_master.py`** — pytest que regenera `snapshot_backend.json` en memoria (vía `run_scenario()`) y lo compara contra el fichero congelado.

## Por qué el TZ está fijado a `Europe/Madrid` y no a `UTC`

Es la zona horaria real del usuario, y varios cálculos de calendario (`calendarMonthStart`, los filtros `1m`/`3m`/`6m`/`año`) dependen de los componentes de fecha *locales* — fijar `UTC` haría que el golden master validara un comportamiento que nadie experimenta en el navegador real.

**Bug histórico, ya corregido** (ver el commit que corrige `domain/services/kpi.py`, `monthKey()` y `periodSlices()`): `monthKey()` y la rama `kpiType === 'mes'` de `periodSlices` calculaban el "mes anterior" con `new Date(y, m, 1).toISOString().slice(0, 7)`. En un TZ de offset positivo como `Europe/Madrid`, esa conversión a UTC cruza medianoche hacia atrás y resolvía al mes anterior al que realmente correspondía — de forma muy visible en `topMerchantsHtml()` ("Top del mes"), que llegó a mostrar los conceptos del mes **anterior** bajo la etiqueta "este mes". El equivalente en el backend (`domain/services/kpi.py`, ya migrado en el Bloque 4) tenía el mismo bug y se corrigió a la vez. El fix: no pasar por UTC para decidir a qué mes de calendario pertenece una fecha — usar siempre los componentes locales del instante, igual que ya hacía correctamente `calendarMonthStart()`.

Los snapshots capturan el comportamiento **ya corregido**. Cualquier futuro cambio de comportamiento intencional en el backend sigue el mismo protocolo: se regenera `snapshot_backend.json` a mano y el commit documenta los números antes/después. `snapshot_frontend.json`/`snapshot_frontend_values.json` ya no se regeneran nunca (sin generador vivo, ver arriba) — si algún día su contenido dejara de encajar con un cambio de UI intencional, se edita el test de componente afectado, con comentario explicando el porqué (mismo patrón que ya usan `SaldoChart.test.tsx`/`CarterasChart.test.tsx` para sus excepciones conocidas).

El ranking **Media/mes** divide entre los meses de calendario de la ventana, incluyendo meses sin movimientos; para `all`, la ventana abarca desde el primer movimiento de la cuenta hasta el mes de referencia.

`test_consolidated_kpis.py` protege la media histórica del resumen de todas las cuentas: periodos naturales previos con huecos a cero, rangos personalizados de igual duración, exclusión del periodo mostrado y de bloques aún no terminados, conversión con un único FX por divisa, PnL realizado, devoluciones y transferencias excluidas de ingresos. La ventana usa solo bloques completos alineados enteramente cubiertos: el primer mes solo cuenta si el primer movimiento global cae el día 1, y en caso contrario la ventana empieza en el mes siguiente. Comprueba los deltas previos y el contrato HTTP ampliado, sin modificar el golden master.

`test_mensual_evolucion.py` y `test_gastos_evolucion.py` verifican las tres series de `mensual-evolucion` y `gastos-evolucion` (brutos, devoluciones y netos, por total, concepto y subconcepto): ingresos sin devoluciones, salidas externas contadas una sola vez como brutas, transferencias enlazadas neutras, neto negativo y meses sin devoluciones. La referencia `cash1_mensual_evolucion_all` incluye `gastosBrutos`, `devoluciones` y `mediaBalance`.

Las pruebas de `mediaBalance` comprueban que cada mes natural sin movimientos aporta cero y que la media del balance firmado se redondea a céntimos al final. En periodos de un único mes o sin datos el resultado es `null`. Una media de cero en un periodo con datos de varios meses sigue siendo visible.

El escenario CASH recoge gastos brutos, devoluciones y sus variaciones respecto al periodo anterior. El gasto neto equivale a los gastos brutos menos las devoluciones. `entradas` suma los ingresos ordinarios y las devoluciones, y `entradasDelta` compara ese total con el periodo anterior. `test_cash_flows_v03.py` verifica la conciliación por cuenta y moneda, las aperturas, los meses vacíos y la neutralidad de las transferencias internas. Comprueba también el efecto de las salidas sin enlace en cuentas de ahorro e inversión, la reclasificación sin alterar el saldo y la coherencia con los presupuestos y gráficos.

`test_holding_commissions.py` cubre la precisión de las comisiones y el redondeo del efectivo, la liquidación individual y agrupada en la divisa del lote, la atomicidad y la migración de SQLite. En el escenario sin comisiones, `buyCommission` y `saleCommission` valen cero.

## Regenerar (solo tras un cambio de comportamiento intencional y revisado)

```bash
python tests/generate_snapshot.py
```

## Ejecutar

```bash
pytest tests -v
```

Los análisis de gasto conservan el neto con signo (`Gasto` − `Devolución`) en la fecha de cada movimiento. `test_net_expenses.py` verifica coherencia entre ventanas, rankings, subconceptos, presupuestos y series, además de la exclusión de transferencias propias de los ingresos.

`test_movement_reclassification.py` verifica los campos conservados al reclasificar, el gasto neto negativo, los ETags con el índice global de la cuenta, la sincronización de transferencias y las dependencias de apuestas y carteras por divisa. `test_monthly_expense_exports.py` cubre cierres locales, meses a cero, persistencia, PDFs fijos y mixtos con una página por tipo, colisiones y reintentos sobre SQLite temporal, la regeneración con versiones que conserva el PDF y el CSV anteriores, la migración de exportaciones ya registradas (con `csvPath` nulo) y el CSV del extracto: divisas nativas, tipos original y legible, microsegundos, precisión, quoting y orden estable. En frontend, las pruebas de movimientos y gastos cubren los controles de edición, los dos niveles del total y el flujo de exportación.

`test_mixed_currencies.py` cubre la migración en SQLite, los saldos nativos, la edición de moneda con ETag, el CSV, los presupuestos, las transferencias internas y entre cuentas, la separación de cierres y holdings, los KPIs consolidados con FX simulado y la API de agentes. Usa datos sintéticos en bases temporales. El golden master protege las cuentas fijas con el mismo snapshot.

`test_assistant_removal.py` verifica que las rutas retiradas devuelven 404, que una base nueva no crea tablas del asistente y que las bases existentes conservan sus datos históricos inactivos junto con las cuentas, movimientos y vistas. `test_account_view.py` cubre el guardado de selecciones legacy: ignora `assistant` y valida el resto de paneles según el tipo de cuenta.

`test_agent_api.py` cubre permisos por cuenta, revocación, altas idempotentes, ediciones condicionales y escrituras concurrentes sobre SQLite temporal. También comprueba que un alta anterior de un agente invalida la edición o el borrado en una fila obsoleta de la tabla local. `test_agent_funnel.py` prueba la verificación y el cierre de Funnel, incluida la cadena completa del launcher y el supervisor Python con procesos API y Tailscale simulados. Comprueba el cierre durante la verificación HTTPS y tras publicar, la pérdida del launcher, la muerte forzada del supervisor y la caducidad sin reapertura automática.
