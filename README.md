# Cuentas — Panel de control financiero personal

Interfaz web local para llevar cuentas de ahorro (CASH) e inversión (INVESTMENT). Las cuentas se crean desde la interfaz; los movimientos se guardan en una base SQLite local. Los CSV solo se usan para importar o exportar movimientos.

El panel y la administración son de uso local y escuchan en `127.0.0.1`. La API de integración permite delegar consultas, altas y ediciones mediante tokens con permisos por cuenta. Su publicación por HTTPS es opcional.

Consulta [Contribuir](CONTRIBUTING.md) para preparar el entorno de desarrollo y [LICENSE](LICENSE) para los términos de uso.

---

## Estructura de archivos

```
borja-accounts/
├── app/main.py          ← Backend FastAPI (servidor, API y estático de frontend/dist/)
├── domain/               ← Entidades, value objects, servicios de dominio puros
├── application/           ← Casos de uso + puertos (Protocol) de repositorio y market data
├── infrastructure/        ← Adapter SQLite (store activo), CSV (import/tests), yfinance
├── frontend/             ← Frontend React + TypeScript + Vite (ver frontend/README.md)
│   ├── src/               ← Componentes, features, cliente API
│   └── dist/              ← Build de producción (gitignored, `npm run build`)
├── pyproject.toml        ← Dependencias Python (gestionadas con uv)
├── uv.lock               ← Lockfile de dependencias
├── run.sh                ← Arranque (build de frontend + uv run uvicorn, puerto 8001)
├── accounts.db           ← Base de datos SQLite (en .gitignore, es la que usa la app)
├── backups/               ← Copias locales de bases de datos (en .gitignore)
├── <id-cuenta>.csv       ← Un CSV por cuenta (import/export, ya no activo; en .gitignore)
├── <id-cuenta>.example.csv ← Fixture sintético versionado (mismo formato, sin datos reales)
├── scripts/migrate_csv_to_sqlite.py ← Importa movimientos de los CSV a SQLite (una cuenta ya existente)
├── docs/info/BACKLOG.md        ← Trabajo pendiente
└── tests/                 ← Suite de regresión del backend (ver tests/README.md)
```

No existe un directorio `backend/`. El layout hexagonal vive en la raíz.

---

## Instalar y arrancar

