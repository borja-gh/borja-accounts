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
  const lbl = kpiLabel(period);
  const hasGrossDetail = kpi.gastosBrutos !== undefined && kpi.devoluciones !== undefined;
  return (
    <>
      <div className="kpi">
        <div className="kpi-label">Saldo actual</div>
        <div className="kpi-value">{money(kpi.saldo, currency)}</div>
      </div>
      <div className="kpi">
        <div className="kpi-label">{`Ingresos · ${lbl}`}</div>
        <div className="kpi-value pos">{money(kpi.ingresos, currency)}</div>
        <KpiDelta delta={kpi.ingresosDelta} currency={currency} />
      </div>
      <div className="kpi kpi-gastos">
        <div className="kpi-label">{`Gastos · ${lbl}`}</div>
        <div className="kpi-value neg">{money(kpi.gastos, currency)}</div>
        <KpiDelta delta={kpi.gastosDelta} currency={currency} inverse />
        {hasGrossDetail && (
          <div className="kpi-subdetail">
            <div className="kpi-subdetail-row">
              <span>Gasto bruto</span>
              <strong>{money(kpi.gastosBrutos!, currency)}</strong>
            </div>
            {kpi.gastosBrutosDelta && (
              <KpiDelta delta={kpi.gastosBrutosDelta} currency={currency} inverse />
            )}
            <div className="kpi-subdetail-row">
              <span>Devoluciones</span>
              <strong>{money(kpi.devoluciones!, currency)}</strong>
            </div>
            {kpi.devolucionesDelta && (
              <KpiDelta delta={kpi.devolucionesDelta} currency={currency} />
            )}
            <p className="kpi-subdetail-formula">Gasto bruto − Devoluciones = Gasto neto</p>
          </div>
        )}
      </div>
      <div className="kpi">
        <div className="kpi-label">{`Balance · ${lbl}`}</div>
        <div className={`kpi-value ${kpi.balance >= 0 ? 'pos' : 'neg'}`}>{money(kpi.balance, currency)}</div>
        <KpiDelta delta={kpi.balanceDelta} currency={currency} />
      </div>
    </>
  );
}
