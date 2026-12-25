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
  { key: 'cuentas', title: 'KPIs generales' },
  { key: 'cuenta', title: 'Cuenta' },
  { key: 'agentes', title: 'Agentes' },
];

export function SettingsPanel({ open, accounts, selected, onDataChanged, onConverted, onClose }: Props) {
  const [activeSection, setActiveSection] = useState<SectionKey>('cuentas');
  const [convertingCurrency, setConvertingCurrency] = useState(false);
  const showToast = useToast();
  const panelRef = useRef<HTMLElement>(null);
  const closeRef = useRef(onClose);
  const tabRefs = useRef<Record<SectionKey, HTMLButtonElement | null>>({ cuenta: null, cuentas: null, agentes: null });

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

  const availableSections = SECTIONS.filter((section) => section.key !== 'cuenta' || selected);
  const current = availableSections.some((section) => section.key === activeSection)
    ? activeSection
    : availableSections[0]?.key ?? 'cuentas';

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

  function selectSection(key: SectionKey, focus = false) {
    setActiveSection(key);
    if (focus) tabRefs.current[key]?.focus();
  }

  function onTabKeyDown(event: React.KeyboardEvent<HTMLButtonElement>, index: number) {
    const enabled = availableSections.map((section) => section.key);
    let next = -1;
    if (event.key === 'ArrowRight' || event.key === 'ArrowDown') next = (index + 1) % enabled.length;
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') next = (index - 1 + enabled.length) % enabled.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = enabled.length - 1;
    if (next >= 0) {
      event.preventDefault();
      selectSection(enabled[next], true);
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
        <div className="settings-tabs" role="tablist" aria-label="Secciones de ajustes">
          {availableSections.map(({ key, title }, index) => (
            <button
              key={key}
              ref={(node) => { tabRefs.current[key] = node; }}
              type="button"
              role="tab"
              id={`settings-tab-${key}`}
              aria-selected={current === key}
              aria-controls={`settings-panel-${key}`}
              tabIndex={current === key ? 0 : -1}
              className={`settings-tab ${current === key ? 'is-active' : ''}`}
              onClick={() => selectSection(key)}
              onKeyDown={(event) => onTabKeyDown(event, index)}
            >
              {title}
            </button>
          ))}
        </div>
        <div className="settings-panel-body">
          <div
            id={`settings-panel-${current}`}
            className="settings-panel-content"
            role="tabpanel"
            aria-labelledby={`settings-tab-${current}`}
          >
            {current === 'cuentas' && <HeaderConsolidatedKpis />}
            {current === 'cuenta' && selected && (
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
            {current === 'agentes' && <AgentTokensPanel accounts={accounts ?? []} />}
          </div>
        </div>
      </section>
    </div>
  );
}
