import { useState } from 'react';
import { updateAccountView } from '../../api/client';
import type { AccountKind } from '../../api/types';
import { useToast } from '../../components/ToastContext';
import { defaultVisiblePanels, VIEW_PANELS } from './viewPanels';

interface Props {
  accountId: string;
  kind: AccountKind;
  visiblePanels?: string[] | null;
  onSaved: () => void;
}

export function ViewCustomizer({ accountId, kind, visiblePanels, onSaved }: Props) {
  const [selected, setSelected] = useState<string[]>(
    (visiblePanels ?? defaultVisiblePanels(kind)).filter((id) => VIEW_PANELS[kind].some((panel) => panel.id === id)),
  );
  const [saving, setSaving] = useState(false);
  const showToast = useToast();

  function toggle(panelId: string) {
    setSelected((current) => current.includes(panelId)
      ? current.filter((id) => id !== panelId)
      : [...current, panelId]);
  }

  async function save() {
    setSaving(true);
    try {
      const result = await updateAccountView(accountId, selected);
      if (!result.ok) {
        showToast(result.error || 'No se pudo guardar la vista', 'err');
        return;
      }
      showToast('Vista guardada', 'ok');
      onSaved();
    } catch {
      showToast('Error de conexión', 'err');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="view-customizer">
      <p className="view-customizer-copy">Elige qué paneles mostrar en esta cuenta. La cabecera y los movimientos siempre estarán visibles.</p>
      <div className="view-customizer-list-label">Paneles disponibles</div>
      <div className="view-customizer-options">
        {VIEW_PANELS[kind].map(({ id, label }) => (
          <label className="view-customizer-option" key={id}>
            <span>{label}</span>
            <input
              type="checkbox"
              checked={selected.includes(id)}
              onChange={() => toggle(id)}
              aria-label={label}
            />
          </label>
        ))}
      </div>
      <div className="modal-actions view-customizer-actions">
        <button
          className="btn btn-ghost view-customizer-reset"
          type="button"
          onClick={() => setSelected(defaultVisiblePanels(kind))}
          disabled={saving}
        >
          Restaurar predeterminada
        </button>
        <button className="btn btn-primary" type="button" onClick={save} disabled={saving}>
          {saving ? 'Guardando…' : 'Guardar'}
        </button>
      </div>
    </div>
  );
}