# Notas de release

## 0.3.0

- Cuentas de ahorro e inversión en EUR, USD o ambas monedas. El historial conjunto muestra la divisa de cada apunte. Los saldos y las posiciones conservan su moneda nativa.
- La conversión de una cuenta fija a mixta conserva el histórico. Solo se puede volver a la moneda de origen cuando consta cuál era y la segunda moneda nunca se ha utilizado.
- Las comisiones de compra y venta se incluyen en el coste y el cobro neto de los lotes.
- Los gastos de ahorro incluyen las transferencias salientes sin contraparte registrada. Las devoluciones reducen el gasto de su propio periodo y pueden dejarlo en negativo. Las transferencias enlazadas son neutras para el resultado.
- Reclasificación de movimientos y totales por concepto con detalle opcional. Ajustes permite conciliar cada cuenta y moneda con los saldos de apertura y cierre.
- El informe mensual de ahorro incluye ingresos, devoluciones, balance, gráficos y desglose por concepto y subconcepto. Al regenerarlo se conserva cada versión anterior.

Antes de actualizar, guarda una copia de la base con la aplicación detenida. El primer arranque migra SQLite. Para volver a una versión anterior, recupera su copia de la base.

## 0.2.0

Versión local de borja-accounts para macOS y Linux. Pule el análisis de gastos, corrige una carrera en los filtros de rango y unifica la versión declarada en 0.2.0. No modifica el esquema de la base.

### Gastos e indicadores

- El desglose de gastos lista solo los subconceptos con actividad en el rango, ordenados por magnitud; las filas en cero desaparecen.
- En la comparativa mensual, sin gasto histórico previo al mes seleccionado, «Media histórica» muestra «—» en vez de una media mensual falsa de 0.00 con diferencia completa.
- Las píldoras de comparación de subconcepto usan semántica direccional (verde al bajar, rojo al subir) con código propio —píldora contorno y flechas ▲/▼—, distinguibles de las píldoras llenas con +/− del concepto.
- El panel de gastos añade agregado **Mes|Año**: la vista anual reutiliza la misma estructura (barras, desviación, desglose, columnas) con unidades por año, y su barra de rango propia (**Histórico**, **Este año**, **Año anterior**, **Elegir año**) es independiente de la del lado mensual.

### Estabilidad y versionado

- Los reportes de rango descartan respuestas fuera de orden: cambiar de rango o mes rápidamente ya no deja datos obsoletos pintados junto a la selección nueva.
- La versión queda unificada en 0.2.0 en `pyproject.toml`, los lockfiles y el frontend; antes declaraban tres versiones distintas.
- El README queda alineado con el comportamiento actual (media móvil de 30 días en los gráficos de saldo, «Mes anterior», ranking sin tope de conceptos, desglose solo con actividad, agregado Mes|Año). Las deudas conocidas restantes (divisa USD en gráficos CASH, coste de análisis del frontend) quedan registradas en el backlog.

### Actualización y datos

La actualización no modifica el esquema de la base. Haz una copia antes de actualizar y arranca indicando su ruta con `BORJA_ACCOUNTS_DB`.

### Estado de distribución

La CI verifica instalación, pruebas, build, arranque HTTP, reinicio y recuperación en Ubuntu 24.04 x86_64 y macOS 15 arm64, sin escritorio. La validación visual de un escritorio Linux y de otros navegadores no está incluida.

La distribución es el archivo de fuentes `borja-accounts-0.2.0.tar.gz`, acompañado de `SHA256SUMS`. Contiene el código de la versión sin historial Git, datos locales ni configuración OpenRig. Requiere `uv` y Node.js 24.15 o posterior dentro de la serie 24; el launcher instala Python 3.13.

## 0.1.0-beta.5

Beta local de borja-accounts para macOS y Linux. Retira la recurrencia por concepto, reordena el análisis de gastos y unifica el lenguaje visual de la interfaz. No modifica el esquema de la base.

### Gastos e indicadores

- La recurrencia por concepto se retira del producto: las medias dividen entre los meses de calendario de la ventana (rango fijo: meses del rango; `Todo`: desde el primer movimiento de la cuenta hasta el mes de referencia), incluyendo meses sin movimientos. La columna `recurrente` de bases existentes queda inerte.
- El ranking muestra todos los conceptos y el desglose completo de subconceptos por concepto, ordenado por magnitud; los subconceptos sin movimiento en un rango estrecho se muestran en cero.
- Al ver un mes concreto (Este mes, Mes anterior o Elegir mes) se ocultan los conceptos y subconceptos con valor cero en ese mes.
- Las píldoras de comparativa a nivel de subconcepto usan un tinte neutro del acento; el rojo y el verde quedan reservados para la comparativa a nivel de concepto.
- El filtro de la sección de gastos ofrece por defecto Histórico, Este mes, Mes anterior y Elegir mes.

