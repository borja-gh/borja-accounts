import { useState, type ReactNode } from 'react';
import type { ConsolidatedKpiBreakdownRow, Delta, KpiPeriodFilter } from '../api/types';
import { PeriodSelector } from '../features/kpis/PeriodSelector';
import { useConsolidatedKpis } from '../features/kpis/useConsolidatedKpis';
import { money } from '../lib/format';
import { Tooltip } from './Tooltip';
import { displayTipo } from '../domain/tipos';

type Currency = 'EUR' | 'USD';

function signedMoney(value: number, currency: string) {
  if (value < 0) return `− ${money(Math.abs(value), currency)}`;
  if (value > 0) return `+ ${money(value, currency)}`;
  return money(0, currency);
}

function Comparison({ label, delta, currency, inverse, average, info }: {
  label: string;
  delta: Delta | null;
  currency: string;
  inverse?: boolean;
  average?: number;
  info?: ReactNode;
}) {
  const diff = delta?.diff;
  const color = diff === undefined || diff === 0 ? 'neu' : (inverse ? diff < 0 : diff > 0) ? 'pos' : 'neg';
  return (
    <div className="header-consolidated-comparison">
      <span>{label}{average !== undefined && <small>{money(average, currency)}</small>}</span>
      {info}
      <span className={`kpi-delta ${color}`}>
        {diff === undefined ? 'Sin histórico'
          : `${diff === 0 ? '=' : diff > 0 ? '↑' : '↓'} ${diff > 0 ? '+' : ''}${money(diff, currency)}`}
      </span>
    </div>
  );
}

function Metric({ label, value, delta, averageDelta, average, historyInfo, currency, inverse, className, tooltipLabel, tooltipContent }: {
  label: string;
  value: number;
  delta: Delta;
  averageDelta: Delta | null;
  average?: number;
  historyInfo: ReactNode;
  currency: string;
  inverse?: boolean;
  className?: string;
  tooltipLabel?: string;
  tooltipContent?: ReactNode;
}) {
  return (
    <div className="header-consolidated-metric">
      <div className="header-consolidated-metric-head">
        <span className="header-consolidated-label">{label}</span>
        {tooltipLabel && tooltipContent && (
          <Tooltip label={tooltipLabel} content={tooltipContent} />
        )}
        <span className={`header-consolidated-value ${className ?? ''}`}>{money(value, currency)}</span>
      </div>
      <div className="header-consolidated-comparisons">
        <Comparison label="Anterior" delta={delta} currency={currency} inverse={inverse} />
        <Comparison label="Media" delta={averageDelta} average={average} info={historyInfo} currency={currency} inverse={inverse} />
      </div>
    </div>
  );
}

function FlowMetric({ label, value, delta, currency, inverse, className }: {
  label: string;
  value: number;
  delta?: Delta;
  currency: string;
  inverse?: boolean;
  className?: string;
}) {
  return (
    <div className="header-consolidated-metric header-consolidated-flow">
      <div className="header-consolidated-metric-head">
        <span className="header-consolidated-label">{label}</span>
        <span className={`header-consolidated-value ${className ?? ''}`}>{money(value, currency)}</span>
      </div>
      <Comparison label="Anterior" delta={delta ?? null} currency={currency} inverse={inverse} />
    </div>
  );
}

function Reconciliation({ row }: { row: ConsolidatedKpiBreakdownRow }) {
  const c = row.conciliacion;
  const items: { label: string; display: string }[] = [
    { label: 'Saldo inicial', display: signedMoney(c.saldoInicial, row.currency) },
    { label: 'Balance del periodo', display: signedMoney(row.balance, row.currency) },
    { label: 'Transferencias entrantes', display: `+ ${money(c.transferenciasEntrantes, row.currency)}` },
    { label: 'Transferencias salientes', display: `− ${money(c.transferenciasSalientes, row.currency)}` },
    { label: 'Otros (firmado)', display: signedMoney(c.otros, row.currency) },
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
            <dd>{item.display}</dd>
          </div>
        ))}
        <div className="is-total">
          <dt>Saldo final</dt>
          <dd>{c.saldoFinal < 0 ? `− ${money(Math.abs(c.saldoFinal), row.currency)}` : money(c.saldoFinal, row.currency)}</dd>
        </div>
      </dl>
      <p>Los movimientos de apertura fuera del periodo quedan en el saldo inicial; una apertura dentro del periodo se recoge en Otros, una sola vez. Otros es la diferencia residual firmada que hace cuadrar la conciliación y no forma parte del balance.</p>
    </div>
  );
}