Requisitos: [uv](https://docs.astral.sh/uv/), Bash 3.2 o posterior y Node.js 24.15 o posterior, dentro de la serie 24. `npm` se instala con Node.js; `uv` instala Python 3.13 para la aplicación.

La matriz de CI es Ubuntu 24.04 x86_64 y macOS 15 arm64; ejecuta pruebas backend con Python 3.11 y 3.13, pruebas y build del frontend con Node.js 24.15.0, y un smoke HTTP del launcher con reinicio y recuperación de SQLite. El launcher usa Python 3.13, instalado por `uv`; la matriz backend no selecciona ni cambia la versión del launcher. La CI usa runners sin escritorio y no sustituye la validación visual de un escritorio Linux ni acredita otras versiones o arquitecturas.

Para instalar una [versión publicada](https://github.com/borja-gh/borja-accounts/releases), descarga el archivo de fuentes y `SHA256SUMS`. Sustituye la versión del ejemplo por la que has descargado. Si ya tienes un checkout, ejecuta `./run.sh` en la raíz.

```bash
shasum -a 256 -c SHA256SUMS
tar -xzf borja-accounts-0.2.0.tar.gz
cd borja-accounts-0.2.0
./run.sh
```

En Linux, usa `sha256sum -c SHA256SUMS` en lugar de `shasum -a 256 -c SHA256SUMS`.

El launcher instala dependencias desde los lockfiles, compila el frontend y sirve la aplicación en **http://127.0.0.1:8001**. Si no hay navegador o escritorio, abre esa URL manualmente; para no intentar abrir el navegador, ejecuta `ACCOUNTS_OPEN_BROWSER=0 ./run.sh`.

En una base vacía, pulsa **+ Crear tu primera cuenta** y elige nombre, tipo (Ahorro o Inversión) y divisa (EUR, USD o Mixta EUR/USD). El saldo inicial es opcional. Para registrar una apertura en una cuenta mixta, elige también la divisa del importe. Usa **Añadir movimiento** en la cuenta creada para registrar actividad. En inversión, **+ Holding** permite registrar posiciones por ticker.

Para parar, pulsa Ctrl+C en la terminal donde está ejecutándose el launcher. Al volver a arrancar, las cuentas y movimientos siguen ahí.

### Publicar la API de agentes bajo demanda

Tras arrancar la app, `./run.sh` pregunta en una terminal interactiva si quieres publicar la API con Tailscale Funnel durante esa ejecución. Pulsa Intro para mantener el uso local o responde `s` para publicar. Esta opción requiere Tailscale conectado, su CLI disponible en `PATH`, MagicDNS, HTTPS y permisos de Funnel para ese equipo. En macOS, usa la variante de código abierto con `tailscale` y `tailscaled`. [Requisitos de Funnel](https://tailscale.com/docs/features/tailscale-funnel) · [Variantes de Tailscale para macOS](https://tailscale.com/kb/1065/macos-variants)

Al aceptar, el launcher inicia el servidor de integración en `127.0.0.1:8002` con la misma SQLite que el panel local. Comprueba los permisos sobre el puerto 443 y espera hasta diez minutos por la conexión HTTPS en segundo plano, incluida la primera propagación DNS. Tras verificarla, muestra la URL pública `*.ts.net` y la ruta `/api/v1/openapi.json`, que exige un token Bearer vigente y devuelve el contrato filtrado para ese token. El listener publicado contiene solo la API de integración. El panel y la gestión de tokens se sirven en `127.0.0.1:8001`.

En la sección **Agentes** del panel de ajustes, pon nombre al token y concede permisos por cuenta con caducidad. Configura el agente con el enlace OpenAPI y el token en su almacén de credenciales. Para un agente local, copia OpenAPI directamente desde el panel. Para un agente remoto, usa el enlace HTTPS que imprime el launcher. [Contrato y permisos de la API](docs/info/AGENT_API.md)

Funnel usa el puerto HTTPS 443 de Tailscale. Si Serve o Funnel ya lo utiliza, o si falla algún requisito, el launcher informa del motivo y continúa con el producto local. Cada apertura requiere una confirmación interactiva: Intro, una respuesta negativa o una entrada por pipe mantienen la API de integración apagada. La apertura caduca a los 30 minutos, incluido el tiempo de verificación HTTPS, y no se renueva ni se vuelve a abrir automáticamente. Para publicar de nuevo, detén el launcher si sigue abierto, ejecútalo y confirma otra apertura.

Ctrl+C y el cierre de la terminal detienen el listener de integración y el túnel de esa ejecución. El supervisor vigila un canal de vida cuyo único escritor es el launcher. Un proceso independiente protege el mismo grupo de procesos: cierra la API y Funnel si muere el supervisor o caduca la apertura, y fuerza su terminación tras cinco segundos de gracia. El panel local puede seguir abierto cuando caduca la publicación. [Referencia del comando Funnel](https://tailscale.com/kb/1311/tailscale-funnel)

Al apagar o reiniciar el equipo, termina la API local. Funnel se ejecuta en primer plano y su publicación también termina con esa sesión. Al volver a encender el equipo, publica de nuevo solo si ejecutas el launcher y confirmas. [Comportamiento de Funnel al reiniciar](https://tailscale.com/docs/reference/tailscale-cli/funnel#effects-of-rebooting-and-restarting)

### Datos, actualización y recuperación

La base SQLite se guarda por defecto en `accounts.db` en la raíz del repositorio. Puedes usar otra ruta definiendo `BORJA_ACCOUNTS_DB` antes de arrancar; la interfaz no cambia esa ubicación.

Antes de actualizar, para la aplicación y copia el fichero indicado por `BORJA_ACCOUNTS_DB`, o `accounts.db` si la variable no está configurada, a una ubicación segura fuera del código. Descarga y descomprime la nueva versión en otra carpeta; arráncala indicando la misma ruta absoluta de la base:

```bash
BORJA_ACCOUNTS_DB="/ruta/absoluta/accounts.db" ./run.sh
```

El arranque puede migrar el esquema de SQLite. La migración de divisas asigna a cada movimiento, presupuesto y lote existente la divisa de su cuenta fija. Conserva los importes, saldos almacenados, enlaces de transferencia, identificadores y versiones HTTP. Guarda también los ficheros `-wal` y `-shm` junto a la base si existen. Para recuperar una copia, para la aplicación, guarda aparte la base actual y sus ficheros acompañantes, reemplaza la base por la copia elegida y restaura sus acompañantes. Después arranca de nuevo.

Las tablas históricas `assistant_saved_queries`, `assistant_pending_queries` y `assistant_preferences` se conservan inactivas en las bases existentes. La aplicación no las crea, lee, modifica ni ejecuta sus consultas. Las cuentas, movimientos y preferencias de vista se conservan; el ID legacy `assistant` se ignora al guardar la vista.

La release distribuye un snapshot de fuentes sin historial Git. Usa el archivo de la release para instalar la beta.

### Importar un CSV (opcional; no es el arranque)

`scripts/migrate_csv_to_sqlite.py` solo trae movimientos a una cuenta **ya existente**. El id del fichero (`<id-cuenta>.csv`) debe coincidir con el id de esa cuenta (el slug del nombre al crearla).

```bash
# Ejemplo con los fixtures versionados, después de crear en la UI
# cuentas cuyo id sea cash1 / investment1:
cp cash1.example.csv cash1.csv
cp investment1.example.csv investment1.csv
uv run python scripts/migrate_csv_to_sqlite.py --db-path accounts.db
```

Si no hay cuentas en la BD, el script termina con «cuentas conocidas: ninguna».

---

## Formato de los CSV (import/export)

El importador lee un CSV por cuenta. Las cuentas fijas admiten el formato de cinco columnas. `Subconcepto` es opcional en ambos formatos.

| Columna  | Tipo     | Descripción                               |
|----------|----------|-------------------------------------------|
| Fecha    | datetime | Fecha y hora del movimiento               |
| Tipo     | string   | Categoría del movimiento (ver tabla)      |
| Concepto | string   | Descripción libre                         |
| Total    | float    | Importe nativo del movimiento |
| Saldo    | float    | Saldo acumulado de la misma divisa |

En cuentas mixtas cada fila requiere `Moneda` con `EUR` o `USD`. El importador recalcula `Saldo` por moneda. En cuentas fijas deriva la divisa de la cuenta y, si el CSV incluye `Moneda`, exige que coincida. `CSVMovementRepository.save` escribe `Moneda` para cuentas mixtas aun cuando solo tengan movimientos de una divisa. Recibe el modo de cuenta como `account_currency`.

El formato ampliado exporta `TransferLinkId` y `ExchangeRate` cuando existen. Para importar una transferencia con UUID explícito, incluye ambas patas en la misma importación o conserva la otra pata en SQLite. El emparejamiento histórico por concepto y fecha se aplica a los CSV antiguos de cuentas fijas. El CSV conserva el enlace de transferencia. SQLite conserva los UUID y versiones de cada movimiento.

---

## Tipos de movimiento

Válidos por `kind` de cuenta, no por cuenta individual -- cualquier cuenta CASH admite los mismos tipos que cualquier otra cuenta CASH, e igual para INVESTMENT (`domain/value_objects.py:TIPOS_POR_KIND`).

### CASH (cuentas de ahorro)

| Tipo interno  | Nombre en UI      | Efecto sobre saldo | Descripción                                |
|---------------|-------------------|--------------------|--------------------------------------------|
| Gasto         | Gasto             | Resta              | Cualquier gasto                            |
| Ingreso       | Ingreso           | Suma               | Entrada puntual de dinero                  |
| Nómina        | Nómina            | Suma               | Ingreso periódico (clases, sueldo...)      |
| Devolución    | Devolución        | Suma               | Reembolso de un gasto previo               |
| Apuestas      | Apuestas          | Resta              | Banca enviada a una ronda de apuestas      |
| Apuestas_r    | Cobro apuesta     | Suma               | Retorno recibido de una ronda de apuestas  |
| Transferencia | Transferencia     | Resta              | Dinero enviado a otra cuenta               |

### INVESTMENT (cuentas de inversión)

| Tipo interno  | Nombre en UI  | Efecto sobre saldo | Descripción                               |
|---------------|---------------|--------------------|--------------------------------------------|
| Gasto         | Gasto         | Resta              | Comisiones u otros gastos                 |
| Ingreso       | Ingreso       | Suma               | Entradas de dinero                        |
| Inversión     | Inversión     | No mueve el saldo  | Acumula invertido por concepto; el dinero sigue contando en el Saldo a coste |
| Inversión_r   | Retorno inv.  | Mueve el neto      | Solo (retorno − invertido de ese concepto), no el retorno bruto |
| Transferencia | Transferencia | Resta              | Dinero enviado a otra cuenta               |

> El nombre en UI es solo visual. El valor que se guarda en el CSV y se valida en el backend siempre es el tipo interno. `Saldo Inicial` existe como tipo interno al crear la cuenta; no se ofrece en el formulario de alta de movimientos.

---

## Lógica de saldo

El saldo se recalcula desde cero en cada divisa al añadir, editar o borrar un movimiento. Cada fila almacena el saldo de su propia divisa. Los registros se ordenan por fecha antes del cálculo. Para fechas idénticas se respeta el orden de inserción.

**Tipos que suman:** `Ingreso`, `Saldo Inicial`, `Nómina`, `Devolución`, `Apuestas_r`

**Tipos que restan:** todos los demás salvo el par `Inversión`/`Inversión_r` (`Gasto`, `Apuestas`, `Transferencia`)

**`Inversión`/`Inversión_r` son un caso especial, no positivo/negativo simple** (`domain/services/ledger.py::recalculate_balances`): abrir una posición (`Inversión`) **no mueve el saldo** — solo se acumula el capital invertido por concepto —, y cerrarla (`Inversión_r`) solo mueve el saldo por la ganancia o pérdida neta (retorno − invertido), no por el retorno bruto.

**Una cuenta INVESTMENT con `portfolio_holdings` deriva el KPI "Saldo" y el gráfico «Capital aportado · histórico» del mismo ledger fusionado** (`GetSaldoEvolucionUseCase` recálcula; no pinta `movements.balance` crudo). `build_investment_ledger` añade una fila `Inversión` sintética (no persistida) por cartera **abierta**.

---

## Interfaz

### Header

Muestra los saldos **agregados por divisa nativa** y el desglose por cuenta. Cuando intervienen EUR y USD, muestra una estimación del capital total en la divisa seleccionada con el tipo de cambio al contado de yfinance. El botón **⇄ Transferencia** está disponible con dos cuentas o con una cuenta mixta. El engranaje abre el **panel de ajustes**.

**Todas las cuentas** permite reducir y expandir el bloque de capital; el plegado no modifica cuentas, movimientos ni la navegación entre cuentas.

### Selector de cuenta (tabs)

Una pestaña por cuenta. Usa **+ Cuenta** para el alta. Cada cuenta mixta presenta los dos saldos y un selector EUR/USD. La selección determina la moneda de los KPIs, gráficos, presupuestos, carteras, apuestas y tabla de movimientos, y se recuerda por cuenta durante la sesión. Al cambiar de cuenta o divisa, los filtros de la vista vuelven a su valor por defecto.

Sin cuentas, un onboarding vacío invita a crear la primera.

### Panel de ajustes

Diálogo horizontal ancho centrado en escritorio (pantalla completa en móvil) con navegación por pestañas; cierra con Esc, clic en el overlay o su botón de cierre, y devuelve el foco al engranaje. Las pestañas se recorren con las flechas del teclado. Reúne la configuración en tres pestañas:

- **Cuenta** permite convertir una cuenta fija en mixta, elegir tema y personalizar la vista. La conversión habilita la segunda divisa sin reescribir los datos existentes y guarda la divisa de origen. Los agentes con acceso a la cuenta usan desde ese momento el contrato de cuenta mixta. La reversión a la divisa de origen solo está disponible para cuentas convertidas desde una fija cuya segunda moneda nunca se ha usado: cualquier movimiento, transferencia, holding (abierto o cerrado) o presupuesto en la segunda moneda la bloquea de forma irreversible, aunque después se borre o se cambie de divisa, y un saldo cero en la segunda moneda no hace revertible la cuenta. Las cuentas mixtas desde el alta o sin origen comprobable no pueden revertirse. Un PDF con sección vacía de una divisa no supone actividad. `GET /api/accounts/{cuenta}/currency-options` (solo local) previsualiza la reversión con los conteos y saldos nativos por divisa; el `PUT` de la cuenta revalida la condición atómicamente, también junto al tema.
- **KPIs generales** consolida las cuentas en la divisa elegida. La selección de periodo y divisa se conserva durante la sesión. Las ayudas de cada indicador desglosan ingresos ordinarios y beneficio realizado de inversiones, gastos netos de devoluciones y balance. Cada fila muestra la moneda de origen, el cambio aplicado y el balance convertido. La conciliación desplegable relaciona el saldo inicial, el balance, las transferencias y los demás movimientos con el saldo final. La tabla de tipos explica cómo afecta cada apunte al saldo y a los indicadores.
- **Agentes**: emisión, revocación y rotación de tokens, edición de permisos por cuenta y enlaces de conexión y documentación. Los revocados se muestran en un historial plegado; quitarlos de la vista solo oculta sus IDs en el navegador sin borrar la trazabilidad.

Las tarjetas de **Ingresos**, **Gastos netos** y **Balance** comparan cada importe con el periodo anterior y con la media histórica. La media usa el mismo tipo de cambio y las mismas reglas de cálculo que el periodo seleccionado. La ventana es común a todas las cuentas y solo incluye periodos completos anteriores al seleccionado. Si el primer movimiento global cae después del día 1, se descarta ese mes. Los trimestres y años se alinean con el calendario. En rangos personalizados se cuentan bloques de igual duración hacia atrás desde el inicio del rango. Los periodos intermedios sin actividad valen cero. El periodo en curso queda fuera de la media.

El detalle indica el intervalo y el número de periodos incluidos. Si no hay ninguno completo se muestra **Sin histórico**. Una media de cero conserva su comparación. Los ingresos ordinarios, el beneficio realizado, los gastos brutos y las devoluciones se comparan solo con el periodo anterior.

---

### Vista CASH

#### KPIs

Cuatro tarjetas. El **PeriodSelector** (esquina del hero: **Mes** / **Trimestre** / **Año** / **Personalizado**) solo afecta a estas tarjetas, no a los gráficos:

- **Saldo actual** — último balance del ledger (siempre el saldo real, **sin filtrar** por período)
- **Ingresos y devoluciones** suma nóminas, ingresos ordinarios y devoluciones. El desglose separa los ingresos de las devoluciones. Los ingresos con `transfer_link_id` corresponden a transferencias entrantes y quedan excluidos.
- **Gastos (brutos)** incluye los gastos y las salidas sin contraparte registrada. La tarjeta de entradas ya recoge las devoluciones.
- **Balance** equivale a las entradas menos los gastos brutos. Las transferencias enlazadas, las apuestas y las inversiones quedan fuera de este cálculo.

La API local de KPIs devuelve `entradas` y `entradasDelta.diff` para el total de ingresos y devoluciones y su variación. El campo `ingresos` conserva los ingresos ordinarios y `gastos` expresa el gasto neto de devoluciones.

(`domain/services/kpi.py`, `net_flows`.)

Las devoluciones reducen el gasto de su propia fecha, concepto y subconcepto; no se reasignan al mes original. Una devolución sin subconcepto se agrupa en **Otros**. La misma regla se aplica a los KPIs, presupuestos, rankings, comparativas, histogramas y series temporales. Los movimientos conservan su tipo e importe originales. La suma de los netos mensuales coincide con el neto del intervalo completo.

El gasto original puede estar fuera del historial registrado. Una **Devolución** se puede añadir directamente o reclasificar desde **Editar movimiento** y puede dejar negativo el gasto neto de su concepto y subconcepto.

Cada KPI de ingresos/gastos/balance muestra un delta `↑ +X vs ant.` comparando con el período equivalente anterior. Para gastos la lógica se invierte: bajar es positivo.

Si el gasto del mes calendario actual va por encima (o por debajo) de la media de los 3 meses anteriores con datos, aparece un aviso suave bajo los KPIs (`GastoAlert`), en la divisa de la cuenta. La media incluye meses con gastos o devoluciones aunque su neto sea cero o negativo; si la media no es positiva, el aviso muestra importes sin porcentaje.

#### Presupuesto de CASH

Las cuentas CASH permiten definir un presupuesto agregado mensual o anual por divisa. El estado muestra presupuesto, gasto real (`Gasto` − `Devolución`), restante, porcentaje consumido y exceso.

#### Rango de desglose y apuestas

Un único **RangeFilterBar** compartido por los tres gráficos y por Análisis de apuestas. **Default: `Todo`.** No hay filtro independiente por panel.

Los rangos son **meses de calendario** (no ventanas rodantes de 30/90/180 días). Ejemplo en junio:

- `Mes` — solo junio (desde el día 1)
- `3 meses` — abril + mayo + junio
- `6 meses` — enero … junio
- `Personalizado` — rango de meses inclusive

Opciones (se ocultan si no hay datos en ese rango): `Todo` / `6 meses` / `3 meses` / `Mes` / un botón por cada año con datos / chip Personalizado.

La tabla de movimientos no usa este rango: tiene su propio buscador.

El selector **Trimestral** usa el trimestre natural en curso (ene–mar, abr–jun, jul–sep, oct–dic) frente al trimestre natural anterior. Los selectores **Mensual** y **Anual** siguen el mes y el año naturales, igual que el KPI del periodo.

#### Extracto mensual

En **Desglose → Extracto mensual**, introduce la ruta absoluta de una carpeta local existente con permiso de escritura y soporte de enlaces duros. Cada cuenta CASH conserva su propia carpeta y empieza a seguir el último mes natural cerrado cuando se configura por primera vez. Un mes se habilita el día 1 del mes siguiente según la hora local del equipo. Los meses omitidos y los meses sin actividad siguen pendientes hasta exportarlos.

**Exportar PDF y CSV** crea un par de archivos por cuenta y mes dentro de la subcarpeta `MM-YY` de la carpeta configurada: `MM-YY-NombreVisibleCuenta.pdf` y `detalle-NombreVisibleCuenta.csv`, con el mismo sufijo de versión en ambos cuando se regeneran. El nombre visible usa `account.name` conservando mayúsculas y acentos, sustituyendo separadores y caracteres peligrosos por `-`; si dos cuentas llegan a un mismo nombre de archivo, la segunda exportación devuelve conflicto sin sobrescribir ni mezclar los archivos de la primera. El PDF conserva al inicio el resumen económico, el resumen por tipo y los saldos por moneda, y después abre una página nueva por cada tipo con actividad en el mes elegido o en el anterior, con su desglose por concepto y subconcepto frente al mes anterior; las continuaciones repiten la cabecera de la tabla. El PDF no incluye apuntes individuales ni gráficos. En una cuenta mixta, cada divisa tiene su propio resumen y sus páginas de tipo, y el CSV recoge todos los apuntes del mes en las dos divisas nativas.

El CSV es UTF-8 con BOM y separador `;`, apto para Excel. Incluye cuenta, fecha y hora con microsegundos, divisa, tipo legible y tipo original, concepto, subconcepto, importe firmado y saldo con la precisión guardada, UUID del apunte y referencia de transferencia y tipo de cambio cuando existen. Los apuntes siguen el orden estable del historial.

La variación del saldo incluye también transferencias entre cuentas, apuestas y aperturas. Para comprobarla, la aplicación recalcula los saldos desde el inicio del historial y contrasta cada uno con el registrado. Solo atribuye una diferencia al redondeo cuando los saldos coinciden. La restauración de la aplicación requiere una copia de SQLite.

El historial conserva la ruta de cada PDF y, en los pares nuevos, la del CSV aunque cambie la carpeta o la cuenta se convierta a mixta. Las exportaciones previas a los pares solo muestran su PDF (`csvPath` nulo). Editar los movimientos deja intactos los archivos ya generados.

Un mes ya exportado no se reescribe: **Regenerar** en el historial crea un par nuevo (`-v2`, `-v3`…) en la carpeta configurada y conserva los archivos anteriores. Repetir la exportación sin regenerar devuelve la versión vigente sin escribir otro archivo. La escritura es atómica y el mes solo sale de pendientes cuando ambos archivos quedan registrados; si uno falla, no queda registrado ningún archivo nuevo del intento y se puede reintentar.

La app registra el éxito tras escribir los archivos. Si el destino está ocupado, conserva los archivos existentes y el mes pendiente. Puedes mover esos archivos o elegir otra carpeta y reintentar. Si la escritura se completó justo antes de una interrupción, el reintento verifica las mismas copias en su carpeta original y recupera la entrada del historial.

La carpeta y el historial viven en la base SQLite del panel. Para recuperar también los PDF y los CSV, guarda una copia de la carpeta de destino. El panel local es el único que ofrece la configuración y las exportaciones.

#### Gráfico: Evolución del saldo

Línea de saldo a lo largo del tiempo, en la divisa de la cuenta, con **media móvil de 30 días** (línea punteada) calculada en el cliente sobre la serie del rango activo; el API devuelve la serie sin media.

#### Gráfico: Evolución del gasto mensual

Panel CASH situado después de Gastos por concepto y antes de Movimientos. Muestra tres series mensuales superpuestas: **Gastos brutos** (roja, `Gasto` y salidas externas, positiva), **Devoluciones** (azul, positiva) y **Gasto neto** (violeta discontinua, `Gasto` − `Devolución`, firmado, conservando valores negativos), sin aplicar medias. La leyenda interactiva activa o desactiva cada serie de forma independiente (nunca las tres a la vez a cero); las tres están visibles al inicio y la visibilidad se conserva al cambiar de concepto, subconcepto o rango. Permite seleccionar el total, un concepto o uno de sus subconceptos. Los movimientos sin subconcepto aparecen como **Otros (sin subconcepto)**.

Tiene un rango temporal propio: todo el histórico, últimos meses de calendario, año o intervalo personalizado. Incluye meses sin gasto a cero; el histórico empieza en el primer movimiento de la cuenta y termina en el mes actual. Los años en curso terminan en el mes actual; los intervalos personalizados incluyen ambos meses extremos. El mes actual contiene lo registrado hasta el momento. Los selectores conservan el catálogo histórico al cambiar de rango.

El panel usa el tema y la divisa de la cuenta y se refresca al modificar movimientos. Se activa u oculta de forma independiente en **Personalizar vista** (sección **Cuenta** del panel de ajustes), con persistencia por cuenta. Forma parte de la vista predeterminada; las vistas personalizadas existentes conservan su selección y pueden activarlo desde esa sección. Los filtros se reinician al cambiar de cuenta, igual que en los demás gráficos.

#### Gráfico: Evolución mensual

Las barras de cada mes muestran, de izquierda a derecha, **Gastos brutos** (rojo, hacia abajo), **Ingresos** (verde), **Devoluciones** (azul) y **Neto total** (violeta, con signo). La línea discontinua une los extremos de las barras de neto y se oculta junto con ellas desde la leyenda. El tooltip muestra el gasto bruto en positivo y la variación del neto si el informe incluye el mes natural inmediatamente anterior.

La línea horizontal punteada indica la media del neto mensual del periodo seleccionado. El cálculo incluye los meses sin movimientos como cero y el mes en curso con lo registrado hasta la fecha. La media se redondea a céntimos al final. Se oculta en periodos de un solo mes o sin datos.

#### Gráfico: Gastos por concepto

El panel ofrece agregado **Mes** o **Año**. En **Mes**, el selector ofrece **Histórico**, **Este mes**, **Mes anterior** y **Elegir mes**, con controles de mes y año para consultar cualquier mes individual del historial, incluidos los huecos sin movimientos. Histórico permite elegir **Media/mes** o **Total** y conserva su detalle. Cada mes muestra el total neto del mes natural seleccionado, con desglose por subconcepto y comparativas frente al mes calendario inmediatamente anterior y a la media histórica de los meses previos al seleccionado. Los meses se consultan completos, también al cambiar de año; los meses sin movimientos muestran el estado vacío. En **Año**, la barra de rango ofrece **Histórico**, **Este año**, **Año anterior** y **Elegir año**, y el ranking conserva la misma estructura con unidades por año (**Media/año** y desviación por año) sobre los valores mensuales del backend. La selección solo afecta a Gastos por concepto.

**Ranking** — el visor ordena los conceptos por gasto neto firmado descendente, con las devoluciones netas al final. Los conceptos totalmente compensados a cero aparecen sin barra en el histórico y en el agregado anual. El mes individual los omite. La longitud de las barras usa una escala común de raíz cuadrada, con los gastos a la derecha del cero y las devoluciones a la izquierda; su explicación se muestra solo en el tooltip accesible de la etiqueta «Escala de raíz cuadrada», sin texto visible permanente. Cada concepto conserva su identidad propia; el subconcepto es un detalle opcional del movimiento, no una categoría padre común. En modo **Media/mes**, el gasto del período divide entre los meses de calendario de la ventana, incluyendo meses sin movimientos; en `Todo`, la ventana va desde el primer movimiento registrado en la cuenta hasta el mes actual. También hay modo **Total**.

El ranking y sus métricas (media, desviación e histograma diario neto) se mantienen agrupados por concepto padre. **Ver histograma** muestra la distribución de los netos diarios de los días con gastos o devoluciones, incluidos ceros y negativos. El desglose presenta los subconceptos **con actividad en el rango** en orden descendente de gasto neto firmado y aplica la misma escala de raíz cuadrada con un dominio común dentro de cada desglose. Las filas del desglose carecen de histograma y desviación propios. Un subconcepto nulo se etiqueta **Otros**; si solo hay un valor de subconcepto para el concepto en el rango, se omite el desglose. En movimientos, el subconcepto opcional se puede añadir y editar para cualquier tipo y se expone en su propia columna.

#### Análisis de apuestas

KPIs de resumen (lifetime, no afectados por el rango) y dos tablas: posiciones abiertas e historial cerrado.

**Strip de KPIs (lifetime):**

- **Total apostado** — suma de todas las entradas `Apuestas` históricas
- **P&L neto** — balance acumulado de todas las apuestas cerradas
- **Win rate** — porcentaje de apuestas cerradas con balance positivo
- **En juego ahora** — posiciones abiertas (concepto con `Apuestas` pero sin `Cobro apuesta`)

> Los KPIs son siempre históricos completos. El RangeFilterBar solo controla qué filas aparecen en el historial cerrado (por fecha de cierre `fr`).

**Posiciones abiertas** — tabla con las rondas sin cobro. Botón **Cerrar**: modal pre-rellenado (concepto y banca); se introduce el importe recibido y la fecha. Confirmar crea el `Cobro apuesta` (`Apuestas_r`). **0 = pérdida total** (el API lo admite solo en este tipo). Neutro = devolver exactamente la banca.

**Historial cerrado** — columnas: Concepto, Inicio, Cierre, Banca, Devuelto, Balance, Crec. **No hay** Bal. Hist. ni Crec. Hist.

#### Tabla de movimientos y buscador

Por defecto se muestran los **últimos 20 movimientos**. En las cuentas mixtas el histórico conjunto identifica la divisa y el saldo nativo de cada fila. Su filtro **Todas / EUR / USD** es independiente de la divisa de los indicadores y del panel de totales. Al añadir un movimiento se puede elegir su moneda. Al duplicar se conserva la de origen. **Editar** conserva los campos omitidos, incluida la precisión de la fecha y del importe. Permite reclasificar un movimiento ordinario y, en una cuenta mixta, reasignar su divisa conservando el número introducido. En CASH, una `Transferencia` sin enlace puede reclasificarse a `Gasto` conservando importe, saldo, fecha y divisa salvo edición expresa; las patas enlazadas quedan protegidas. Los movimientos de lotes se editan desde su cartera. El saldo inicial y las filas sintéticas quedan protegidos.

En el formulario CASH, registra una salida a una cuenta externa como **Gasto** con el concepto «A {cuenta}». Para el reembolso usa **Devolución** con el mismo concepto. Las salidas históricas de tipo `Transferencia` sin enlace se muestran, filtran y duplican como gastos. Su tipo almacenado se conserva hasta que se reclasifiquen expresamente.

Los traspasos entre cuentas propias se muestran como **Transferencia saliente** y **Transferencia entrante** según el sentido de cada apunte. La tabla, las sugerencias y los totales usan la misma clasificación. En los dos apuntes se protegen tipo, concepto, divisa e importe y se sincronizan fecha y detalle. Una transferencia nueva entre divisas exige un importe de destino positivo tras el redondeo a céntimos. Borrar uno de los apuntes enlazados elimina también su contraparte.

Encima hay un **buscador** (tipo / concepto / subconcepto / importe exacto / fecha) sobre las divisas seleccionadas en la tabla. El filtro por subconcepto aparece cuando se define un concepto existente y sus sugerencias se limitan a ese concepto. El importe exacto acepta coma o punto decimal y se combina con los demás filtros. Con búsqueda activa se muestran hasta 500 resultados; **Limpiar** vuelve a los últimos 20.

Clic en un concepto de la tabla filtra por ese concepto.

#### Total por tipo y concepto

Suma un tipo y concepto de la divisa activa con **Todos**, incluidos los movimientos sin subconcepto. Si hay subconceptos, se puede seleccionar uno o **Sin subconcepto** cuando existan movimientos sin ese dato. Cambiar de tipo o concepto restablece el detalle a **Todos** y conserva el intervalo. El intervalo inicial va de **Siempre** hasta **Hoy** y ambos extremos son inclusivos e independientes. Para `Gasto` se suma el neto con signo (`Gasto` − `Devolución`), incluyendo las salidas externas sin enlace en CASH.

#### Formulario: Añadir movimiento

A la derecha de la tabla. Autocompletado de concepto por frecuencia (prefijo, case-insensitive) y campo opcional de subconcepto para todos los tipos. Todos los formularios de fecha y hora usan un calendario y un selector de horas completas de `00:00` a `23:00`, sin AM/PM; se inicializan con la hora local actual. Este selector se aplica al alta y edición de movimientos, alta de holdings, transferencias y cierres de posiciones, carteras y apuestas.

**Validaciones del servidor:**

- `Devolución` admite concepto y subconcepto libres, también cuando el gasto queda fuera del histórico de la cuenta.
- `Cobro apuesta` (`Apuestas_r`) requiere una `Apuestas` de la misma divisa, concepto y subconcepto. Cada combinación se puede liquidar una vez.
- `Retorno inv.` (`Inversión_r`) requiere una `Inversión` de la misma divisa y concepto.
- La edición de un movimiento de origen debe conservar un origen compatible para su retorno en la divisa original.

**Autocompletado del concepto:**

- `Cobro apuesta` → apuestas abiertas
- `Devolución` → conceptos y subconceptos de gastos y devoluciones registrados, con entrada libre

#### Eliminar cuenta

Botón en el hero. `DELETE /api/accounts/{cuenta}` borra la cuenta y su histórico.

---

### Vista INVESTMENT

Vista de cartera de inversión en la **divisa seleccionada**. Una holding conserva la divisa que se asigna al darla de alta. Los campos SQLite con sufijo `_usd` almacenan precios y capital en la moneda nativa de su lote. Las compras, la caja y los cierres se calculan en esa moneda.

Los campos de importes, precios, títulos y tipo de cambio aceptan coma o punto como separador decimal, sin separadores de miles. El alta de holdings usa el selector de fecha y hora común a toda la app (`00:00` a `23:00`).

**Precios actuales** consulta yfinance y muestra las posiciones actualizadas y los tickers que fallaron. Convierte la cotización, cuando hace falta, a la divisa del lote. **+ Holding** registra cartera, ticker, títulos, precio bruto, comisión de compra y fecha, con la caja disponible en la divisa activa. Exige caja suficiente para el coste con comisión. Una cuenta fija en EUR también ofrece el conversor de precios de compra en USD. Introduce la comisión directamente en la divisa del lote.

Cada lote tiene **Editar** (`PATCH .../portfolio-holdings/{id}`). Cada cartera abierta tiene **Renombrar cartera**, y cada fila del **Historial de carteras** tiene **Renombrar** (ambas usan `POST .../portfolio-holdings/rename-portfolio`). Ver las reglas en «Títulos, precios brutos e importes netos» y «Renombrar cartera».

#### KPIs (cinco tarjetas)

PeriodSelector: **Mes** / **Trimestre** / **Año** (sin Personalizado). (`KpiCardsInvestment.tsx`, `domain/services/investment_kpi.py`)

- **Saldo** — cash + capital invertido a **coste** (ledger fusionado; no es valor de mercado). Comprar un lote **no saca** saldo: el dinero desplegado se ve en **En carteras**. Subtítulo: caja = Saldo − En carteras
- **Saldo preventa** — Saldo + Σ(valor de mercado − coste) de holdings abiertas que ya tienen `current_price_usd`; las demás se quedan a coste
- **Aportado neto** (período) — transferencias entrantes − salientes entre cuentas en el período (`transfer_link_id`). Los cambios de divisa internos afectan al saldo de cada moneda.
- **En carteras** — capital invertido a coste (snapshot) + recuento de abiertas. Es un **desglose** del Saldo, no un extra: no sumar las dos tarjetas
- **P&L cerrado** (período) — suma de balances de posiciones `Inversión`/`Inversión_r` cerradas cuya fecha de cierre cae en el período

#### Rango de desglose y carteras

Un único **RangeFilterBar** (default `Todo`) para el gráfico de capital aportado y el historial del análisis de carteras. La distribución del capital y las carteras abiertas muestran el estado actual, independiente del rango. No hay sección de Transferencias en esta vista.

#### Gráfico: Capital aportado · histórico

Serie del ledger de la cuenta (capital aportado neto), con **media móvil de 30 días** calculada en el cliente. No es el valor de mercado del KPI Saldo preventa.

#### Gráfico: Capital por cartera

Barplot horizontal de todas las carteras abiertas, ordenadas por capital a coste, incluidos los conceptos legado abiertos. La longitud de cada barra y su color dentro de una escala de calor representan el importe; los tonos siguen el tema de la cuenta y los mayores importes son más oscuros. Muestra el importe en la divisa de la cuenta. No ofrece selector de total/media mensual ni incluye capital de posiciones cerradas.

La vista INVESTMENT permite añadir, duplicar y editar movimientos. El panel **Añadir movimiento** se configura en **Personalizar vista** y forma parte de la selección predeterminada. **Total por tipo y concepto** no se muestra ni se ofrece entre sus opciones; las selecciones antiguas de ese panel se ignoran.

#### Análisis de carteras

Cada cartera abierta con holdings es una fila expandible: ticker, empresa, precio medio, capital, precio actual (editable a mano o vía «Precios actuales»), PnL, estado, precio de cierre, anotación.

- El **PnL de un lote** vendido es el cobro neto menos el coste con comisión de compra. Para un lote abierto, se usa su valor de mercado menos ese coste.
- El **PnL de la cartera** aparece cuando **todos** sus tickers tienen algún precio.
- **Vender lote** pide el precio bruto, la comisión de venta y la fecha. El ledger registra `Inversión` por el coste de compra e `Inversión_r` por el cobro neto. La venta libera el coste de «En carteras» y ajusta el saldo por el P&L realizado. En el historial, **Editar venta** corrige el precio, la comisión o la fecha del mismo cobro.
- **Cerrar** vende todos los lotes abiertos del ticker elegido a un precio común. Una comisión en céntimos se reparte a céntimos en proporción al bruto redondeado de cada lote. Si la comisión tiene más decimales, se reparte con su precisión en proporción al bruto completo. Las unidades sobrantes se asignan por mayor resto y, en empate, por menor ID de lote. El histórico usa `cartera · ticker` mientras sigan abiertos otros lotes de la cartera. **Cerrar cartera** permite indicar el precio y la comisión de cada lote.
- La **anotación** no entra en ningún cálculo.

`POST /api/accounts/{cuenta}/portfolio-holdings/close-position` recibe `{ "portfolio": "Core", "ticker": "AAPL", "closePrice": 125.5012, "saleCommission": 1.25, "fecha": "2026-10-13" }`. La respuesta informa cuántos lotes y acciones se cerraron. El cierre de cartera recibe `{portfolio, fecha, prices: [{holdingId, closePrice, saleCommission}]}`. En cuentas mixtas, `currency` selecciona la divisa de los lotes a cerrar; cada lote se liquida en su divisa nativa.

Una cartera legado (sin filas en `portfolio_holdings`, flujo `Inversión`/`Inversión_r` en `movements`) se muestra sin composición por ticker. El historial filtrado por fecha de cierre aplica a ese legado.

#### Títulos, precios brutos e importes netos

Los precios `price` (devuelto como `avgPrice`) y `closePrice` son precios de ejecución brutos en la divisa nativa del lote (EUR o USD). Se guardan con hasta ocho decimales, al igual que las comisiones no negativas `buyCommission` y `saleCommission`. Los títulos admiten cuatro decimales. Para el ledger se redondea el resultado a céntimos una sola vez. El coste de compra es `round(títulos × price + buyCommission, 2)` y el cobro de venta es `round(títulos × closePrice − saleCommission, 2)`. Una venta puede dejar un cobro de cero. Las tablas muestran precios a cuatro decimales e importes a céntimos. Los formularios de edición conservan la precisión guardada.

- **Alta**: basta con dos de títulos, precio e invertido. Si se envían los tres, la tolerancia para el precio medio redondeado del broker es el mayor de 0,01 y el 0,1 % del bruto de compra.
- **Edición** (`PATCH`): solo cuentan los campos enviados con un valor distinto del guardado.
  - Al cambiar títulos o invertido, se deriva el precio bruto como (invertido − comisión) ÷ títulos, salvo que se envíe también un precio distinto.
  - Al cambiar precio y conservar títulos, se recalcula el invertido. Si cambian solo precio e invertido, se recalculan los títulos.
  - Cambian los tres: deben cuadrar o se rechaza.
  - Una corrección de solo la comisión de compra ajusta el coste guardado por la diferencia entre los costes calculados con ambas comisiones. En un lote abierto cualquier aumento del coste exige caja suficiente.
- En un lote cerrado se puede corregir la comisión de compra, el ticker y la empresa. La corrección actualiza el coste del ledger y el P&L realizado. La venta conserva su fecha si se omite `fecha` al editarla y requiere que la fecha sea igual o posterior a la compra.
- Las comisiones se inicializan a cero. En las ediciones, omitir un campo conserva su valor y enviar cero retira la comisión correspondiente. `fee` se admite como metadato legado. Los costes y cobros históricos conservan los importes persistidos.
- Cambiar el ticker reescribe el concepto de sus Inversión/Inversión_r (`cartera · ticker #id`) y borra el precio actual de mercado, que ya no corresponde.

#### Renombrar cartera

`POST .../portfolio-holdings/rename-portfolio` con `{ "portfolio": "Core", "newName": "Growth" }` cambia la cartera de todos sus lotes, abiertos y cerrados, reescribe sus conceptos persistidos y también el histórico legado sin lotes que usa el mismo nombre, todo en la misma transacción. Los KPIs (saldo, En carteras, caja) y las cifras del historial no cambian. Rechaza un nombre que ya usa otra cartera o un histórico legado, y un nombre con « · », que el historial usa como separador entre cartera y ticker.

Strip de KPIs de sección: capital invertido (abiertas) + historial cerrado.

#### Movimientos + añadir

Misma potencia que CASH (buscar, editar incluyendo fecha, duplicar, borrar por fila, eliminar cuenta).

No hay sección UI de transferencias de la cuenta. El endpoint `GET /api/accounts/{cuenta}/transferencias` existe y lo ejercita el golden master; ninguna vista lo consume.

---

### Cerrar apuesta (modal)

El botón **Cerrar** (solo en **Análisis de apuestas**, vista CASH) abre un modal con concepto y banca (solo lectura), importe recibido, fecha y hora, y subconcepto opcional. Crea `Cobro apuesta` (`Apuestas_r`). **0 = pérdida total.**

---

### Transferencia entre cuentas

El botón **⇄ Transferencia** abre un modal con origen, destino, importe, detalle opcional compartido y fecha. Para cada pata de una cuenta mixta, elige EUR o USD. Para cambiar divisa dentro de una cuenta mixta, selecciona la misma cuenta en ambos campos y divisas distintas. Al confirmar se registran dos patas:

- `Transferencia` (resta) en la cuenta origen, con el importe en su propia divisa
- `Ingreso` (suma) en la cuenta destino, con el importe convertido a la divisa de esa cuenta

**Si origen y destino tienen divisas distintas**, el modal pide el **tipo de cambio** (obligatorio). Botón **Consultar ahora** rellena el par EUR/USD vía yfinance; el usuario puede editarlo. El importe en destino es `total origen × tipo de cambio`, redondeado a 2 decimales. El tipo se persiste en `movements.exchange_rate` en ambas patas. Si las divisas coinciden, no se pide y `exchange_rate` queda `NULL`.

Las patas comparten `movements.transfer_link_id`. Editar la fecha o el detalle actualiza ambas patas en la misma transacción. Para cambiar el importe, la divisa o las cuentas, borra la transferencia y créala de nuevo. Borrar cualquiera de las patas borra las dos.

---

## API del backend

La API local se compone en `app/main.py` y traduce excepciones de dominio a JSON `{"error": ...}` con su código HTTP. La lógica financiera vive en `application/use_cases/` y `domain/services/`.

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/` | Sirve el build de React (`frontend/dist/index.html`) |
| GET | `/api/patrimonio` | Saldo por ID de cuenta, numérico para una cuenta fija y `{EUR, USD}` para una mixta |
| GET | `/api/accounts` | Lista con `id`, `name`, `kind`, `currency`, `theme` y `saldo` para fijas o `balances: {EUR, USD}` para mixtas |
| POST | `/api/accounts` | Alta de cuenta (+ `Saldo Inicial`) |
| PUT | `/api/accounts/{cuenta}` | Cambia el `theme`, convierte a mixta con `{"currency":"MIXED"}` o revierte a la divisa de origen con `{"currency":"EUR"\|"USD"}` cuando la segunda moneda nunca se ha usado. La validación de divisa y de tema se aplica atómicamente |
| GET | `/api/accounts/{cuenta}/currency-options` | Solo local (no expuesta a agentes). Devuelve `{currency, revertTo, blockedReason, byCurrency: {EUR, USD: {movementCount, holdingCount, balance}}}` con conteos de movimientos persistidos (sin filas sintéticas) y holdings por divisa nativa |
| DELETE | `/api/accounts/{cuenta}` | Borra la cuenta y su histórico |
| GET | `/api/data/{cuenta}` | Histórico completo con `Moneda` en mixtas y `_idx` global a la cuenta (`null` en sintéticas). `include_identity=true` incluye `_etag` y `_linkedTransfer`, marca las patas enlazadas con `transferLinked` y las filas de lotes con `holdingManaged` |
| GET | `/api/accounts/{cuenta}/kpis` | KPIs CASH (saldo, ingresos, gastos, balance + deltas; `gastosBrutos` y `devoluciones` positivos con sus deltas, `gastos = gastosBrutos − devoluciones`). `period=mes\|trimestre\|año\|custom` |
| GET | `/api/kpis/consolidated` | KPIs entre cuentas en `currency=EUR\|USD`: ingresos = Nómina/Ingreso sin transferencia de cash + PnL realizado de inversión; gastos = gastos brutos de CASH (incluidas las salidas sin enlace) − devoluciones; balance = ingresos − gastos. Añade `gastosBrutos` y `devoluciones` positivos con sus deltas, y los deltas independientes `ingresosCashDelta` e `ingresosPnlDelta`. El campo `desglose` lista por cuenta y divisa `accountId`, `name`, `kind`, `currency`, `rate` (multiplicador a la divisa objetivo), `ingresosCash`, `ingresosPnl`, `gastosBrutos`, `devoluciones`, `gastos`, `balance`, `balanceConvertido` y `conciliacion` (`saldoInicial`, `transferenciasEntrantes`, `transferenciasSalientes`, `otros`, `saldoFinal`); los importes por fila están en moneda nativa salvo `balanceConvertido`, expresado en la moneda objetivo. `period=mes\|trimestre\|año\|custom` con periodos naturales (trimestre = ene–mar, abr–jun, jul–sep, oct–dic) y `range=YYYY-MM:YYYY-MM`. Convierte cada divisa con un único tipo de cambio al contado. Conserva los deltas frente al anterior y añade `historicalAverage` (o `null` sin histórico), con `periods`, `fromYm`, `toYm` inclusivos, medias `ingresos`, `gastos`, `balance` y sus respectivos deltas `{diff}` calculados como valor del periodo mostrado menos media |
| GET | `/api/fx` | Tipo de cambio al contado `base`→`quote` (EUR/USD, yfinance). El usuario confirma |
| GET | `/api/accounts/{cuenta}/investment-kpis` | KPIs INVESTMENT (saldo, **saldoPreventa**, **caja**, aportado, en carteras, PnL + deltas) |
| GET | `/api/accounts/{cuenta}/saldo-evolucion` | Serie temporal de saldo |
| GET | `/api/accounts/{cuenta}/gastos-mes-actual` | Alerta de gasto del mes (`alert`) |
| GET | `/api/accounts/{cuenta}/budget` | Presupuestos mensuales/anuales de una cuenta CASH |
| PUT | `/api/accounts/{cuenta}/budget` | Crea o actualiza un presupuesto por cuenta y período |
| DELETE | `/api/accounts/{cuenta}/budget/{id}` | Borra un presupuesto |
| GET | `/api/accounts/{cuenta}/budget-status` | Gasto real y estado del presupuesto (`period=month\|year`) |
| POST | `/api/accounts/{cuenta}/portfolio-holdings` | Alta de lote con `buyCommission` opcional. Devuelve `capital`, `buyCommission` y `caja` |
| PUT | `/api/accounts/{cuenta}/portfolio-holdings/{id}` | Registra o corrige venta con `closePrice`, `saleCommission` y `fecha`. Devuelve `saleCommission` y, al registrar o corregir la venta, `proceeds`. También edita `note` y `currentPrice` |
| PATCH | `/api/accounts/{cuenta}/portfolio-holdings/{id}` | Edita compra con `buyCommission` y los campos enviados de `ticker`, `company`, `shares`, `price`, `capital`, `fee`, `contributedAt`. Devuelve `capital` y `buyCommission` |
| POST | `/api/accounts/{cuenta}/portfolio-holdings/rename-portfolio` | Renombra una cartera (lotes, conceptos y legado): `{ "portfolio", "newName" }` |
| POST | `/api/accounts/{cuenta}/portfolio-holdings/close-position` | Cierra los lotes abiertos de un ticker con una `saleCommission` total opcional |
| POST | `/api/accounts/{cuenta}/portfolio-holdings/close-portfolio` | Cierra todos los lotes abiertos de una cartera con una `saleCommission` opcional en cada elemento de `prices` |
| GET | `/api/accounts/{cuenta}/portfolio-holdings/closed` | Lotes vendidos con `buyCommission`, `saleCommission`, `capital`, `proceeds`, `pnl` y `closedAt` |
| GET | `/api/accounts/{cuenta}/mensual-evolucion` | Series mensuales `meses`, `ingresos`, `gastosBrutos`, `devoluciones`, `gastos` (neto) y `balance`. La media del periodo, `mediaBalance`, vale `null` si hay un solo mes o faltan datos en todo el periodo. |
| GET | `/api/accounts/{cuenta}/carteras-ranking` | Ranking de conceptos `Inversión` (media/total) |
| GET | `/api/accounts/{cuenta}/gastos-ranking` | Ranking de conceptos `Gasto` (media/total) |
| GET | `/api/accounts/{cuenta}/gastos-evolucion` | Mensual `meses`, `gastosBrutos`, `devoluciones` y `gastos` (neto) en total y por `conceptos` con `subconceptos`; acepta `range` y `year` como los demás gráficos |
| GET | `/api/accounts/{cuenta}/expense-exports` | Carpeta local, primer mes en seguimiento, meses pendientes e historial por cuenta CASH |
| PUT | `/api/accounts/{cuenta}/expense-exports` | Guarda la ruta de destino con `{ "folder": "/ruta/absoluta" }` y devuelve el estado |
| POST | `/api/accounts/{cuenta}/expense-exports` | Escribe el par `MM-YY-NombreVisibleCuenta.pdf` / `detalle-NombreVisibleCuenta.csv` de `{ "month": "YYYY-MM" }` en la subcarpeta `MM-YY` de la carpeta configurada y devuelve el estado. Repetir un mes exportado devuelve su entrada de historial sin escribir otro archivo. Con `{ "month": "YYYY-MM", "regenerate": true }` crea un par nuevo conservando los anteriores; el historial incluye `version`, `path` y `csvPath` (nulo en exportaciones previas solo con PDF) en cada entrada |
| GET | `/api/accounts/{cuenta}/transferencias` | Recibido / enviado / neto + lista (`transfer_link_id`). **Sin sección UI** |
| GET | `/api/accounts/{cuenta}/carteras` | Holdings abiertas con ambas comisiones, carteras legado e historial agregado |
| POST | `/api/accounts/{cuenta}/portfolio-holdings/refresh-prices` | Refresca `current_price_usd` de holdings abiertas (yfinance) |
| GET | `/api/accounts/{cuenta}/apuestas` | Abiertas + historial cerrado |
| POST | `/api/movimiento/{cuenta}` | Añade un movimiento, devuelve el saldo y señala si es el primer gasto del concepto (`conceptoNuevo`) |
| PUT | `/api/movimiento/{cuenta}` | Recibe `idx` global y los campos a editar (`tipo`, `concepto`, `subconcepto`, `total`, `fecha`, `currency`). Los campos omitidos se conservan. `If-Match` comprueba la identidad de la fila. Fecha y subconcepto se sincronizan en ambas patas de las transferencias |
| DELETE | `/api/movimiento/{cuenta}` | Borra el último movimiento; si es una pata de transferencia, borra la otra |
| DELETE | `/api/movimiento/{cuenta}/{idx}` | Borra el movimiento seleccionado; si es una pata de transferencia, borra la otra |
| POST | `/api/transferencia` | Transferencia entre cuentas (`exchangeRate` si las divisas difieren) |


Para una cuenta mixta, envía `currency=EUR|USD` en las consultas de KPIs, series, rankings, presupuestos, transferencias, apuestas y carteras, incluidas las holdings cerradas y el refresco de precios. En altas de movimientos, presupuestos y holdings, y en los cierres por cartera o ticker, envía `"currency": "EUR"` o `"USD"` en el cuerpo. Los cierres de un lote por ID usan la divisa de ese lote. Renombrar una cartera cambia su nombre en ambas divisas.

El alta de cuenta acepta `"currency": "MIXED"` y, si `initialBalance` es distinto de cero, requiere `initialCurrency`. Al editar un movimiento, omitir `currency` conserva la actual. El `saldo` devuelto por la mutación corresponde a la moneda del movimiento. En las transferencias, `originCurrency` y `destinationCurrency` son obligatorios para sus respectivas patas mixtas. `saldo_origen` y `saldo_destino` corresponden a las monedas de cada pata.

---

## Notas de arquitectura

- **Hexagonal en la raíz**, no monorepo `backend/`.
- **Filtros:** PeriodSelector (solo KPIs) + RangeFilterBar (gráficos y listas) por vista. Rangos = meses de calendario. El buscador de movimientos es independiente.
- **KPIs de apuestas/carteras de sección son lifetime.** El rango solo recorta el historial cerrado (fecha de cierre `fr`).
- **`portfolio_holdings.current_price_usd`** se refresca a mano (yfinance). Puede fallar por ticker; un símbolo no cotizado puede colisionar con otro instrumento.
- **Tema por cuenta** (`accounts.theme`, seis paletas). Default por `kind`, editable en el panel de ajustes.
- **`run.sh`** abre el navegador por defecto y reconstruye `frontend/dist/` antes de arrancar.
- **Saldo chart:** con media móvil de 30 días, calculada en el cliente.
- **Transferencias:** `transfer_link_id` en ambas patas. Tipo de cambio consultable con yfinance, confirmado por el usuario.
- **Holdings:** alta desde la UI; venta con fecha; caja = Saldo − En carteras.
- **Migración de comisiones:** copia SQLite antes de actualizar y reconstruye el frontend con `npm run build` desde `frontend/`. Al abrir la base, `ensure_schema` añade las columnas `portfolio_holdings.buy_commission` y `sale_commission` que falten, con `DEFAULT 0`, en la misma transacción. Conserva `fee_usd`, los importes históricos, los movimientos y cualquier columna ajena como `closed_at`. Actualiza el panel y el listener de agentes sobre la misma base.
- **Fechas** en `%Y-%m-%d %H:%M:%S.%f` para ordenamiento estable con `mergesort`.
- **Plotly.js** vía npm (`plotly.js-dist-min`), no CDN.
- Panel y gestión de tokens en `127.0.0.1:8001`. Funnel apunta al listener de integración en `127.0.0.1:8002`, que sirve únicamente la API de agentes.

---

## Añadir una cuenta nueva

Usa la pestaña **+ Cuenta** (`POST /api/accounts`) para elegir nombre, tipo (CASH/INVESTMENT), divisa (EUR, USD o Mixta EUR/USD), saldo inicial y tema. `TIPOS_POR_KIND` deriva los tipos de movimiento de `kind`.

Si la cuenta nueva va a importar histórico desde un CSV externo: darla de alta primero desde la UI, después `uv run python scripts/migrate_csv_to_sqlite.py --db-path accounts.db` con el `<id-cuenta>.csv` correspondiente ya en la raíz del repo (el script solo trae movimientos a una cuenta ya existente, no crea cuentas).
