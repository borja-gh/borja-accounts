import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { addMovement } from '../../api/client';
import type { AccountId, AccountKind, Currency, Movement } from '../../api/types';
import { TIPOS_PARA_ALTA, displayTipo, isLinkedTransfer, tipoHint } from '../../domain/tipos';
import { isValidMovementAmount, parseDecimal } from '../../lib/math';
import { localISODateTime, money } from '../../lib/format';
import { useToast } from '../../components/ToastContext';
import { candidatesForSubconcept, candidatesForTipo, rankConcepts, suggestNextApuestaSubconcept } from './autocomplete';
import { ConceptAutocomplete } from './ConceptAutocomplete';
import { DateTimeField } from '../../components/DateTimeField';

export interface AddMovementFormHandle {
  /** Usado por "Duplicar" en la tabla. Devuelve false
   * (con un toast de error) si el tipo del movimiento no existe en esta
   * cuenta -- misma validación que fillFormFromRow en el vanilla. */
  fillFrom: (row: Movement) => boolean;
}

interface Props {
  account: AccountId;
  kind: AccountKind;
  currency: string;
  reportCurrency?: Currency;
  data: Movement[];
  allData?: Movement[];
  onSaved: () => void;
}

export const AddMovementForm = forwardRef<AddMovementFormHandle, Props>(function AddMovementForm(
  { account, kind, currency, reportCurrency, data, allData, onSaved },
  ref,
) {
  const tipos = TIPOS_PARA_ALTA[kind];
  const [fecha, setFecha] = useState(localISODateTime());
  const [tipo, setTipo] = useState(tipos[0]);
  const [concepto, setConcepto] = useState('');
  const [subconcepto, setSubconcepto] = useState('');
  const [total, setTotal] = useState('');
  const [formCurrency, setFormCurrency] = useState<Currency | undefined>(reportCurrency);
  const conceptoRef = useRef<HTMLInputElement>(null);
  const showToast = useToast();
  const trimmedConcepto = concepto.trim();

  useEffect(() => {
    setFecha(localISODateTime());
    setTipo(TIPOS_PARA_ALTA[kind][0]);
    setConcepto('');
    setSubconcepto('');
    setTotal('');
    setFormCurrency(reportCurrency);
  }, [account, kind, reportCurrency]);

  useImperativeHandle(
    ref,
    () => ({
      fillFrom(row) {
        const tipo = kind === 'CASH' && row.Tipo === 'Transferencia' && !isLinkedTransfer(row)
          ? 'Gasto'
          : row.Tipo;
        if (!tipos.includes(tipo)) {
          showToast('Ese tipo no está disponible en esta cuenta', 'err');
          return false;
        }
        setTipo(tipo);
        setConcepto(row.Concepto);
        setSubconcepto(row.Subconcepto ?? '');
        setTotal(String(row.Total));
        setFormCurrency(row.Moneda ?? reportCurrency);
        setFecha(localISODateTime());
        conceptoRef.current?.focus();
        return true;
      },
    }),
    [tipos, showToast, reportCurrency, kind],
  );

  async function handleSubmit() {
    if (!fecha) {
      showToast('Introduce una fecha', 'err');
      return;
    }
    if (!trimmedConcepto) {
      showToast('Introduce un concepto', 'err');
      return;
    }
    const totalNum = parseDecimal(total);
    if (!isValidMovementAmount(totalNum, tipo)) {
      showToast('Introduce un importe válido (0 = pérdida total en cobro de apuesta)', 'err');
      return;
    }
    try {
      const body = await addMovement(account, {
        fecha, tipo, concepto: trimmedConcepto, total: totalNum,
        subconcepto: subconcepto.trim() || null,
        ...(formCurrency ? { currency: formCurrency } : {}),
      });
      if (!body.ok) {
        showToast(body.error || 'Error al guardar', 'err');
        return;
      }
      showToast(`Guardado · Saldo: ${money(body.saldo, formCurrency ?? currency)}`, 'ok');
      setFecha(localISODateTime());
      setTipo(tipos[0]);
      setConcepto('');
      setSubconcepto('');
      setTotal('');
      setFormCurrency(reportCurrency);
      onSaved();
    } catch {
      showToast('Error de conexión', 'err');
    }
  }

  function suggestionData(): Movement[] {
    if (!reportCurrency) return data;
    return (allData ?? data).filter((row) => row.Moneda === (formCurrency ?? reportCurrency));
  }

  function conceptSuggestions(query: string) {
    return rankConcepts(candidatesForTipo(suggestionData(), tipo, null, kind), query);
  }

  function subconceptSuggestions(query: string) {
    const ranked = rankConcepts(candidatesForSubconcept(suggestionData(), trimmedConcepto, null, tipo, kind), query);
    if (tipo === 'Apuestas' && !query.trim()) {
      const next = suggestNextApuestaSubconcept(suggestionData(), trimmedConcepto);
      if (next && !ranked.some((r) => r.concepto === next.concepto)) return [next, ...ranked];
    }
    return ranked;
  }

  const hint = kind === 'CASH' && (tipo === 'Gasto' || tipo === 'Devolución') ? '' : tipoHint(tipo, kind);
  return (
    <div className="form-body">
      <div className="fg date-time-form-field">
        <label>Fecha y hora</label>
        <DateTimeField className="date-input" value={fecha} onChange={setFecha} />
      </div>
      <div className="fg">
        <label>Tipo</label>
        <select value={tipo} onChange={(e) => {
          setTipo(e.target.value);
        }}>
          {tipos.map((t) => (
            <option key={t} value={t}>
              {displayTipo(t)}
            </option>
          ))}
        </select>
      </div>
      {hint && <p className="mov-type-hint" aria-live="polite">{hint}</p>}
      <div className="fg full">
        <label>Concepto</label>
        <ConceptAutocomplete
          ref={conceptoRef}
          value={concepto}
          onChange={(value) => {
            if (value.trim() !== trimmedConcepto) setSubconcepto('');
            setConcepto(value);
          }}
          suggestions={conceptSuggestions}
          placeholder="Empieza a escribir…"
          onEnterWithMeta={handleSubmit}
        />
      </div>
      <div className="fg full">
        <label>Subconcepto <span className="muted">(opcional)</span></label>
        <ConceptAutocomplete
          value={subconcepto}
          onChange={setSubconcepto}
          suggestions={subconceptSuggestions}
          placeholder="Busca un subconcepto…"
        />
      </div>
      {reportCurrency && (
        <div className="fg">
          <label htmlFor="add-movement-currency">Divisa</label>
          <select id="add-movement-currency" value={formCurrency ?? reportCurrency}
            onChange={(e) => setFormCurrency(e.target.value as Currency)}>
            <option value="EUR">EUR</option>
            <option value="USD">USD</option>
          </select>
        </div>
      )}
      <div className="fg full">
        <label>Total ({formCurrency ?? currency})</label>
        <input type="text" inputMode="decimal" placeholder="0.00" value={total} onChange={(e) => setTotal(e.target.value)} />
      </div>
      <div className="fg full">
        <button type="button" className="btn btn-primary" style={{ width: '100%' }} onClick={handleSubmit}>
          Guardar
        </button>
      </div>
    </div>
  );
});
