import { fireEvent, render, screen } from '@testing-library/react';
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
      expect(kpi.entradas).toBeDefined();
      expect(kpi.entradasDelta).toBeDefined();
      expect(kpi.entradas).toBe(kpi.ingresos + kpi.devoluciones);
      expect(kpi.entradasDelta.diff).toBe(kpi.ingresosDelta.diff + kpi.devolucionesDelta!.diff);
      const historical = [...expectedValues.cash1_kpis[period]];
      historical[2] = `Ingresos y devoluciones · ${historical[2].split(' · ')[1]}`;
      historical[3] = fmtEur(kpi.entradas!);
      historical[4] = deltaText(kpi.entradasDelta!.diff);
      historical[5] = `Gastos (brutos) · ${historical[5].split(' · ')[1]}`;
      historical[6] = fmtEur(kpi.gastosBrutos ?? kpi.gastos);
      historical[7] = deltaText((kpi.gastosBrutosDelta ?? kpi.gastosDelta).diff);
      historical.splice(5, 0,
        'Ver desglose',
        'Ingresos',
        fmtEur(kpi.ingresos),
        deltaText(kpi.ingresosDelta.diff),
        'Devoluciones',
        fmtEur(kpi.devoluciones!),
        deltaText(kpi.devolucionesDelta!.diff),
      );
      const { container } = render(<KpiCards kpi={kpi} period={period} currency="EUR" />);
      expect(container.querySelector('.kpi-expandable')).not.toHaveClass('is-open');
      expect(extractVisibleText(container)).toEqual(historical);
    },
  );

  it('despliega por clic ingresos y devoluciones sin duplicar la devolución', () => {
    const kpi: AccountKpis = {
      saldo: 1300, ingresos: 1000, ingresosDelta: { diff: 40 },
      gastos: 150, gastosDelta: { diff: -20 },
      balance: 850, balanceDelta: { diff: 60 },
      gastosBrutos: 170, devoluciones: 20,
      gastosBrutosDelta: { diff: -5 }, devolucionesDelta: { diff: 10 },
      entradas: 1020, entradasDelta: { diff: 50 },
    };
    render(<KpiCards kpi={kpi} period="mes" currency="EUR" />);
    expect(screen.getByText(fmtEur(1020))).toBeInTheDocument();
    expect(screen.getByText('170,00€')).toBeInTheDocument();
    expect(document.querySelector('.kpi-expandable')).not.toHaveClass('is-open');
    const toggle = screen.getByRole('button', { name: 'Ver desglose' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(toggle).toHaveAttribute('aria-controls', 'kpi-ingresos-detalle');
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(document.querySelector('.kpi-expandable')).toHaveClass('is-open');
    expect(document.getElementById('kpi-ingresos-detalle')).toBeInTheDocument();
    expect(screen.getByText('Devoluciones')).toBeInTheDocument();
    expect(screen.getByText('20,00€')).toBeInTheDocument();
    expect(screen.getByText('↑ +10,00€ vs ant.')).toHaveClass('pos');
    expect(screen.queryByText('Ingresos + Devoluciones = Entradas')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Ocultar desglose' }));
    expect(document.querySelector('.kpi-expandable')).not.toHaveClass('is-open');
  });
});
