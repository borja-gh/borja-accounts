import { useEffect, useState } from 'react';
import { fetchPuntualSubconceptos, updatePuntualSubconceptos } from '../../api/client';
import type { PuntualSubconceptoEntry } from '../../api/types';
import { useToast } from '../../components/ToastContext';

interface Props {
  accountId: string;
  onSaved: () => void;
}

interface ConceptGroup {
  concepto: string;
  items: PuntualSubconceptoEntry[];
}

function groupByConcept(entries: PuntualSubconceptoEntry[]): ConceptGroup[] {
  const groups: ConceptGroup[] = [];
  for (const entry of entries) {
    const last = groups[groups.length - 1];
    if (last && last.concepto === entry.concepto) last.items.push(entry);
    else groups.push({ concepto: entry.concepto, items: [entry] });
  }
  return groups;
}

export function PuntualSubconceptosCustomizer({ accountId, onSaved }: Props) {
  const [entries, setEntries] = useState<PuntualSubconceptoEntry[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const showToast = useToast();

  useEffect(() => {
    let active = true;
    fetchPuntualSubconceptos(accountId)
      .then((report) => { if (active) setEntries(report.subconceptos); })
      .catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [accountId]);

  function toggle(entry: PuntualSubconceptoEntry) {
    setEntries((current) => current?.map((item) => item.concepto === entry.concepto && item.subconcepto === entry.subconcepto
      ? { ...item, puntual: !item.puntual }
      : item,
    ) ?? null);
  }

  async function save() {
    if (!entries) return;
    setSaving(true);
    try {
      const pairs = entries
        .filter((entry) => entry.puntual)
        .map((entry) => [entry.concepto, entry.subconcepto] as [string, string]);
      const result = await updatePuntualSubconceptos(accountId, pairs);
      if (!result.ok) {
        showToast(result.error || 'No se pudo guardar la lista de puntuales', 'err');
        return;
      }
      showToast('Subconceptos puntuales guardados', 'ok');
      onSaved();
    } catch {
      showToast('Error de conexión', 'err');
    } finally {
      setSaving(false);
    }
  }

  if (failed) return <p className="view-customizer-copy">No se pudieron cargar los subconceptos.</p>;
  if (entries === null) return <p className="view-customizer-copy">Cargando subconceptos…</p>;
  if (!entries.length) {
    return <p className="view-customizer-copy">Esta cuenta todavía no tiene subconceptos que marcar.</p>;
  }

  return (
    <div className="view-customizer">
      <p className="view-customizer-copy">
        Marca como puntual lo que ocurre una sola vez (un concierto, una escapada). Esos subconceptos
        desaparecen del desglose de gastos; los conceptos y los totales no cambian.
      </p>
      <div className="puntual-subconceptos-groups">
        {groupByConcept(entries).map((group) => (
          <div key={group.concepto}>
            <div className="view-customizer-list-label">{group.concepto}</div>
            <div className="view-customizer-options">
              {group.items.map((entry) => (
                <label className="view-customizer-option" key={entry.subconcepto}>
                  <span>{entry.subconcepto}</span>
                  <input
                    type="checkbox"
                    checked={entry.puntual}
                    onChange={() => toggle(entry)}
                    aria-label={`Puntual: ${entry.concepto} — ${entry.subconcepto}`}
                  />
                </label>
              ))}
            </div>
          </div>
        ))}
      </div>
      <div className="modal-actions view-customizer-actions">
        <button className="btn btn-primary" type="button" onClick={save} disabled={saving}>
          {saving ? 'Guardando…' : 'Guardar'}
        </button>
      </div>
    </div>
  );
}
