import { useEffect, useRef, useState } from 'react';
import { updateAccount, updateAccountTheme } from '../api/client';
import type { AccountSummary, Currency } from '../api/types';
import { DEFAULT_THEME_BY_KIND, type ThemeName } from '../styles/themes';
import { ThemePicker } from '../features/accounts/ThemePicker';
import { ViewCustomizer } from '../features/accounts/ViewCustomizer';
import { HeaderConsolidatedKpis } from './HeaderConsolidatedKpis';
import { AgentTokensPanel } from '../features/agent-access/AgentTokensPanel';
import { useToast } from './ToastContext';

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

interface Props {
  open: boolean;
  accounts: AccountSummary[] | null;
  selected: AccountSummary | null;
  onDataChanged: () => void;
  onConverted: (previousCurrency: Currency) => void;
  onClose: () => void;
}

type SectionKey = 'cuenta' | 'cuentas' | 'agentes';

const SECTIONS: { key: SectionKey; title: string }[] = [
  { key: 'cuenta', title: 'Cuenta' },
  { key: 'cuentas', title: 'KPIs generales' },
  { key: 'agentes', title: 'Agentes' },
];

export function SettingsPanel({ open, accounts, selected, onDataChanged, onConverted, onClose }: Props) {
  const [openSection, setOpenSection] = useState<SectionKey | null>('cuentas');
  const [convertingCurrency, setConvertingCurrency] = useState(false);
  const showToast = useToast();
  const panelRef = useRef<HTMLElement>(null);
  const closeRef = useRef(onClose);

  useEffect(() => {
    closeRef.current = onClose;
  });

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    panelRef.current?.focus();
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        closeRef.current();
        return;
      }
      if (event.key !== 'Tab' || !panelRef.current) return;
      const items = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      const active = document.activeElement;
      if (event.shiftKey && (active === first || !panelRef.current.contains(active))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (active === last || !panelRef.current.contains(active))) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      previous?.focus();
    };
  }, [open]);

  if (!open) return null;

  async function handleThemeChange(theme: ThemeName) {
    if (!selected) return;
    await updateAccountTheme(selected.id, theme);
    onDataChanged();
  }

  async function convertToMixed() {
    if (!selected || selected.currency === 'MIXED') return;
    if (!window.confirm(`¿Convertir «${selected.name}» a mixta EUR/USD? Los importes existentes seguirán en ${selected.currency}. El cambio es permanente.`)) return;
    setConvertingCurrency(true);
    try {
      const result = await updateAccount(selected.id, { currency: 'MIXED' });
      if (!result.ok) {
        showToast(result.error || 'No se pudo convertir la cuenta', 'err');
        return;
      }
      onConverted(selected.currency);
      onDataChanged();
      showToast('Cuenta convertida a mixta EUR/USD', 'ok');
    } catch {
      showToast('Error de conexión', 'err');
    } finally {
      setConvertingCurrency(false);
    }
  }

  return (
    <div
      className="settings-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        ref={panelRef}
        className="settings-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-panel-title"
        tabIndex={-1}
      >
        <header className="settings-panel-head">
          <h2 id="settings-panel-title">Ajustes</h2>
          <button
            className="btn-settings settings-panel-close"
            type="button"
            aria-label="Cerrar ajustes"
            onClick={onClose}
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </header>
        <div className="settings-panel-body">
          {SECTIONS.filter((section) => section.key !== 'cuenta' || selected).map(({ key, title }) => {
            const expanded = openSection === key;
            return (
              <section key={key} className="settings-section">
                <h3 className="settings-section-heading">
                  <button
                    type="button"
                    id={`settings-section-${key}`}
                    className="settings-section-toggle"
                    aria-expanded={expanded}
                    aria-controls={`settings-content-${key}`}
                    onClick={() => setOpenSection(expanded ? null : key)}
                  >
                    <span>{title}</span>
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="m7 10 5 5 5-5" />
                    </svg>
                  </button>
                </h3>
                {expanded && (
                  <div
                    id={`settings-content-${key}`}
                    className="settings-section-content"
                    role="region"
                    aria-labelledby={`settings-section-${key}`}
                  >
                    {key === 'cuenta' && selected && (
                      <>
                        <div className="settings-field">
                          <span className="settings-field-label">Divisa</span>
                          {selected.currency === 'MIXED' ? 'Mixta EUR/USD' : (
                            <>
                              <span>{selected.currency}</span>
                              <button type="button" className="btn btn-ghost btn-compact"
                                disabled={convertingCurrency} onClick={convertToMixed}>
                                Convertir a mixta EUR/USD
                              </button>
                            </>
                          )}
                        </div>
                        <div className="settings-field">
                          <span className="settings-field-label">Tema</span>
                          <ThemePicker
                            value={selected.theme ?? DEFAULT_THEME_BY_KIND[selected.kind]}
                            onChange={handleThemeChange}
                          />
                        </div>
                        <div className="settings-field">
                          <span className="settings-field-label">Vista</span>
                          <ViewCustomizer
                            key={selected.id}
                            accountId={selected.id}
                            kind={selected.kind}
                            visiblePanels={selected.visiblePanels}
                            onSaved={onDataChanged}
                          />
                        </div>
                      </>
                    )}
                    {key === 'cuentas' && <HeaderConsolidatedKpis />}
                    {key === 'agentes' && <AgentTokensPanel accounts={accounts ?? []} />}
                  </div>
                )}
              </section>
            );
          })}
        </div>
      </section>
    </div>
  );
}