### Interfaz

- Panel de ajustes en cajón lateral (engranaje del header) con secciones de carga perezosa: Cuenta (tema y vista), KPIs generales y Agentes.
- Lenguaje visual unificado: tintes derivados del acento de la cuenta con hairlines, activo en píldora llena, controles segmentados, entradas blancas con borde claro y bandas de grupo con presencia sobre la tarjeta.
- Correcciones de jerarquía y densidad: cabeceras de columnas y filas distinguibles, tablas con scroll enfocable en viewports estrechos, formularios y modales con alturas y espaciados consistentes.

### Actualización y datos

La actualización no modifica el esquema de la base. Haz una copia antes de actualizar y arranca indicando su ruta con `BORJA_ACCOUNTS_DB`.

## 0.1.0-beta.4

Beta local de borja-accounts para macOS y Linux. Añade las tablas de tokens, permisos y versiones de movimientos de agentes; se crean automáticamente al arrancar y la actualización no requiere migración manual.

### Agentes

- API de integración en `/api/v1` con tokens propios: cada token lleva nombre, caducidad y permisos por cuenta (`movements:read`, `movements:create`, `movements:update`, `balances:read`, `expenses:read`). Las lecturas incluyen movimientos, conceptos y subconceptos por tipo, saldos y gasto neto por concepto; las escrituras se ejecutan directamente y quedan auditadas con versionado local.
- Panel **Acceso para agentes** en la aplicación local: emisión y revocación de tokens, concesión de permisos por cuenta y enlaces de conexión, documentación y OpenAPI.
- Publicación opcional de la API con Tailscale Funnel durante la ejecución del launcher: solo el listener de integración se publica, con verificación HTTPS previa y retirada del túnel al parar la aplicación, incluso si se cierra la terminal.
- El asistente SQL embebido se ha retirado; las tablas `assistant_*` de bases existentes se conservan inactivas.

### Gastos e indicadores

- Vistas mensuales de gastos por cuenta y comparaciones consolidadas entre cuentas.
- Los indicadores consolidados se comparan contra las medias históricas; el ranking de conceptos de gastos incluye selector de mes y el mes anterior.

### Actualización y datos

Haz una copia de la base antes de actualizar y arranca indicando su ruta con `BORJA_ACCOUNTS_DB`. Las tablas nuevas (`agent_tokens`, `agent_grants`, `agent_movement_versions`) se crean al arrancar; cuentas, movimientos y preferencias de vista se conservan.

### Estado de distribución

La CI verifica instalación, pruebas, build, arranque HTTP, reinicio y recuperación en Ubuntu 24.04 x86_64 y macOS 15 arm64, sin escritorio. La validación visual de un escritorio Linux y de otros navegadores no está incluida.

La distribución es el archivo de fuentes `borja-accounts-0.1.0-beta.4.tar.gz`, acompañado de `SHA256SUMS`. Contiene el código de la versión sin historial Git, datos locales ni configuración OpenRig. Requiere `uv` y Node.js 24.15 o posterior dentro de la serie 24; el launcher instala Python 3.13.

## 0.1.0-beta.3

Beta local de borja-accounts para macOS y Linux. No añade tablas ni columnas: la actualización no requiere migración.

### Carteras

- Edición de cada lote: ticker, empresa, títulos, precio medio, invertido, comisión y fecha de compra. Títulos, precio medio e invertido se derivan entre sí: al cambiar títulos o invertido se recalcula el precio medio; al cambiar el precio medio, el invertido. En lotes cerrados solo se editan ticker, empresa y comisión.
- Renombrado de cartera con todos sus lotes, abiertos y cerrados, y su historial.
- Las filas del historial de carteras se despliegan para ver los lotes vendidos, con la acción de renombrar.

### Indicadores

- Cabecera con ingresos, gastos y balance entre todas las cuentas, con periodos mensual, trimestral, anual y personalizado, y selección de divisa. Los ingresos suman el resultado realizado de las carteras de inversión y los ingresos de las cuentas cash. Los gastos solo cuentan las cuentas cash.
- Los periodos trimestrales usan el trimestre natural (ene–mar, abr–jun, jul–sep, oct–dic), tanto en cuentas cash como en inversión.