const TIPOS_CASH: { tipo: string; saldo: string; kpis: string }[] = [
  { tipo: 'Ingreso', saldo: 'Suma', kpis: 'Ingresos cash (sin transferencias entrantes)' },
  { tipo: 'Nómina', saldo: 'Suma', kpis: 'Ingresos cash' },
  { tipo: 'Gasto', saldo: 'Resta', kpis: 'Gasto bruto; una salida a una cuenta no registrada cuenta como gasto' },
  { tipo: 'Devolución', saldo: 'Suma', kpis: 'Reduce el gasto neto sin alterar el gasto bruto' },
  { tipo: displayTipo('Apuestas'), saldo: 'Resta', kpis: 'No entra en ingresos, gastos ni balance' },
  { tipo: displayTipo('Apuestas_r'), saldo: 'Suma', kpis: 'No entra en ingresos, gastos ni balance' },
  { tipo: 'Transferencia saliente', saldo: 'Resta', kpis: 'Neutro: no entra en ingresos, gastos ni balance' },
  { tipo: 'Transferencia entrante', saldo: 'Suma', kpis: 'Neutro: no entra en ingresos, gastos ni balance' },
  { tipo: 'Saldo Inicial', saldo: 'Suma', kpis: 'Saldo inicial en la conciliación (apertura dentro del periodo: Otros)' },
];

const TIPOS_INVESTMENT: { tipo: string; saldo: string; kpis: string }[] = [
  { tipo: 'Ingreso', saldo: 'Suma', kpis: 'Ingresos de la cuenta de inversión' },
  { tipo: 'Gasto', saldo: 'Resta', kpis: 'Gasto de la cuenta de inversión' },
  { tipo: displayTipo('Inversión'), saldo: 'No mueve el saldo', kpis: 'No computa en el consolidado; solo el P&L realizado de la liquidación' },
  { tipo: displayTipo('Inversión_r'), saldo: 'Mueve el neto', kpis: 'P&L realizado: único efecto de la inversión en el consolidado' },
  { tipo: 'Transferencia saliente', saldo: 'Resta', kpis: 'Neutro: no entra en ingresos ni balance de flujo' },
  { tipo: 'Transferencia entrante', saldo: 'Suma', kpis: 'Neutro: no entra en ingresos ni balance de flujo' },
];

const breakdownKey = (row: ConsolidatedKpiBreakdownRow) => `${row.accountId}:${row.currency}`;

