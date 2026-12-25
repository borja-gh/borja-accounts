import { useState, type ReactNode } from 'react';
import type { ConsolidatedKpiBreakdownRow, Delta, KpiPeriodFilter } from '../api/types';
import { PeriodSelector } from '../features/kpis/PeriodSelector';
import { useConsolidatedKpis } from '../features/kpis/useConsolidatedKpis';
import { money } from '../lib/format';

type Currency = 'EUR' | 'USD';

function Comparison({ label, delta, currency, inverse, average, title }: {
  label: string;
  delta: Delta | null;
  currency: string;
  inverse?: boolean;
  average?: number;
  title?: string;
}) {
  const diff = delta?.diff;
  const color = diff === undefined || diff === 0 ? 'neu' : (inverse ? diff < 0 : diff > 0) ? 'pos' : 'neg';
  return (
    <div className="header-consolidated-comparison" title={title}>
      <span>{label}{average !== undefined && <small>{money(average, currency)}</small>}</span>
      <span className={`kpi-delta ${color}`}>
        {diff === undefined ? 'Sin histórico'
          : `${diff === 0 ? '=' : diff > 0 ? '↑' : '↓'} ${diff > 0 ? '+' : ''}${money(diff, currency)}`}
      </span>
    </div>
  );
}

function deltaText(delta: Delta | undefined, currency: string, inverse = false) {
  if (!delta) return null;
  const color = delta.diff === 0 ? 'neu' : (inverse ? delta.diff < 0 : delta.diff > 0) ? 'pos' : 'neg';
  return (
    <span className={`kpi-delta ${color}`}>
      {delta.diff === 0 ? `= ${money(0, currency)}` : `${delta.diff > 0 ? '↑ +' : '↓ '}${money(delta.diff, currency)}`}
    </span>
  );
}

function Metric({ label, value, delta, averageDelta, average, historyTitle, currency, inverse, className, detail }: {
  label: string;
  value: number;
  delta: Delta;
  averageDelta: Delta | null;
  average?: number;
  historyTitle?: string;
  currency: string;
  inverse?: boolean;
  className?: string;
  detail?: ReactNode;
}) {
  return (
    <div className="header-consolidated-metric">
      <div className="header-consolidated-metric-head">
        <span className="header-consolidated-label">{label}</span>
        <span className={`header-consolidated-value ${className ?? ''}`}>{money(value, currency)}</span>
      </div>
      <div className="header-consolidated-comparisons">
        <Comparison label="Anterior" delta={delta} currency={currency} inverse={inverse} />
        <Comparison label="Media" delta={averageDelta} average={average} title={historyTitle} currency={currency} inverse={inverse} />
      </div>
      {detail && <div className="header-consolidated-detail">{detail}</div>}
    </div>
  );
}

function Reconciliation({ row, currency }: { row: ConsolidatedKpiBreakdownRow; currency: string }) {
  const c = row.conciliacion;
  const items: { label: string; amount: number; sign?: string }[] = [
    { label: 'Saldo inicial', amount: c.saldoInicial },
    { label: 'Balance del periodo', amount: row.balance, sign: '+' },
    { label: 'Transferencias entrantes', amount: c.transferenciasEntrantes, sign: '+' },
    { label: 'Transferencias salientes', amount: c.transferenciasSalientes, sign: '−' },
    { label: 'Otros (firmado)', amount: c.otros, sign: c.otros < 0 ? '−' : '+' },
  ];
  return (
    <div className="header-consolidated-reconciliation">
      <p className="header-consolidated-reconciliation-equation">
        Saldo inicial + Balance + Entradas − Salidas + Otros = Saldo final
      </p>
      <dl>
        {items.map((item) => (
          <div key={item.label}>
            <dt>{item.label}</dt>
            <dd>{item.sign ? `${item.sign} ` : ''}{money(Math.abs(item.amount), currency)}</dd>
          </div>
        ))}
        <div className="is-total">
          <dt>Saldo final</dt>
          <dd>{money(c.saldoFinal, currency)}</dd>
        </div>
      </dl>
      <p>Los movimientos de apertura se cuentan solo en el saldo inicial. Otros es la diferencia residual firmada que hace cuadrar la conciliación y no forma parte del balance.</p>
    </div>
  );
}

const TIPOS_CASH: { tipo: string; saldo: string; kpis: string }[] = [
  { tipo: 'Ingreso', saldo: 'Suma', kpis: 'Ingresos cash (sin transferencias entrantes)' },
  { tipo: 'Nómina', saldo: 'Suma', kpis: 'Ingresos cash' },
  { tipo: 'Gasto', saldo: 'Resta', kpis: 'Gasto bruto; reduce el gasto neto' },
  { tipo: 'Devolución', saldo: 'Suma', kpis: 'Devoluciones; resta del gasto bruto' },
  { tipo: 'Apuestas', saldo: 'Resta', kpis: 'No entra en ingresos, gastos ni balance' },
  { tipo: 'Apuestas_r', saldo: 'Suma', kpis: 'No entra en ingresos, gastos ni balance' },
  { tipo: 'Transferencia', saldo: 'Resta / suma según la pata', kpis: 'No entra en ingresos, gastos ni balance' },
  { tipo: 'Saldo Inicial', saldo: 'Suma', kpis: 'Solo saldo inicial en la conciliación' },
];

