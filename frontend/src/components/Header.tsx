import { useEffect, useState } from 'react';
import { fetchFxRate } from '../api/client';
import { money } from '../lib/format';
import type { AccountSummary, Currency } from '../api/types';

function balances(account: AccountSummary): [Currency, number][] {
  return account.currency === 'MIXED'
    ? [['EUR', account.balances.EUR], ['USD', account.balances.USD]]
    : [[account.currency, account.saldo]];
}

function totalsByCurrency(accounts: AccountSummary[]): [Currency, number][] {
  const totals = new Map<Currency, number>();
  for (const a of accounts) {
    for (const [currency, saldo] of balances(a)) {
      totals.set(currency, (totals.get(currency) ?? 0) + saldo);
    }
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
  const [estimateCurrency, setEstimateCurrency] = useState<Currency>('EUR');
  const [quote, setQuote] = useState<{ currency: Currency; rate: number } | null>(null);
  const [expanded, setExpanded] = useState(true);

  useEffect(() => {
    if (!hasMultipleCurrencies) return;
    let active = true;
    const source = estimateCurrency === 'EUR' ? 'USD' : 'EUR';
    fetchFxRate(source, estimateCurrency)
      .then((result) => {
        if (active) setQuote(result.ok && typeof result.rate === 'number' ? { currency: estimateCurrency, rate: result.rate } : null);
      })
      .catch(() => {
        if (active) setQuote(null);
      });
    return () => { active = false; };
  }, [estimateCurrency, hasMultipleCurrencies]);

  const estimatedTotal = hasMultipleCurrencies && quote?.currency === estimateCurrency
    ? totals.reduce(
        (total, [currency, saldo]) => total + saldo * (currency === estimateCurrency ? 1 : quote.rate),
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
      {accounts && (accounts.length >= 2 || accounts.some((a) => a.currency === 'MIXED')) && (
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
                      {a.name} {balances(a).map(([currency, saldo]) => money(saldo, currency)).join(' · ')}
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
