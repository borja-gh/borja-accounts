import { useState } from 'react';
import type { AccountKpis, KpiPeriod, KpiPeriodFilter } from '../../api/types';
import { money } from '../../lib/format';
import { kpiLabel } from './kpiLabel';
import { KpiDelta } from './KpiDelta';

interface Props {
  kpi: AccountKpis;
  period: KpiPeriod | KpiPeriodFilter;
  currency: string;
}

export function KpiCards({ kpi, period, currency }: Props) {
  const [detailOpen, setDetailOpen] = useState(false);
  const lbl = kpiLabel(period);
  const entradasValue = kpi.entradas ?? kpi.ingresos;
  const entradasDelta = kpi.entradasDelta ?? kpi.ingresosDelta;
  const gastosValue = kpi.gastosBrutos ?? kpi.gastos;
  const gastosDelta = kpi.gastosBrutosDelta ?? kpi.gastosDelta;
  return (
    <>
      <div className="kpi">
        <div className="kpi-label">Saldo actual</div>
        <div className="kpi-value">{money(kpi.saldo, currency)}</div>
      </div>
      <div className="kpi">
        <div className="kpi-label">{`Ingresos y devoluciones · ${lbl}`}</div>
        <div className="kpi-value pos">{money(entradasValue, currency)}</div>
        <KpiDelta delta={entradasDelta} currency={currency} />
        <button
          type="button"
          className="btn btn-ghost btn-compact kpi-expand-toggle"
          aria-expanded={detailOpen}
          aria-controls="kpi-ingresos-detalle"
          onClick={() => setDetailOpen((value) => !value)}
        >
          {detailOpen ? 'Ocultar desglose' : 'Ver desglose'}
        </button>
        <div className={`kpi-expandable ${detailOpen ? 'is-open' : ''}`}>
          <div>
            <div className="kpi-subdetail" id="kpi-ingresos-detalle">
              <div className="kpi-subdetail-row">
                <span>Ingresos</span>
                <strong>{money(kpi.ingresos, currency)}</strong>
              </div>
              <KpiDelta delta={kpi.ingresosDelta} currency={currency} />
              {kpi.devoluciones !== undefined && (
                <>
                  <div className="kpi-subdetail-row">
                    <span>Devoluciones</span>
                    <strong>{money(kpi.devoluciones, currency)}</strong>
                  </div>
                  {kpi.devolucionesDelta && (
                    <KpiDelta delta={kpi.devolucionesDelta} currency={currency} />
                  )}
                </>
              )}
              {kpi.entradas !== undefined && kpi.devoluciones !== undefined && (
                <p className="kpi-subdetail-formula">
                  Ingresos + Devoluciones = Entradas
                </p>
              )}
            </div>
          </div>
        </div>
      </div>
      <div className="kpi">
        <div className="kpi-label">{`Gastos (brutos) · ${lbl}`}</div>
        <div className="kpi-value neg">{money(gastosValue, currency)}</div>
        <KpiDelta delta={gastosDelta} currency={currency} inverse />
      </div>
      <div className="kpi">
        <div className="kpi-label">{`Balance · ${lbl}`}</div>
        <div className={`kpi-value ${kpi.balance >= 0 ? 'pos' : 'neg'}`}>{money(kpi.balance, currency)}</div>
        <KpiDelta delta={kpi.balanceDelta} currency={currency} />
      </div>
    </>
  );
}