export function HeaderConsolidatedKpis() {
  const [period, setPeriod] = useState<KpiPeriodFilter>({ type: 'mes' });
  const [currency, setCurrency] = useState<Currency>('EUR');
  const [openReconciliations, setOpenReconciliations] = useState<Set<string>>(() => new Set());
  const [tiposOpen, setTiposOpen] = useState(false);
  const kpi = useConsolidatedKpis(period, currency);
  const average = kpi?.historicalAverage;
  const periodName = period.type === 'trimestre' ? 'trimestres' : period.type === 'año' ? 'años'
    : period.type === 'custom' ? 'bloques de igual duración' : 'meses';
  const historyInfo = (
    <Tooltip
      label="Ventana de la media histórica"
      content={average
        ? `Media de ${average.periods} ${periodName} completos (${average.fromYm} a ${average.toYm}). Se excluyen el periodo mostrado y el primer periodo registrado si está incompleto; los periodos completos sin movimientos cuentan como cero. Misma magnitud y mismo tipo de cambio que el periodo mostrado.`
        : 'No hay periodos históricos anteriores disponibles.'}
    />
  );

  function toggleReconciliation(key: string) {
    setOpenReconciliations((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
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
          <div className="header-consolidated-metrics">
            <Metric
              label="Ingresos"
              value={kpi.ingresos}
              delta={kpi.ingresosDelta}
              averageDelta={average?.ingresosDelta ?? null}
              average={average?.ingresos}
              historyInfo={historyInfo}
              currency={kpi.currency}
              className="pos"
              tooltipLabel="Componentes de ingresos"
              tooltipContent={
                <>
                  Ingresos cash {money(kpi.ingresosCash, kpi.currency)} + P&L realizado {money(kpi.ingresosPnl, kpi.currency)} = Ingresos {money(kpi.ingresos, kpi.currency)}
                </>
              }
            />
            <Metric
              label="Gastos netos"
              value={kpi.gastos}
              delta={kpi.gastosDelta}
              averageDelta={average?.gastosDelta ?? null}
              average={average?.gastos}
              historyInfo={historyInfo}
              currency={kpi.currency}
              inverse
              className="neg"
              tooltipLabel="Componentes de gastos netos"
              tooltipContent={kpi.gastosBrutos !== undefined && kpi.devoluciones !== undefined ? (
                <>Gasto bruto {money(kpi.gastosBrutos, kpi.currency)} − Devoluciones {money(kpi.devoluciones, kpi.currency)} = Gasto neto {money(kpi.gastos, kpi.currency)}</>
              ) : undefined}
            />
            <Metric
              label="Balance"
              value={kpi.balance}
              delta={kpi.balanceDelta}
              averageDelta={average?.balanceDelta ?? null}
              average={average?.balance}
              historyInfo={historyInfo}
              currency={kpi.currency}
              className={kpi.balance >= 0 ? 'pos' : 'neg'}
              tooltipLabel="Componentes del balance"
              tooltipContent={
                <>Ingresos {money(kpi.ingresos, kpi.currency)} − Gasto neto {money(kpi.gastos, kpi.currency)} = Balance {money(kpi.balance, kpi.currency)}</>
              }
            />
          </div>
          <div className="header-consolidated-flows">
            <h4>Desglose de flujos</h4>
            <p>Cada comparativa compara la misma magnitud con el periodo anterior.</p>
            <div className="header-consolidated-metrics header-consolidated-flows-grid">
              <FlowMetric label="Ingresos ordinarios" value={kpi.ingresosCash} delta={kpi.ingresosCashDelta} currency={kpi.currency} className="pos" />
              <FlowMetric label="P&L realizado" value={kpi.ingresosPnl} delta={kpi.ingresosPnlDelta} currency={kpi.currency} className="pos" />
              {kpi.gastosBrutos !== undefined && (
                <FlowMetric label="Gasto bruto" value={kpi.gastosBrutos} delta={kpi.gastosBrutosDelta} currency={kpi.currency} inverse className="neg" />
              )}
              {kpi.devoluciones !== undefined && (
                <FlowMetric label="Devoluciones" value={kpi.devoluciones} delta={kpi.devolucionesDelta} currency={kpi.currency} className="pos" />
              )}
            </div>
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
                      const key = breakdownKey(row);
                      const open = openReconciliations.has(key);
                      return (
                        <tr key={key}>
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
                              aria-label={`${open ? 'Ocultar' : 'Ver'} conciliación de ${row.name} en ${row.currency}`}
                              aria-expanded={open}
                              aria-controls={`conciliacion-${key}`}
                              onClick={() => toggleReconciliation(key)}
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
              {kpi.desglose.filter((row) => openReconciliations.has(breakdownKey(row))).map((row) => (
                <div key={breakdownKey(row)} id={`conciliacion-${breakdownKey(row)}`} className="header-consolidated-reconciliation-wrap">
                  <h5>{row.name} · conciliación de saldo ({row.currency})</h5>
                  <Reconciliation row={row} />
                </div>
              ))}
            </div>
          )}
        </>
      ) : (
        <span className="header-consolidated-empty">—</span>
      )}
      <div className="header-consolidated-tipos">
        <button
          type="button"
          className="header-consolidated-tipos-toggle"
          aria-expanded={tiposOpen}
          aria-controls="header-consolidated-tipos-content"
          onClick={() => setTiposOpen((value) => !value)}
        >
          <h4>Tipos de movimiento</h4>
          <span aria-hidden="true">{tiposOpen ? '−' : '+'}</span>
        </button>
        {tiposOpen && (
          <div id="header-consolidated-tipos-content" className="header-consolidated-tipos-grid">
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
        )}
      </div>
    </div>
  );
}
