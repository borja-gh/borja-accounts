import { useEffect, useState } from 'react';
import { fetchFxRate } from '../api/client';
import { money } from '../lib/format';
import type { AccountSummary } from '../api/types';

function totalsByCurrency(accounts: AccountSummary[]): [string, number][] {
  const totals = new Map<string, number>();
  for (const a of accounts) {
    totals.set(a.currency, (totals.get(a.currency) ?? 0) + a.saldo);
  }
  return [...totals.entries()];
}

export function Header({ accounts, onOpenTransfer, onOpenSettings }: {
  accounts: AccountSummary[] | null;
  onOpenTransfer: () => void;
  onOpenSettings: () => void;
}) {
  const totals = accounts ? totalsByCurrency(accounts) : [];
  const hasMultipleCurrencies = totals.length > 1;
  const [estimateCurrency, setEstimateCurrency] = useState<AccountSummary['currency']>('EUR');
  const [exchangeRate, setExchangeRate] = useState<number | null>(null);
  const [expanded, setExpanded] = useState(true);

  useEffect(() => {
    if (!hasMultipleCurrencies) {
      setExchangeRate(null);
      return;
    }
    setExchangeRate(null);
    let active = true;
    const source = estimateCurrency === 'EUR' ? 'USD' : 'EUR';
    fetchFxRate(source, estimateCurrency)
      .then((result) => {
        if (active) setExchangeRate(result.ok && typeof result.rate === 'number' ? result.rate : null);
      })
      .catch(() => {
        if (active) setExchangeRate(null);
      });
    return () => { active = false; };
  }, [estimateCurrency, hasMultipleCurrencies]);

  const estimatedTotal = hasMultipleCurrencies && exchangeRate !== null && accounts
    ? accounts.reduce(
        (total, account) => total + account.saldo * (account.currency === estimateCurrency ? 1 : exchangeRate),
        0,
      )
    : null;

  return (
    <header className="header">
      <div className="brand">
        <svg className="mark" viewBox="0 0 32 32" aria-hidden="true">
          <rect width="32" height="32" rx="8" fill="currentColor" />
          <text x="16" y="22" textAnchor="middle" fontFamily="Geist,system-ui,sans-serif" fontSize="15" fontWeight="700" fill="#fff">
            C
          </text>
        </svg>
        <h1>Cuentas</h1>
      </div>
      <div className="spacer" />
      <button
        className="btn btn-ghost btn-compact"
        type="button"
        aria-label={`${expanded ? 'Reducir' : 'Expandir'} resumen de todas las cuentas`}
        aria-expanded={expanded}
        aria-controls="all-accounts-summary"
        onClick={() => setExpanded((current) => !current)}
      >
        <span aria-hidden="true">{expanded ? '−' : '+'}</span> Todas las cuentas
      </button>
      {accounts && accounts.length >= 2 && (
        <button className="btn-transfer" onClick={onOpenTransfer}>
          ⇄ Transferencia
        </button>
      )}
      <button
        className="btn-settings"
        type="button"
        aria-label="Ajustes"
        aria-haspopup="dialog"
        onClick={onOpenSettings}
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <circle cx="12" cy="12" r="3" />
          <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z" />
        </svg>
      </button>
      <div className="header-summary" id="all-accounts-summary" hidden={!expanded}>
        <div className="patrimonio-pill">
          {accounts ? (
            <>
              <span className="patrimonio-totals">
                {totals.map(([currency, total]) => (
                  <span key={currency} className="patrimonio-total">
                    Total {currency} <b>{money(total, currency)}</b>
                  </span>
                ))}
              </span>
              {hasMultipleCurrencies && (
                <span className="patrimonio-estimate">
                  <span>Capital estimado en</span>
                  <span className="estimate-seg" role="group" aria-label="Divisa del capital estimado">
                    {(['EUR', 'USD'] as const).map((value) => (
                      <button
                        key={value}
                        type="button"
                        className={`estimate-seg-btn ${estimateCurrency === value ? 'active' : ''}`}
                        aria-pressed={estimateCurrency === value}
                        onClick={() => setEstimateCurrency(value)}
                      >
                        {value}
                      </button>
                    ))}
                  </span>
                  <b>{estimatedTotal === null ? '—' : money(estimatedTotal, estimateCurrency)}</b>
                </span>
              )}
              {accounts.length > 0 && (
                <span className="patrimonio-accounts">
                  {accounts.map((a) => (
                    <span key={a.id} className="patrimonio-account">
                      {a.name} {money(a.saldo, a.currency)}
                    </span>
                  ))}
                </span>
              )}
            </>
          ) : (
            '—'
          )}
        </div>
      </div>
    </header>
  );
}