const TIPOS_INVESTMENT: { tipo: string; saldo: string; kpis: string }[] = [
  { tipo: 'Ingreso', saldo: 'Suma', kpis: 'Ingresos de la cuenta de inversión' },
  { tipo: 'Gasto', saldo: 'Resta', kpis: 'Gasto de la cuenta de inversión' },
  { tipo: 'Inversión', saldo: 'No mueve el saldo', kpis: 'Acumula capital invertido' },
  { tipo: 'Inversión_r', saldo: 'Mueve el neto', kpis: 'P&L realizado: retorno − invertido' },
  { tipo: 'Transferencia', saldo: 'Resta / suma según la pata', kpis: 'No entra en ingresos ni balance de flujo' },
];

export function HeaderConsolidatedKpis() {
  const [period, setPeriod] = useState<KpiPeriodFilter>({ type: 'mes' });
  const [currency, setCurrency] = useState<Currency>('EUR');
  const [openReconciliations, setOpenReconciliations] = useState<Set<string>>(() => new Set());
  const kpi = useConsolidatedKpis(period, currency);
  const average = kpi?.historicalAverage;
  const periodName = period.type === 'trimestre' ? 'trimestres' : period.type === 'año' ? 'años'
    : period.type === 'custom' ? 'bloques de igual duración' : 'meses';
  const historyTitle = average
    ? `Media de ${average.periods} ${periodName} (${average.fromYm} a ${average.toYm}). Incluye periodos vacíos y el primer periodo registrado sin prorrateo; excluye el periodo mostrado y los aún no terminados.`
    : 'No hay periodos históricos anteriores disponibles.';

  function toggleReconciliation(accountId: string) {
    setOpenReconciliations((current) => {
      const next = new Set(current);
      if (next.has(accountId)) next.delete(accountId);
      else next.add(accountId);
      return next;
    });
  }

  return (
    <div className="header-consolidated">
      <div className="header-consolidated-controls">
        <div className="settings-field">
          <span className="settings-field-label">Periodo</span>
          <PeriodSelector period={period} onChange={setPeriod} allowCustom />
        </div>
        <div className="settings-field">
          <span className="settings-field-label">Divisa</span>
          <div className="filter-bar settings-currency" role="group" aria-label="Divisa del consolidado">
            {(['EUR', 'USD'] as const).map((value) => (
              <button
                key={value}
                type="button"
                className={`fbtn ${currency === value ? 'active' : ''}`}
                aria-pressed={currency === value}
                onClick={() => setCurrency(value)}
              >
                {value}
              </button>
            ))}
          </div>
        </div>
      </div>
      {kpi ? (
        <>
          <p className="header-consolidated-formula">
            Balance = Ingresos cash + P&L realizado − (Gasto bruto − Devoluciones)
            {kpi.gastosBrutos !== undefined && kpi.devoluciones !== undefined && (
              <>
                {' '}= {money(kpi.ingresosCash, kpi.currency)} + {money(kpi.ingresosPnl, kpi.currency)}
                {' '}− ({money(kpi.gastosBrutos, kpi.currency)} − {money(kpi.devoluciones, kpi.currency)})
                {' '}= {money(kpi.balance, kpi.currency)}
              </>
            )}
          </p>
          <div className="header-consolidated-metrics">
            <Metric
              label="Ingresos"
              value={kpi.ingresos}
              delta={kpi.ingresosDelta}
              averageDelta={average?.ingresosDelta ?? null}
              average={average?.ingresos}
              historyTitle={historyTitle}
              currency={kpi.currency}
              className="pos"
              detail={
                <>
                  <div className="header-consolidated-detail-row">
                    <span>Ingresos cash</span>
                    <span>{money(kpi.ingresosCash, kpi.currency)}</span>
                    {deltaText(kpi.ingresosCashDelta, kpi.currency)}
                  </div>
                  <div className="header-consolidated-detail-row">
                    <span>P&L realizado</span>
                    <span>{money(kpi.ingresosPnl, kpi.currency)}</span>
                    {deltaText(kpi.ingresosPnlDelta, kpi.currency)}
                  </div>
                </>
              }
            />
            <Metric
              label="Gastos"
              value={kpi.gastos}
              delta={kpi.gastosDelta}
              averageDelta={average?.gastosDelta ?? null}
              average={average?.gastos}
              historyTitle={historyTitle}
              currency={kpi.currency}
              inverse
              className="neg"
              detail={kpi.gastosBrutos !== undefined && kpi.devoluciones !== undefined ? (
                <>
                  <div className="header-consolidated-detail-row">
                    <span>Gasto bruto</span>
                    <span>{money(kpi.gastosBrutos, kpi.currency)}</span>
                    {deltaText(kpi.gastosBrutosDelta, kpi.currency, true)}
                  </div>
                  <div className="header-consolidated-detail-row">
                    <span>Devoluciones</span>
                    <span>{money(kpi.devoluciones, kpi.currency)}</span>
                    {deltaText(kpi.devolucionesDelta, kpi.currency)}
                  </div>
                  <p className="header-consolidated-detail-formula">
                    {money(kpi.gastosBrutos, kpi.currency)} − {money(kpi.devoluciones, kpi.currency)}
                    {' '}= Gasto neto {money(kpi.gastos, kpi.currency)}
                  </p>
                </>
              ) : undefined}
            />
            <Metric
              label="Balance"
              value={kpi.balance}
              delta={kpi.balanceDelta}
              averageDelta={average?.balanceDelta ?? null}
              average={average?.balance}
              historyTitle={historyTitle}
              currency={kpi.currency}
              className={kpi.balance >= 0 ? 'pos' : 'neg'}
            />
          </div>
          {kpi.desglose && kpi.desglose.length > 0 && (
            <div className="header-consolidated-breakdown">
              <h4>Desglose por cuenta y moneda</h4>
              <p>Importes por fila en moneda nativa; el balance convertido usa el tipo indicado como multiplicador a la divisa del consolidado.</p>
              <div className="header-consolidated-breakdown-scroll">
                <table>
                  <caption className="sr-only">Desglose de KPIs por cuenta en moneda nativa y balance convertido</caption>
                  <thead>
                    <tr>
                      <th scope="col">Cuenta</th>
                      <th scope="col">Moneda</th>
                      <th scope="col">{`Tipo → ${kpi.currency}`}</th>
                      <th scope="col">Ingresos cash</th>
                      <th scope="col">P&L</th>
                      <th scope="col">Gasto bruto</th>
                      <th scope="col">Devoluciones</th>
                      <th scope="col">Gasto neto</th>
                      <th scope="col">Balance</th>
                      <th scope="col">Balance convertido</th>
                      <th scope="col">Conciliación</th>
                    </tr>
                  </thead>
                  <tbody>
                    {kpi.desglose.map((row) => {
                      const open = openReconciliations.has(row.accountId);
                      return (
                        <tr key={row.accountId}>
                          <th scope="row">
                            {row.name}
                            <small>{row.kind}</small>
                          </th>
                          <td>{row.currency}</td>
                          <td>{row.rate.toLocaleString('es-ES', { minimumFractionDigits: 4, maximumFractionDigits: 4 })}</td>
                          <td>{money(row.ingresosCash, row.currency)}</td>
                          <td>{money(row.ingresosPnl, row.currency)}</td>
                          <td>{money(row.gastosBrutos, row.currency)}</td>
                          <td>{money(row.devoluciones, row.currency)}</td>
                          <td>{money(row.gastos, row.currency)}</td>
                          <td>{money(row.balance, row.currency)}</td>
                          <td>{money(row.balanceConvertido, kpi.currency)}</td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-ghost btn-compact"
                              aria-expanded={open}
                              aria-controls={`conciliacion-${row.accountId}`}
                              onClick={() => toggleReconciliation(row.accountId)}
                            >
                              {open ? 'Ocultar' : 'Ver'} conciliación
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {kpi.desglose.filter((row) => openReconciliations.has(row.accountId)).map((row) => (
                <div key={row.accountId} id={`conciliacion-${row.accountId}`} className="header-consolidated-reconciliation-wrap">
                  <h5>{row.name} · conciliación de saldo ({row.currency})</h5>
                  <Reconciliation row={row} currency={row.currency} />
                </div>
              ))}
            </div>
          )}
        </>
      ) : (
        <span className="header-consolidated-empty">—</span>
      )}
      <div className="header-consolidated-tipos">
        <h4>Tipos de movimiento</h4>
        <div className="header-consolidated-tipos-grid">
          <div>
            <h5>CASH</h5>
            <table>
              <caption className="sr-only">Efecto de los tipos CASH sobre saldo y KPIs</caption>
              <thead><tr><th scope="col">Tipo</th><th scope="col">Saldo</th><th scope="col">Balance y KPIs</th></tr></thead>
              <tbody>
                {TIPOS_CASH.map((row) => (
                  <tr key={row.tipo}><th scope="row">{row.tipo}</th><td>{row.saldo}</td><td>{row.kpis}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <div>
            <h5>INVESTMENT</h5>
            <table>
              <caption className="sr-only">Efecto de los tipos INVESTMENT sobre saldo y KPIs</caption>
              <thead><tr><th scope="col">Tipo</th><th scope="col">Saldo</th><th scope="col">Balance y KPIs</th></tr></thead>
              <tbody>
                {TIPOS_INVESTMENT.map((row) => (
                  <tr key={row.tipo}><th scope="row">{row.tipo}</th><td>{row.saldo}</td><td>{row.kpis}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
