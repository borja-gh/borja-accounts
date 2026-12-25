import { useEffect, useMemo, useState } from 'react';
import type { AccountId, AccountKind, Movement } from '../../api/types';
import { expenseAmount } from '../../domain/expenses';
import { functionalFilterValue, matchesTipoFilter, TIPOS_POR_KIND, tipoFilterOptions } from '../../domain/tipos';
import { money } from '../../lib/format';
import { ConceptAutocomplete } from './ConceptAutocomplete';
import { conceptStats, rankConcepts } from './autocomplete';

interface Props {
  account: AccountId;
  kind: AccountKind;
  currency: string;
  data: Movement[];
}

const ACTION_BY_TYPE: Record<string, string> = {
  Gasto: 'Gastado neto',
  Devolución: 'Devuelto',
  Ingreso: 'Ingresado',
  Nómina: 'Ingresado',
  Apuestas: 'Apostado',
  Apuestas_r: 'Liquidación de apuesta',
  Inversión: 'Invertido',
  Inversión_r: 'Liquidación de inversión',
  Transferencia: 'Transferido',
  Transferencia_saliente: 'Transferencia saliente',
  Transferencia_entrante: 'Transferencia entrante',
  'Saldo Inicial': 'Inicial',
};

function localToday() {
  const today = new Date();
  return `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
}

function formatDate(value: string) {
  const [year, month, day] = value.split('-').map(Number);
  return new Date(year, month - 1, day).toLocaleDateString('es-ES');
}

export function MovementTotalPanel({ account, kind, currency, data }: Props) {
  const types = useMemo(() => {
    const options = tipoFilterOptions(kind).map((option) => option.value);
    for (const row of data) {
      const functional = functionalFilterValue(row, kind);
      if (!options.includes(functional)) options.push(functional);
    }
    return options;
  }, [data, kind]);
  const [type, setType] = useState(types[0] ?? '');
  const [concept, setConcept] = useState('');
  const [subconcept, setSubconcept] = useState<string | null | undefined>();
  const [from, setFrom] = useState('');
  const [to, setTo] = useState(localToday);
  const typeRows = useMemo(() => data.filter((row) =>
    matchesTipoFilter(row, type, kind) || (type === 'Gasto' && kind === 'CASH' && row.Tipo === 'Devolución'),
  ), [data, kind, type]);
  const conceptRows = useMemo(() => typeRows.filter((row) => row.Concepto === concept.trim()), [typeRows, concept]);
  const subconcepts = [...new Set(conceptRows.map((row) => row.Subconcepto || null))];
  const showSubconcepts = subconcepts.some((item) => item !== null);
  const detail = showSubconcepts && subconcept !== undefined && subconcepts.includes(subconcept) ? subconcept : undefined;

  useEffect(() => {
    setType(TIPOS_POR_KIND[kind][0] ?? '');
    setConcept('');
    setSubconcept(undefined);
    setFrom('');
    setTo(localToday());
  }, [account, kind]);

  const total = conceptRows
    .filter((row) => detail === undefined || (row.Subconcepto || null) === detail)
    .filter((row) => !from || row.Fecha.slice(0, 10) >= from)
    .filter((row) => !to || row.Fecha.slice(0, 10) <= to)
    .reduce((sum, row) => sum + (type === 'Gasto' ? expenseAmount(row, kind) : row.Total), 0);

  const action = ACTION_BY_TYPE[type] ?? type.toLocaleLowerCase('es');
  const hasResult = Boolean(type && concept.trim());
  const detailLabel = detail === undefined ? '' : ` / ${detail ?? 'Sin subconcepto'}`;
  const dateRange = `desde ${from ? formatDate(from) : 'siempre'} hasta ${!to || to === localToday() ? 'hoy' : formatDate(to)}`;

  return (
    <section className="section section-raised movement-total" aria-label="Total por tipo y concepto">
      <div className="section-head movement-total-head">
        <div>
          <span className="section-title">Total por tipo y concepto</span>
          <p>Calcula el total de esta cuenta para un concepto y un periodo. Gasto descuenta las devoluciones.</p>
        </div>
      </div>
      <div className="movement-total-controls">
        <label>
          <span>Tipo</span>
          <select value={type} onChange={(event) => {
            setType(event.target.value);
            setSubconcept(undefined);
          }}>
            {types.map((item) => (
              <option key={item} value={item}>
                {tipoFilterOptions(kind).find((option) => option.value === item)?.label ?? item}
              </option>
            ))}
          </select>
        </label>
        <label className="movement-total-concept">
          <span>Concepto</span>
          <ConceptAutocomplete
            value={concept}
            onChange={(value) => {
              setConcept(value);
              setSubconcept(undefined);
            }}
            suggestions={(query) => rankConcepts(conceptStats(typeRows), query)}
            placeholder="Busca un concepto…"
          />
        </label>
        {showSubconcepts && <label>
          <span>Subconcepto</span>
          <select value={JSON.stringify(detail) ?? ''} onChange={(event) => {
            const value = event.target.value;
            setSubconcept(subconcepts.find((item) => JSON.stringify(item) === value));
          }}>
            <option value="">Todos</option>
            {subconcepts.map((item) => (
              <option key={JSON.stringify(item)} value={JSON.stringify(item)}>{item ?? 'Sin subconcepto'}</option>
            ))}
          </select>
        </label>}
        <label>
          <span>Desde · {from ? formatDate(from) : 'Siempre'}</span>
          <input type="date" value={from} onChange={(event) => setFrom(event.target.value)} />
        </label>
        <label>
          <span>Hasta · {!to || to === localToday() ? 'Hoy' : formatDate(to)}</span>
          <input type="date" value={to} onChange={(event) => setTo(event.target.value)} />
        </label>
      </div>
      <div className="movement-total-result" aria-live="polite">
        {hasResult ? (
          <><span>Total {action.toLocaleLowerCase('es')} en {concept.trim()}{detailLabel} · {dateRange}</span><strong>{money(total, currency)}</strong></>
        ) : (
          <span>Selecciona un concepto para calcular su total.</span>
        )}
      </div>
    </section>
  );
}