### API

- `PATCH /api/accounts/{cuenta}/portfolio-holdings/{id}`: edición de características de un lote.
- `POST /api/accounts/{cuenta}/portfolio-holdings/rename-portfolio`: renombrado de cartera.
- `GET /api/accounts/{cuenta}/portfolio-holdings/closed`: lotes vendidos.
- `GET /api/kpis/consolidated`: indicadores entre cuentas.

### Actualización y datos

La actualización no cambia el esquema. Haz una copia de la base antes de actualizar y arranca indicando su ruta con `BORJA_ACCOUNTS_DB`.

### Estado de distribución

La CI verifica instalación, pruebas, build, arranque HTTP, reinicio y recuperación en Ubuntu 24.04 x86_64 y macOS 15 arm64, sin escritorio. La validación visual de un escritorio Linux y de otros navegadores no está incluida.

La distribución es el archivo de fuentes `borja-accounts-0.1.0-beta.3.tar.gz`, acompañado de `SHA256SUMS`. Contiene el código de la versión sin historial Git, datos locales ni configuración OpenRig. Requiere `uv` y Node.js 24.15 o posterior dentro de la serie 24; el launcher instala Python 3.13.

Las referencias y cachés de pull requests de GitHub requieren una purga independiente gestionada por GitHub Support; la comprobación de ramas y tags no acredita esa eliminación del servidor.

## 0.1.0-beta.2

Beta local de borja-accounts para macOS y Linux. La aplicación almacena las cuentas y movimientos localmente en SQLite, y permite crear una cuenta CASH o INVESTMENT desde la interfaz antes de registrar su primer movimiento. La importación de CSV es opcional.

La beta se instala desde el código fuente y se ejecuta en `127.0.0.1:8001`. El asistente financiero es opcional: su configuración permite indicar el proyecto de Google Cloud, elegir activación predeterminada, desactivación o pregunta en cada arranque, y activar o desactivar la sesión sin reiniciar. Las preferencias se guardan en SQLite; las credenciales se gestionan mediante Google ADC. Un fallo de credenciales mantiene disponible el producto básico y muestra instrucciones para configurarlas.

Cuando se utiliza el asistente, la pregunta, el alcance seleccionado, el esquema disponible y los resultados acotados de cada consulta se envían a Vertex AI; no se envía la base de datos completa. El modelo es `gemini-3.8-flash`.

### Interfaz

- Recurrencia de gastos con un control de apertura accesible y estados de foco y expansión.
- Filtros de movimientos con etiquetas y distribución adaptable, también al aparecer el subconcepto.
- Acciones de movimientos alineadas y desplazamiento horizontal contenido en la tabla.
- Capital por cartera en un barplot de carteras abiertas: longitud y escala de calor según el importe, con los tonos del tema de la cuenta.
- Alta y duplicado de movimientos en inversión configurables desde Personalizar vista; el panel de total por tipo y concepto se limita a cuentas de ahorro.

### Actualización y datos

La actualización conserva el esquema financiero y añade una tabla de preferencias del asistente. Haz una copia de la base antes de actualizar y arranca indicando su ruta con `BORJA_ACCOUNTS_DB`. Las vistas personalizadas conservan su selección; Añadir movimiento se puede activar desde Personalizar vista en inversión. El golden master financiero se mantiene sin cambios.

### Estado de distribución

La CI verifica instalación, pruebas, build, arranque HTTP, reinicio y recuperación en Ubuntu 24.04 x86_64 y macOS 15 arm64, sin escritorio. La validación visual de un escritorio Linux y de otros navegadores no está incluida.

La distribución es el archivo de fuentes `borja-accounts-0.1.0-beta.2.tar.gz`, acompañado de `SHA256SUMS`. Contiene el código de la versión sin historial Git, datos locales ni configuración OpenRig. Requiere `uv` y Node.js 24.15 o posterior dentro de la serie 24; el launcher instala Python 3.13.

El paquete no incluye historial Git. La verificación del repositorio inspecciona los objetos alcanzables, incluidos archivos borrados y mensajes de commits y tags, para detectar material privado y secretos de alta señal. Usa el archivo de la release para instalar la beta.

Las referencias y cachés de pull requests de GitHub requieren una purga independiente gestionada por GitHub Support; la comprobación de ramas y tags no acredita esa eliminación del servidor.
