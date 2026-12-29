import { useEffect, useRef, useState } from 'react';
import { fetchCurrencyOptions, fetchInvestmentKpis, updateAccount, updateAccountTheme } from '../api/client';
import type { AccountCurrency, AccountSummary, Currency, CurrencyOptions, InvestmentKpis } from '../api/types';
import { money } from '../lib/format';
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
  const [currencyOptions, setCurrencyOptions] = useState<CurrencyOptions | null>(null);
  const [currencyOptionsError, setCurrencyOptionsError] = useState(false);
  const [optionsRetry, setOptionsRetry] = useState(0);
  const [pendingCurrency, setPendingCurrency] = useState<AccountCurrency | null>(null);
  const [investmentByCurrency, setInvestmentByCurrency] = useState<Record<Currency, InvestmentKpis | null> | null>(null);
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

  const availableSections = SECTIONS.filter((section) => section.key !== 'cuenta' || selected);
  const current = availableSections.some((section) => section.key === activeSection)
    ? activeSection
    : availableSections[0]?.key ?? 'cuentas';

  useEffect(() => {
    if (!open || current !== 'cuenta' || !selected) return;
    let active = true;
    setCurrencyOptions(null);
    setCurrencyOptionsError(false);
    setPendingCurrency(null);
    setInvestmentByCurrency(null);
    fetchCurrencyOptions(selected.id)
      .then((result) => {
        if (!active) return;
        if (result) setCurrencyOptions(result);
        else setCurrencyOptionsError(true);
      })
      .catch(() => { if (active) setCurrencyOptionsError(true); });
    return () => { active = false; };
  }, [open, current, selected?.id, selected?.currency, optionsRetry]);

  useEffect(() => {
    if (!open || current !== 'cuenta' || !selected || selected.currency !== 'MIXED' || selected.kind !== 'INVESTMENT') return;
    let active = true;
    Promise.all(
      (['EUR', 'USD'] as const).map((currency) =>
        fetchInvestmentKpis(selected.id, 'mes', currency).then((kpi) => [currency, kpi] as const).catch(() => [currency, null] as const),
      ),
    ).then((entries) => {
      if (active) setInvestmentByCurrency(Object.fromEntries(entries) as Record<Currency, InvestmentKpis | null>);
    });
    return () => { active = false; };
  }, [open, current, selected?.id, selected?.currency, selected?.kind]);

  if (!open) return null;

  async function handleThemeChange(theme: ThemeName) {
    if (!selected) return;
    await updateAccountTheme(selected.id, theme);
    onDataChanged();
  }

  async function applyCurrency(target: AccountCurrency) {
    if (!selected) return;
    const previous = selected.currency;
    setConvertingCurrency(true);
    try {
      const result = await updateAccount(selected.id, { currency: target });
      if (!result.ok) {
        showToast(result.error || 'No se pudo cambiar la divisa de la cuenta', 'err');
        return;
      }
      setPendingCurrency(null);
      if (target === 'MIXED' && previous !== 'MIXED') onConverted(previous);
      else if (target !== 'MIXED') onConverted(target);
      onDataChanged();
      showToast(target === 'MIXED' ? 'Cuenta convertida a mixta EUR/USD' : `Cuenta revertida a ${target}`, 'ok');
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
                  {selected.currency === 'MIXED' ? (
                    <>
                      <span>Mixta EUR/USD</span>
                      <div className="settings-currency-balances">
                        {(['EUR', 'USD'] as const).map((value) => (
                          <div key={value} className="settings-currency-balance">
                            <span>{value}</span>
                            <strong>{money(selected.balances[value], value)}</strong>
                            {selected.kind === 'INVESTMENT' && investmentByCurrency?.[value] && (
                              <small>
                                Caja {money(investmentByCurrency[value]!.caja, value)} · En carteras {money(investmentByCurrency[value]!.enCarteras, value)}
                              </small>
                            )}
                          </div>
                        ))}
                      </div>
                      {currencyOptions?.revertTo ? (
                        <button type="button" className="btn btn-ghost btn-compact"
                          disabled={convertingCurrency} onClick={() => setPendingCurrency(currencyOptions.revertTo!)}>
                          Revertir a {currencyOptions.revertTo}
                        </button>
                      ) : currencyOptions ? (
                        <p className="settings-currency-blocked">
                          Reversión no disponible{currencyOptions.blockedReason ? `: ${currencyOptions.blockedReason}` : '.'}
                        </p>
                      ) : currencyOptionsError ? (
                        <p className="settings-currency-blocked" role="alert">
                          No se pudieron cargar las opciones de divisa.{' '}
                          <button type="button" className="btn btn-ghost btn-compact" onClick={() => setOptionsRetry((value) => value + 1)}>
                            Reintentar
                          </button>
                        </p>
                      ) : (
                        <p className="settings-currency-blocked">Cargando opciones de divisa…</p>
                      )}
                    </>
                  ) : (
                    <>
                      <span>{selected.currency}</span>
                      {currencyOptionsError && (
                        <p className="settings-currency-blocked" role="alert">
                          No se pudieron cargar las opciones de divisa.{' '}
                          <button type="button" className="btn btn-ghost btn-compact" onClick={() => setOptionsRetry((value) => value + 1)}>
                            Reintentar
                          </button>
                        </p>
                      )}
                      <button type="button" className="btn btn-ghost btn-compact"
                        disabled={convertingCurrency || !currencyOptions} onClick={() => setPendingCurrency('MIXED')}>
                        Convertir a mixta EUR/USD
                      </button>
                    </>
                  )}
                  {pendingCurrency && currencyOptions && (
                    <div className="settings-currency-preview">
                      <h4>{pendingCurrency === 'MIXED' ? 'Convertir a mixta EUR/USD' : `Revertir a ${pendingCurrency}`}</h4>
                      <dl>
                        {(['EUR', 'USD'] as const).map((value) => (
                          <div key={value}>
                            <dt>{value}</dt>
                            <dd>
                              {money(currencyOptions.byCurrency[value].balance, value)}
                              {' '}· {currencyOptions.byCurrency[value].movementCount} movimientos
                              {' '}· {currencyOptions.byCurrency[value].holdingCount} lotes
                            </dd>
                          </div>
                        ))}
                      </dl>
                      {pendingCurrency === 'MIXED' ? (
                        <p>La moneda de los apuntes no cambia: los importes existentes conservan su divisa; solo se habilita la segunda divisa.</p>
                      ) : (
                        <p>Reversión: se retira la segunda divisa y la cuenta vuelve a {pendingCurrency}. La moneda de los apuntes no cambia: los importes existentes conservan su divisa.</p>
                      )}
                      {currencyOptions.blockedReason && (
                        <p className="settings-currency-blocked" role="alert">Motivo de bloqueo: {currencyOptions.blockedReason}</p>
                      )}
                      <div className="settings-currency-preview-actions">
                        <button type="button" className="btn btn-primary btn-compact"
                          disabled={convertingCurrency || Boolean(currencyOptions.blockedReason)}
                          onClick={() => applyCurrency(pendingCurrency)}>
                          Confirmar
                        </button>
                        <button type="button" className="btn btn-ghost btn-compact"
                          disabled={convertingCurrency} onClick={() => setPendingCurrency(null)}>
                          Cancelar
                        </button>
                      </div>
                    </div>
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
