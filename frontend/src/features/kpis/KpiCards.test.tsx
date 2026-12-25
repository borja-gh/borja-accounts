import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { backendFixture, expectedValues } from '../../test/goldenMaster';
import { extractVisibleText } from '../../test/extractVisibleText';
import { KpiCards } from './KpiCards';
import type { AccountKpis, KpiPeriod } from '../../api/types';

function fmtEur(value: number): string {
  return value.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + '€';
}

function deltaText(diff: number): string {
  if (diff === 0) return '= igual al período anterior';
  return `${diff > 0 ? '↑ +' : '↓ '}${fmtEur(diff)} vs ant.`;
}

describe('KpiCards (CASH)', () => {
  it.each(['mes', 'trimestre', 'año'] satisfies KpiPeriod[])(
    'coincide con el golden master para period=%s',
    (period) => {
      const kpi = backendFixture.cash1_kpis_by_period[period];
      expect(kpi.gastosBrutos).toBeDefined();
      expect(kpi.devoluciones).toBeDefined();
      expect(kpi.gastosBrutosDelta).toBeDefined();
      expect(kpi.devolucionesDelta).toBeDefined();
      expect(kpi.gastosBrutos! - kpi.devoluciones!).toBe(kpi.gastos);
      const expected = [...expectedValues.cash1_kpis[period]];
      expected.splice(8, 0,
        'Gasto bruto',
        fmtEur(kpi.gastosBrutos!),
        deltaText(kpi.gastosBrutosDelta!.diff),
        'Devoluciones',
        fmtEur(kpi.devoluciones!),
        deltaText(kpi.devolucionesDelta!.diff),
        'Gasto bruto − Devoluciones = Gasto neto',
      );
      const { container } = render(<KpiCards kpi={kpi} period={period} currency="EUR" />);
      expect(extractVisibleText(container)).toEqual(expected);
    },
  );

  it('muestra gasto bruto y devoluciones positivos junto a saldo, ingresos y balance', () => {
    const kpi: AccountKpis = {
      saldo: 1300, ingresos: 1000, ingresosDelta: { diff: 40 },
      gastos: 150, gastosDelta: { diff: -20 },
      balance: 850, balanceDelta: { diff: 60 },
      gastosBrutos: 170, devoluciones: 20,
      gastosBrutosDelta: { diff: -5 }, devolucionesDelta: { diff: 10 },
    };
    render(<KpiCards kpi={kpi} period="mes" currency="EUR" />);
    expect(screen.getByText('Gasto bruto')).toBeInTheDocument();
    expect(screen.getByText('170,00€')).toBeInTheDocument();
    expect(screen.getByText('Devoluciones')).toBeInTheDocument();
    expect(screen.getByText('20,00€')).toBeInTheDocument();
    expect(screen.getByText('Gasto bruto − Devoluciones = Gasto neto')).toBeInTheDocument();
    expect(screen.getByText('↓ -5,00€ vs ant.')).toHaveClass('pos');
    expect(screen.getByText('↑ +10,00€ vs ant.')).toHaveClass('pos');
  });
});
