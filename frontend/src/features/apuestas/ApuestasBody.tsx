import type { BettingReport, ClosedBetPosition, OpenBetPosition } from '../../api/types';
import { DataTable, type Column } from '../../components/DataTable';
import { SectionKpis, type SectionKpiItem } from '../../components/SectionKpis';
import { money, fd } from '../../lib/format';
import type { ClosePositionRequest } from '../positions/ClosePositionModal';

function sectionKpis(report: BettingReport, currency: string): SectionKpiItem[] {
  return [
    {
      label: 'Total apostado',
      value: money(report.totalApostado, currency),
      sub: `${report.totalBets} apuesta${report.totalBets !== 1 ? 's' : ''}`,
    },
    {
      label: 'P&L neto',
      value: money(report.totalPnL, currency),
      valueClass: report.totalPnL >= 0 ? 'num-pos' : 'num-neg',
      sub: report.closedCount ? `${report.totalPnLPct.toFixed(2)}% sobre cerradas` : undefined,
    },
    {
      label: 'Win rate',
      value: report.closedCount ? `${report.winRate.toFixed(1)}%` : '—',
      valueClass: report.closedCount ? (report.winRate >= 50 ? 'num-pos' : 'num-neg') : '',
      sub: report.closedCount ? `${report.wins} de ${report.closedCount} cerradas` : undefined,
    },
    {
      label: 'En juego ahora',
      value: report.openCount ? `${report.openCount} pos.` : '—',
      valueClass: report.openCount ? 'num-info' : '',
      sub: report.openCount ? money(report.openTotal, currency) : undefined,
    },
  ];
}

const openColumns = (onClose: (req: ClosePositionRequest) => void, currency: string): Column<OpenBetPosition>[] => [
  { header: 'Concepto', render: (p) => <b>{p.subconcepto ? `${p.concepto} · ${p.subconcepto}` : p.concepto}</b> },
  { header: 'Inicio', render: (p) => fd(p.fi), cellClass: () => 'nowrap' },
  { header: 'Banca', headerClass: 'r', render: (p) => money(p.banca, currency), cellClass: () => 'r' },
  {
    header: 'Acción',
    headerClass: 'r',
    cellClass: () => 'r',
    render: (p) => (
      <button
        className="btn btn-ghost btn-tiny"
        onClick={() => onClose({ tipo: 'Apuestas', concepto: p.concepto, subconcepto: p.subconcepto, monto: p.banca })}
      >
        Cerrar
      </button>
    ),
  },
];

const closedColumns = (currency: string): Column<ClosedBetPosition>[] => [
  { header: 'Concepto', render: (r) => r.Subconcepto ? `${r.Concepto} · ${r.Subconcepto}` : r.Concepto, cellClass: () => 'nowrap' },
  { header: 'Inicio', render: (r) => fd(r.fi), cellClass: () => 'nowrap' },
  { header: 'Cierre', render: (r) => fd(r.fr), cellClass: () => 'nowrap' },
  { header: 'Banca', headerClass: 'r', render: (r) => money(r.banca, currency), cellClass: () => 'r' },
  { header: 'Devuelto', headerClass: 'r', render: (r) => money(r.devuelto, currency), cellClass: () => 'r' },
  { header: 'Balance', headerClass: 'r', render: (r) => money(r.bal, currency), cellClass: (r) => `r ${r.bal >= 0 ? 'num-pos' : 'num-neg'}` },
  {
    header: 'Crec.',
    headerClass: 'r',
    render: (r) => `${r.crec.toFixed(2)}%`,
    cellClass: (r) => `r ${r.crec >= 0 ? 'num-pos' : 'num-neg'}`,
  },
  // Bal. Hist. / Crec. Hist. eliminadas -- ver docs/ARCHITECTURE.md §0.
];

interface Props {
  report: BettingReport;
  currency?: string;
  onClosePosition: (req: ClosePositionRequest) => void;
}

/** Equivalente exacto de apuestasBody() en el vanilla -- KPIs de sección +
 * tabla de abiertas + tabla de historial, sin el título de sección ni el
 * filtro de rango (eso vive en ApuestasSection). Esta separación es la que
 * permite testear contra snapshot_frontend_values.json, que capturó
 * apuestasBody() aislada, no renderApuestas() completo. */
export function ApuestasBody({ report, currency = 'EUR', onClosePosition }: Props) {
  if (!report.openCount && !report.closedCount) {
    return <div className="empty">No hay apuestas registradas todavía.</div>;
  }
  return (
    <>
      <SectionKpis items={sectionKpis(report, currency)} />

      {report.openCount > 0 && (
        <div className="pos-block">
          <div className="open-pos-header">{`● Posiciones abiertas · ${report.openCount}`}</div>
          <DataTable columns={openColumns(onClosePosition, currency)} rows={report.openPositions} rowKey={(p) => `${p.concepto}-${p.subconcepto ?? ''}`} />
        </div>
      )}

      {report.closedPositions.length > 0 && (
        <div>
          <div className="closed-pos-header">{`Historial cerrado · ${report.closedPositions.length}`}</div>
          <DataTable columns={closedColumns(currency)} rows={report.closedPositions} rowKey={(r, i) => `${r.Concepto}-${i}`} />
        </div>
      )}
    </>
  );
}
