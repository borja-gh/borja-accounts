import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { GastosRankingSection } from '../../api/types';
import { backendFixture } from '../../test/goldenMaster';
import { GastosChart } from './GastosChart';

const newPlot = vi.fn();
vi.mock('plotly.js-dist-min', () => ({
  default: { newPlot: (...args: unknown[]) => newPlot(...args), purge: vi.fn() },
}));

describe('GastosChart', () => {
  beforeEach(() => newPlot.mockClear());

  it('ordena por neto firmado y comparte el cero y la escala raíz entre gastos y devoluciones', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const entries = [
      { concepto: 'Devolución dominante', valor: -10000 },
      { concepto: 'Gasto grande', valor: 2500 },
      { concepto: 'Devolución parcial', valor: -2500 },
      { concepto: 'Gasto pequeño', valor: 0.01 },
      { concepto: 'Compensado', valor: 0 },
    ].map((entry) => ({ ...source.entries[0], ...entry, desglose: [] }));
    const { container } = render(<GastosChart ranking={{ ...source, entries, hoverSuffix: '$' }} />);

    const rows = [...container.querySelectorAll('.gastos-ranking-row')];
    expect(rows.map((row) => row.querySelector('.gastos-ranking-concept strong')?.textContent)).toEqual([
      'Gasto grande', 'Gasto pequeño', 'Compensado', 'Devolución parcial', 'Devolución dominante',
    ]);
    expect(entries[0].concepto).toBe('Devolución dominante');
    expect(screen.queryByRole('button', { name: /Escala de raíz cuadrada/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    const bars = rows.map((row) => row.querySelector<HTMLElement>('.gastos-ranking-track span')!);
    expect(bars[0]).toHaveStyle({ left: '50%', width: '25%' });
    expect(bars[1]).toHaveStyle({ left: '50%' });
    expect(Number.parseFloat(bars[1].style.width)).toBeCloseTo(0.05);
    expect(bars[2]).toHaveStyle({ left: '50%', width: '0%', minWidth: '0' });
    expect(bars[3]).toHaveStyle({ right: '50%', width: '25%' });
    expect(bars[4]).toHaveStyle({ right: '50%', width: '50%' });
    expect(rows[4].querySelector('.gastos-ranking-bar strong')).toHaveTextContent('-10000.00$');
  });

  it('colorea por signo el neto: negativo verde, positivo rojo y cero neutro', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const hslOf = (color: string): number[] => {
      const hsl = color.match(/hsl\(([\d.]+)[ ,]+([\d.]+)%[ ,]+([\d.]+)%/);
      if (hsl) return hsl.slice(1).map(Number);
      const rgb = color.match(/rgb\((\d+),\s*(\d+),\s*(\d+)\)/)?.slice(1).map(Number) ?? [0, 0, 0];
      const [r, g, b] = rgb.map((channel) => channel / 255);
      const max = Math.max(r, g, b);
      const min = Math.min(r, g, b);
      const delta = max - min;
      const lightness = (max + min) / 2;
      if (delta === 0) return [0, 0, lightness * 100];
      const saturation = lightness > 0.5 ? delta / (2 - max - min) : delta / (max + min);
      const hue = max === r ? ((g - b) / delta + (g < b ? 6 : 0)) * 60
        : max === g ? ((b - r) / delta + 2) * 60
        : ((r - g) / delta + 4) * 60;
      return [hue, saturation * 100, lightness * 100];
    };
    const expectHsl = (color: string, expected: number[]) => {
      const actual = hslOf(color);
      expected.forEach((value, index) => expect(actual[index]).toBeCloseTo(value, -1));
    };
    const entries = [
      {
        concepto: 'Gasto grande', valor: 2500,
        desglose: [
          { subconcepto: 'Devolución', valor: -3600 },
          { subconcepto: 'Gasto menor', valor: 900 },
          { subconcepto: 'Gasto mayor', valor: 3600 },
        ],
      },
      { concepto: 'Gasto pequeño', valor: 0.01, desglose: [] },
      { concepto: 'Compensado', valor: 0, desglose: [] },
      { concepto: 'Devolución parcial', valor: -2500, desglose: [] },
      { concepto: 'Devolución dominante', valor: -10000, desglose: [] },
    ].map((entry) => ({ ...source.entries[0], ...entry }));
    const movements = [{
      Fecha: '2026-03-05', Tipo: 'Devolución', Total: 40,
      Concepto: 'Devolución dominante', Subconcepto: null, Saldo: 0, _idx: 0,
    }];
    const { container } = render(
      <GastosChart ranking={{ ...source, entries, hoverSuffix: '$' }} movements={movements} />,
    );

    const rows = [...container.querySelectorAll('.gastos-ranking-row')];
    const bars = rows.map((row) => row.querySelector<HTMLElement>('.gastos-ranking-track span')!);
    const amounts = rows.map((row) => row.querySelector<HTMLElement>('.gastos-ranking-bar strong')!);
    expectHsl(bars[0].style.backgroundColor, [4, 43.75, 72]);
    expect(hslOf(bars[1].style.backgroundColor)[0]).toBeCloseTo(4, -1);
    expectHsl(bars[2].style.backgroundColor, [0, 0, 65]);
    expectHsl(bars[3].style.backgroundColor, [145, 43.75, 72]);
    expectHsl(bars[4].style.backgroundColor, [145, 70, 33]);
    expectHsl(amounts[0].style.color, [4, 43.75, 38.5]);
    expect(hslOf(amounts[1].style.color)[0]).toBeCloseTo(4, -1);
    expectHsl(amounts[2].style.color, [0, 0, 44]);
    expectHsl(amounts[3].style.color, [145, 43.75, 38.5]);
    expectHsl(amounts[4].style.color, [145, 70, 34]);

    fireEvent.click(screen.getByRole('button', { name: 'Mostrar desglose de Gasto grande' }));
    const subgroupRows = [...container.querySelectorAll('.gastos-subconcept-row')];
    const subgroupBars = subgroupRows.map((row) => row.querySelector<HTMLElement>('.gastos-subconcept-track span')!);
    const subgroupAmounts = subgroupRows.map((row) => row.querySelector<HTMLElement>('strong')!);
    expectHsl(subgroupBars[0].style.backgroundColor, [4, 70, 33]);
    expectHsl(subgroupAmounts[0].style.color, [4, 70, 34]);
    expectHsl(subgroupBars[1].style.backgroundColor, [4, 43.75, 72]);
    expectHsl(subgroupAmounts[1].style.color, [4, 43.75, 38.5]);
    expectHsl(subgroupBars[2].style.backgroundColor, [145, 70, 33]);
    expectHsl(subgroupAmounts[2].style.color, [145, 70, 34]);

    fireEvent.click(screen.getByRole('button', { name: 'Ver detalle de Devolución dominante' }));
    const trace = newPlot.mock.calls.at(-1)?.[1][0] as { marker: { color: string } };
    expectHsl(trace.marker.color, [145, 70, 33]);
  });

  it.each([
    { amounts: [25, 100], side: 'left', anchor: '0px', widths: ['100%', '50%'], signed: false },
    { amounts: [-100, -25], side: 'right', anchor: '50%', widths: ['25%', '50%'], signed: true },
  ])('mantiene el origen y la proporción raíz con importes $amounts', ({ amounts, side, anchor, widths, signed }) => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const entries = amounts.map((valor, index) => ({ ...source.entries[0], concepto: `Concepto ${index}`, valor }));
    const { container } = render(<GastosChart ranking={{ ...source, entries }} />);

    const tracks = [...container.querySelectorAll('.gastos-ranking-track')];
    expect(tracks.map((track) => track.classList.contains('is-signed'))).toEqual([signed, signed]);
    tracks.forEach((track, index) => {
      expect(track.querySelector('span')).toHaveStyle({ [side]: anchor, width: widths[index] });
    });
  });

  it('ordena el desglose por neto firmado y usa un dominio común en sus barras', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const entry = {
      ...source.entries[0],
      concepto: 'Concepto con desglose',
      valor: 900,
      desglose: [
        { subconcepto: 'Devolución', valor: -3600 },
        { subconcepto: 'Gasto menor', valor: 900 },
        { subconcepto: 'Gasto mayor', valor: 3600 },
      ],
    };
    const { container } = render(<GastosChart ranking={{ ...source, entries: [entry] }} />);
    fireEvent.click(screen.getByRole('button', { name: 'Mostrar desglose de Concepto con desglose' }));

    const rows = [...container.querySelectorAll('.gastos-subconcept-row')];
    expect(rows.map((row) => row.querySelector('.gastos-subconcept-name')?.textContent)).toEqual([
      'Gasto mayor', 'Gasto menor', 'Devolución',
    ]);
    const bars = rows.map((row) => row.querySelector('.gastos-subconcept-track span'));
    expect(bars[0]).toHaveStyle({ left: '50%', width: '50%' });
    expect(bars[1]).toHaveStyle({ left: '50%', width: '25%' });
    expect(bars[2]).toHaveStyle({ right: '50%', width: '50%' });
    expect(rows[2].querySelector('strong')).toHaveTextContent('-3600.00€/mes');
  });

  it('descuenta devoluciones en comparativas, subconceptos e histogramas y dibuja negativos', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const date = (offset: number) => {
      const value = new Date();
      value.setMonth(value.getMonth() + offset, 5);
      return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-05`;
    };
    const movements = [
      { Fecha: date(-1), Tipo: 'Gasto', Total: 100, Subconcepto: 'Cena' },
      { Fecha: date(-1), Tipo: 'Devolución', Total: 60, Subconcepto: 'Cena' },
      { Fecha: date(0), Tipo: 'Devolución', Total: 40, Subconcepto: 'Cena' },
      { Fecha: date(0), Tipo: 'Devolución', Total: 20, Subconcepto: null },
    ].map((item, _idx) => ({ ...item, Concepto: 'Salida', Saldo: 0, _idx }));
    const ranking = { ...source, entries: [{ ...source.entries[0], concepto: 'Salida', valor: -60 }] };
    const { container } = render(<GastosChart ranking={ranking} movements={movements} showMonthComparison />);
    const row = container.querySelector('.gastos-ranking-row')!;
    expect(row.querySelector('.gastos-ranking-bar strong')).toHaveTextContent('-60.00€');
    expect(row.querySelector('.gastos-ranking-track')).toHaveClass('is-signed');
    expect(row.querySelector('.gastos-ranking-track span')).toHaveStyle({ width: '50%', right: '50%' });
    const chips = row.querySelectorAll('.gastos-comparison-chip');
    for (const chip of chips) {
      expect(chip).toHaveClass('is-spending-down');
      expect(chip).toHaveTextContent('40.00€');
      expect(chip).toHaveTextContent('-100.00€');
    }
    fireEvent.click(screen.getByRole('button', { name: 'Mostrar desglose de Salida' }));
    expect(screen.getByText('Cena').closest('.gastos-subconcept-row')?.querySelector('strong')).toHaveTextContent('-40.00€');
    expect(screen.getByText('Otros').closest('.gastos-subconcept-row')?.querySelector('strong')).toHaveTextContent('-20.00€');
    fireEvent.click(screen.getByRole('button', { name: 'Ver detalle de Salida' }));
    const trace = newPlot.mock.calls.at(-1)?.[1][0];
    expect(trace.x[0]).toBe('-60.00–40.00€');
    expect(trace.y).toEqual([2]);
  });

  it('mantiene el concepto compensado a cero sin barras ficticias ni divisiones por cero', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const ranking = { ...source, entries: [{ ...source.entries[0], concepto: 'Devuelto', valor: 0, desglose: [] }] };
    const movements = ['Gasto', 'Devolución'].map((Tipo, _idx) => ({
      Tipo, _idx, Fecha: '2026-09-05', Concepto: 'Devuelto', Subconcepto: null, Total: 100, Saldo: 0,
    }));
    const { container, rerender } = render(<GastosChart ranking={ranking} movements={movements} />);
    expect(container.querySelector('.gastos-ranking-track span')).toHaveStyle({ width: '0%', minWidth: '0' });
    expect(screen.getByText('0.00€', { exact: true })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Ver detalle de Devuelto' }));
    expect(newPlot.mock.calls.at(-1)?.[1][0].y).toEqual([1]);
    expect(newPlot.mock.calls.at(-1)?.[1][0].x).toEqual(['-0.01–0.00€']);
    rerender(<GastosChart ranking={ranking} movements={movements} showMonthComparison />);
    expect(screen.getByText('No hay gastos para mostrar.')).toBeInTheDocument();
  });

  it('muestra barra, desviación y desglose solo cuando hay varios subconceptos', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const ranking = {
      ...source,
      entries: source.entries.map((entry, index) => ({
        ...entry,
        desglose: index === 0
          ? [{ subconcepto: 'Artista A', valor: 12 }, { subconcepto: null, valor: 3 }]
          : index === 1 ? [{ subconcepto: 'Único', valor: 4 }] : [],
      })),
    };
    render(<GastosChart ranking={ranking} />);
    expect(screen.getAllByRole('button', { name: /^Ver detalle de / })).toHaveLength(ranking.entries.length);
    expect(screen.getAllByText(/σ/)).toHaveLength(ranking.entries.length);
    const colors = ranking.entries.map((entry) => {
      const bar = screen.getByText(entry.concepto).closest('.gastos-ranking-row')?.querySelector('.gastos-ranking-track span');
      return (bar as HTMLElement).style.backgroundColor;
    });
    expect(new Set(colors).size).toBeGreaterThan(1);
  });

  it('separa el histograma del desglose jerárquico con barras en escala raíz', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const ranking = {
      ...source,
      entries: source.entries.map((entry, index) => ({
        ...entry,
        mensual: index === 0 ? [40, 43, 39, 55, 49, 50, 60, 74, 18.36] : entry.mensual,
        desglose: index === 0
          ? [{ subconcepto: 'Artista A', valor: 720 }, { subconcepto: null, valor: 180 }]
          : [],
      })),
    };
    const conceptMovements = [40, 43, 39, 55, 49, 50, 60, 74, 18.36].map((total, index) => ({
      Fecha: `2026-${String(index + 1).padStart(2, '0')}-12 12:00:00`,
      Tipo: 'Gasto',
      Concepto: ranking.entries[0].concepto,
      Subconcepto: index % 2 ? 'Artista A' : null,
      Total: total,
      Saldo: 0,
      _idx: index,
    }));
    render(<GastosChart ranking={ranking} movements={conceptMovements} />);

    const concept = ranking.entries[0].concepto;
    fireEvent.click(screen.getByRole('button', { name: `Ver detalle de ${concept}` }));

    expect(screen.getByRole('button', { name: `Ocultar detalle de ${concept}` })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText(`Distribución diaria · ${concept}`)).toBeInTheDocument();
    expect(screen.queryByText('Artista A')).not.toBeInTheDocument();
    expect(newPlot).toHaveBeenCalledTimes(1);

    const histogramTraces = newPlot.mock.calls[0][1] as Array<{ x: string[] }>;
    expect(histogramTraces[0].x).toHaveLength(5);
    expect(histogramTraces[0].x[0]).toContain('18.36');
    const histogramCounts = newPlot.mock.calls[0][1] as Array<{ y: number[] }>;
    expect(histogramCounts[0].y.filter((count) => count > 0)).toHaveLength(5);

    fireEvent.click(screen.getByRole('button', { name: `Mostrar desglose de ${concept}` }));
    expect(screen.getByRole('button', { name: `Ocultar desglose de ${concept}` })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Artista A')).toBeInTheDocument();
    expect(screen.getByText('Otros')).toBeInTheDocument();
    expect(screen.getByText('Artista A').closest('.gastos-subconcept-row')?.querySelector('.gastos-subconcept-track span'))
      .toHaveStyle({ width: '100%', left: '0px' });
    expect(screen.getByText('Otros').closest('.gastos-subconcept-row')?.querySelector('.gastos-subconcept-track span'))
      .toHaveStyle({ width: '50%', left: '0px' });
  });

  it('muestra comparativas del mes actual para el concepto y cada subconcepto', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const concept = source.entries[0].concepto;
    const makeDate = (offset: number) => {
      const date = new Date();
      date.setMonth(date.getMonth() + offset, 12);
      return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')} 12:00:00`;
    };
    const movements = [
      { date: makeDate(-2), subconcept: 'Artista A', total: 10 },
      { date: makeDate(-2), subconcept: 'Artista D', total: 15 },
      { date: makeDate(-1), subconcept: 'Artista B', total: 20 },
      { date: makeDate(-1), subconcept: 'Artista C', total: 30 },
      { date: makeDate(-1), subconcept: 'Artista D', total: 15 },
      { date: makeDate(0), subconcept: 'Artista A', total: 30 },
      { date: makeDate(0), subconcept: 'Artista B', total: 40 },
      { date: makeDate(0), subconcept: 'Artista D', total: 15 },
    ].map((item, index) => ({
      Fecha: item.date,
      Tipo: 'Gasto',
      Concepto: concept,
      Subconcepto: item.subconcept,
      Total: item.total,
      Saldo: 0,
      _idx: index,
    }));
    const ranking = {
      ...source,
      entries: [{
        ...source.entries[0],
        valor: 70,
        desglose: [],
      }],
    };

    const { container } = render(<GastosChart ranking={ranking} movements={movements} showDailyDetails={false} showMonthComparison />);
    expect(screen.queryByText(`Comparativa · ${concept}`)).not.toBeInTheDocument();
    expect(screen.getByText('Media histórica')).toBeInTheDocument();
    expect(screen.getByText('Mes anterior')).toBeInTheDocument();
    expect(screen.queryByText(/σ/)).not.toBeInTheDocument();
    expect(container.querySelector('.gastos-ranking-head.is-current-month')).toHaveTextContent('Comparativa');
    expect(container.querySelector('.gastos-ranking-row.is-current-month .gastos-comparison-inline')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: `Mostrar desglose de ${concept}` }));
    expect(screen.getByText('Artista A')).toBeInTheDocument();
    expect(screen.getByText('Artista B')).toBeInTheDocument();
    expect(screen.queryByText('Artista C')).not.toBeInTheDocument();
    expect(screen.getByText('Artista D')).toBeInTheDocument();
    expect(container.querySelectorAll('.gastos-subconcept-row.is-current-month')).toHaveLength(3);
    expect(container.querySelectorAll('.gastos-subconcept-row.is-current-month .gastos-subconcept-comparison')).toHaveLength(3);
    const artistAChips = screen.getByText('Artista A').closest('.gastos-subconcept-row')?.querySelectorAll('.gastos-comparison-chip');
    expect(artistAChips?.[0]).toHaveClass('is-spending-up');
    expect(artistAChips?.[0]).toHaveClass('is-sublevel');
    const conceptChips = container.querySelector('.gastos-ranking-row.is-current-month .gastos-comparison-inline .gastos-comparison-chip');
    expect(conceptChips).not.toHaveClass('is-sublevel');
    expect(screen.getByText('Artista D').closest('.gastos-subconcept-row')?.querySelector('.gastos-comparison-chip.is-spending-up, .gastos-comparison-chip.is-spending-down'))
      .not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: `Ver detalle de ${concept}` })).not.toBeInTheDocument();
  });

  it('un subconcepto sin historial anterior muestra la media histórica en guion', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const concept = source.entries[0].concepto;
    const makeDate = (offset: number) => {
      const date = new Date();
      date.setMonth(date.getMonth() + offset, 12);
      return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-15 12:00:00`;
    };
    const movements = [
      { date: makeDate(-1), subconcept: 'Viejo', total: 10 },
      { date: makeDate(0), subconcept: 'Viejo', total: 7 },
      { date: makeDate(0), subconcept: 'Estreno', total: 5 },
    ].map((item, index) => ({
      Fecha: item.date,
      Tipo: 'Gasto',
      Concepto: concept,
      Subconcepto: item.subconcept,
      Total: item.total,
      Saldo: 0,
      _idx: index,
    }));
    const ranking = {
      ...source,
      entries: [{
        ...source.entries[0],
        valor: 12,
        desglose: [],
      }],
    };

    const { container } = render(<GastosChart ranking={ranking} movements={movements} showDailyDetails={false} showMonthComparison />);
    fireEvent.click(screen.getByRole('button', { name: `Mostrar desglose de ${concept}` }));
    const rows = [...container.querySelectorAll('.gastos-subconcept-row')];
    const estreno = rows.find((row) => row.textContent?.includes('Estreno'));
    const viejo = rows.find((row) => row.textContent?.includes('Viejo'));
    expect(estreno).toBeInTheDocument();
    expect(viejo).toBeInTheDocument();
    expect(estreno?.querySelector('.gastos-comparison-chip')).toHaveTextContent('Media histórica —');
    expect(viejo?.querySelector('.gastos-comparison-chip')).not.toHaveTextContent('Media histórica —');
  });

  it('agrega por año con la misma estructura que el agregado mensual', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const { container } = render(<GastosChart ranking={source} movements={[]} showDailyDetails={false} aggregation="año" />);
    const entry = source.entries[0];
    expect(screen.getByText(`${(entry.valor * 12).toFixed(2)}€`)).toBeInTheDocument();
    expect(container.querySelector('.gastos-ranking-head')).toHaveTextContent('Media anual');
    expect(container.querySelector('.gastos-ranking-deviation')).toHaveTextContent(`${(entry.desviacion * 12).toFixed(2)}€/año`);
  });

  it('calcula los bins según las entradas y espacia los ticks del eje de días', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const concept = source.entries[0].concepto;
    const movements = Array.from({ length: 120 }, (_, index) => ({
      Fecha: `2026-${String(Math.floor(index / 28) + 1).padStart(2, '0')}-${String((index % 28) + 1).padStart(2, '0')} 12:00:00`,
      Tipo: 'Gasto',
      Concepto: concept,
      Subconcepto: null,
      Total: (index % 12) + 1,
      Saldo: 0,
      _idx: index,
    }));
    const ranking = { ...source, entries: [{ ...source.entries[0], valor: 780, mensual: [], desglose: [] }] };
    render(<GastosChart ranking={ranking} movements={movements} />);
    fireEvent.click(screen.getByRole('button', { name: `Ver detalle de ${concept}` }));

    const traces = newPlot.mock.calls[0][1] as Array<{ x: string[]; y: number[] }>;
    const layout = newPlot.mock.calls[0][2] as { yaxis: { dtick: number } };
    expect(traces[0].x).toHaveLength(60);
    expect(traces[0].y.reduce((sum, count) => sum + count, 0)).toBe(120);
    expect(layout.yaxis.dtick).toBeGreaterThan(1);
  });

  it('compara el mes seleccionado sin incluir meses posteriores en totales ni medias', () => {
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const movements = [
      { Fecha: '2026-10-10', Tipo: 'Gasto', Total: 20, Subconcepto: 'Cena' },
      { Fecha: '2026-11-10', Tipo: 'Gasto', Total: 40, Subconcepto: 'Cena' },
      { Fecha: '2026-12-01', Tipo: 'Gasto', Total: 100, Subconcepto: 'Cena' },
      { Fecha: '2026-12-31 23:59:59', Tipo: 'Devolución', Total: 30, Subconcepto: 'Cena' },
      { Fecha: '2026-12-15', Tipo: 'Devolución', Total: 10, Subconcepto: null },
      { Fecha: '2027-01-01', Tipo: 'Gasto', Total: 900, Subconcepto: 'Cena' },
    ].map((item, _idx) => ({ ...item, Concepto: 'Salida', Saldo: 0, _idx }));
    const ranking = { ...source, hoverSuffix: '€', entries: [{
      ...source.entries[0], concepto: 'Salida', valor: 60,
    }] };
    const { container } = render(<GastosChart ranking={ranking} movements={movements} showDailyDetails={false} showMonthComparison comparisonMonth="2026-12" />);

    const chips = container.querySelectorAll('.gastos-comparison-inline .gastos-comparison-chip');
    expect(chips[0]).toHaveTextContent('Media histórica 30.00€/mes+30.00€');
    expect(chips[1]).toHaveTextContent('Mes anterior 40.00€+20.00€');
    fireEvent.click(screen.getByRole('button', { name: 'Mostrar desglose de Salida' }));
    const dinner = screen.getByText('Cena').closest('.gastos-subconcept-row')!;
    expect(dinner.querySelector('strong')).toHaveTextContent('70.00€');
    expect(dinner.querySelector('.gastos-comparison-chip')).toHaveTextContent('30.00€/mes▲40.00€');
    expect(screen.getByText('Otros').closest('.gastos-subconcept-row')?.querySelector('strong')).toHaveTextContent('-10.00€');
    expect(screen.queryByText('900.00€')).not.toBeInTheDocument();
  });
});
