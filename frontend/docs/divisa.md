# Divisa de cuenta (UI)

## Conversión y reversión en Ajustes

La pestaña **Cuenta** de Ajustes consulta `GET /api/accounts/{cuenta}/currency-options`
(solo local, nunca expuesto a agentes) para previsualizar cualquier cambio antes de
confirmarlo. La previsualización muestra, por divisa, saldo, número de movimientos y
número de lotes, y el aviso de que la moneda de los apuntes no cambia: los importes
existentes conservan su divisa y solo se habilita (o se retira) la segunda divisa.
La confirmación envía `PUT /api/accounts/{cuenta}` con `{ currency: "EUR" | "USD" | "MIXED" }`
y el backend revalida atómicamente. Si `blockedReason` viene informado, se muestra como
motivo de bloqueo y la confirmación queda deshabilitada. Para una cuenta mixta,
`revertTo` indica la única divisa a la que puede revertirse; sin `revertTo`, la reversión
no se ofrece y se muestra el motivo cuando existe.

## Saldos mixtos

En cuentas mixtas, la pestaña Cuenta muestra simultáneamente los saldos nativos EUR y
USD. En cuentas de inversión mixtas, además, la caja y «En carteras» de cada divisa,
consultados con `GET /api/accounts/{cuenta}/investment-kpis?period=mes&currency=EUR|USD`.

## Cambiar de divisa dentro de una cuenta

El selector de divisa de una cuenta mixta muestra ambos saldos nativos y un botón
**Cambiar divisa** que abre la transferencia con origen y destino en la misma cuenta y
divisas opuestas. El modal muestra el importe de destino con el tipo introducido o
consultado. Al pulsar **Transferir** se confirma ese tipo. Cambiar el par de divisas
descarta la cotización anterior. Una respuesta pendiente conserva el tipo que el usuario
haya introducido mientras esperaba. Las transferencias entre cuentas distintas se
inician desde la cabecera.
