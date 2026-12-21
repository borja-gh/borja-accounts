import { useEffect, useId, useState } from 'react';
import { editMovement } from '../../api/client';
import type { AccountId, AccountKind, Movement } from '../../api/types';
import { TIPOS_POR_KIND, displayTipo } from '../../domain/tipos';
import { isValidMovementAmount, parseDecimal } from '../../lib/math';
import { localDateTimeInputValue, money } from '../../lib/format';
import { useToast } from '../../components/ToastContext';
import { candidatesForSubconcept, candidatesForTipo, rankConcepts } from './autocomplete';
import { ConceptAutocomplete } from './ConceptAutocomplete';
import { DateTimeField } from '../../components/DateTimeField';

interface Props {
  row: Movement | null;
  account: AccountId;
  kind: AccountKind;
  currency: string;
  data: Movement[];
  onClose: () => void;
  onSaved: () => void;
}

export function EditMovementModal({ row, account, kind, currency, data, onClose, onSaved }: Props) {
  const idx = row?._idx ?? null;
  const typeId = useId();
  const [tipo, setTipo] = useState('');
  const [concepto, setConcepto] = useState('');
  const [subconcepto, setSubconcepto] = useState('');
  const [total, setTotal] = useState('');
  const [fecha, setFecha] = useState('');
  const showToast = useToast();

  useEffect(() => {
    if (row) {
      setTipo(row.Tipo);
      setConcepto(row.Concepto);
      setSubconcepto(row.Subconcepto ?? '');
      setTotal(String(row.Total));
      setFecha(localDateTimeInputValue(row.Fecha));
    }
  }, [row]);

  useEffect(() => {
    if (idx == null) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose();
    }
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [idx, onClose]);

  if (idx == null || !row || row.Tipo === 'Saldo Inicial') return null;

  const allowedTypes = row._linkedTransfer || row.Tipo === 'Transferencia'
    ? [row.Tipo]
    : TIPOS_POR_KIND[kind].filter((type) => type !== 'Transferencia');

  async function handleSubmit() {
    if (!row || idx == null) return;
    const trimmedConcepto = concepto.trim();
    if (!trimmedConcepto) {
      showToast('Introduce un concepto', 'err');
      return;
    }
    const totalNum = parseDecimal(total);
    if (!isValidMovementAmount(totalNum, tipo)) {
      showToast('Introduce un importe válido (0 = pérdida total en cobro de apuesta)', 'err');
      return;
    }
    if (!fecha) {
      showToast('Introduce una fecha', 'err');
      return;
    }
    try {
      const body = await editMovement(account, {
        idx,
        tipo,
        ...(concepto !== row.Concepto && { concepto: trimmedConcepto }),
        ...(subconcepto !== (row.Subconcepto ?? '') && { subconcepto: subconcepto.trim() || null }),
        ...(total !== String(row.Total) && { total: totalNum }),
        ...(fecha !== localDateTimeInputValue(row.Fecha) && { fecha }),
      }, row._etag);
      if (!body.ok) {
        showToast(body.error || 'Error al editar', 'err');
        return;
      }
      onClose();
      showToast(`Actualizado · Saldo: ${money(body.saldo, currency)}`, 'ok');
      onSaved();
    } catch {
      showToast('Error de conexión', 'err');
    }
  }

  return (
    <div className="overlay on">
      <div className="modal">
        <h3>Editar movimiento</h3>
        <div className="fg">
          <label>Fecha y hora</label>
          <DateTimeField className="date-input" value={fecha} onChange={setFecha} />
        </div>
        <div className="fg">
          <label htmlFor={typeId}>Tipo</label>
          <select id={typeId} value={tipo} disabled={allowedTypes.length === 1} onChange={(e) => setTipo(e.target.value)}>
            {allowedTypes.map((t) => (
              <option key={t} value={t}>
                {displayTipo(t)}
              </option>
            ))}
          </select>
        </div>
        <div className="fg">
          <label>Concepto</label>
          <ConceptAutocomplete
            value={concepto}
            onChange={setConcepto}
            suggestions={(q) => rankConcepts(candidatesForTipo(data, tipo, idx), q)}
            placeholder="Descripción"
            onEnterWithMeta={handleSubmit}
          />
        </div>
        <div className="fg">
          <label>Subconcepto (opcional)</label>
          <ConceptAutocomplete
            value={subconcepto}
            onChange={setSubconcepto}
            suggestions={(q) => rankConcepts(candidatesForSubconcept(data, concepto, idx, tipo), q)}
            placeholder="Busca un subconcepto…"
          />
        </div>
        <div className="fg">
          <label>Total ({currency})</label>
          <input type="text" inputMode="decimal" placeholder="0.00" value={total} onChange={(e) => setTotal(e.target.value)} />
        </div>
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" onClick={handleSubmit}>
            Guardar cambios
          </button>
        </div>
      </div>
    </div>
  );
}
