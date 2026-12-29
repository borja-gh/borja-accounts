import { useCallback, useEffect, useRef, useState } from 'react';
import { Header } from './components/Header';
import { Tabs } from './components/Tabs';
import { ToastProvider } from './components/ToastContext';
import { fetchAccounts } from './api/client';
import type { AccountId, AccountSummary, Currency } from './api/types';
import { CashAccountView } from './features/cash/CashAccountView';
import { InvestmentAccountView } from './features/investment/InvestmentAccountView';
import { TransferModal } from './features/transferencias/TransferModal';
import { CreateAccountModal } from './features/accounts/CreateAccountModal';
import { AccountCurrencySelector } from './features/accounts/AccountCurrencySelector';
import { OnboardingEmptyState } from './components/OnboardingEmptyState';
import { SettingsPanel } from './components/SettingsPanel';
import type { AccountViewHandle } from './features/shared/viewHandle';
import { resolveTheme } from './styles/themes';
import './styles/app.css';

function App() {
  const [accounts, setAccounts] = useState<AccountSummary[] | null>(null);
  const [account, setAccount] = useState<AccountId | null>(null);
  const [accountCurrencies, setAccountCurrencies] = useState<Record<AccountId, Currency>>({});
  const [transferModalOpen, setTransferModalOpen] = useState(false);
  const [transferInitial, setTransferInitial] = useState<{ origen: AccountId; destino: AccountId; originCurrency: Currency; destinationCurrency: Currency } | null>(null);
  const [createAccountModalOpen, setCreateAccountModalOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const viewRef = useRef<AccountViewHandle>(null);

  const [loadError, setLoadError] = useState(false);

  const refreshAccounts = useCallback(() => {
    fetchAccounts()
      .then((list) => {
        setLoadError(false);
        setAccounts(list);
        setAccount((current) => (current && list.some((a) => a.id === current) ? current : (list[0]?.id ?? null)));
      })
      .catch(() => setLoadError(true));
  }, []);

  useEffect(() => {
    refreshAccounts();
  }, [refreshAccounts]);

  const selected = accounts?.find((a) => a.id === account) ?? null;
  const selectedCurrency = selected?.currency === 'MIXED' ? (accountCurrencies[selected.id] ?? 'EUR') : undefined;

  function changeCurrency(currency: Currency) {
    if (selected) setAccountCurrencies((current) => ({ ...current, [selected.id]: currency }));
  }

  useEffect(() => {
    if (!selected) return;
    const colors = resolveTheme(selected.theme, selected.kind);
    document.body.style.setProperty('--accent', colors.accent);
    document.body.style.setProperty('--accent-soft', colors.accentSoft);
    document.body.style.setProperty('--bg', colors.bg);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected?.kind, selected?.theme]);

  return (
    <ToastProvider>
      <Header
        accounts={accounts}
        onOpenTransfer={() => { setTransferInitial(null); setTransferModalOpen(true); }}
        onOpenSettings={() => setSettingsOpen(true)}
      />
      {accounts && (
        <Tabs
          accounts={accounts}
          account={account ?? ''}
          onChange={setAccount}
          onOpenNewAccount={() => setCreateAccountModalOpen(true)}
        />
      )}
      <main className="content">
        {!accounts && !loadError && (
          <div className="loading" role="status">
            Cargando cuentas…
          </div>
        )}
        {!accounts && loadError && (
          <div className="empty" role="alert">
            <p>
              No se pudo conectar con el servidor local. Comprueba que la terminal desde la que arrancaste la
              aplicación sigue en marcha y vuelve a intentarlo.
            </p>
            <button
              className="btn btn-primary"
              onClick={() => {
                setLoadError(false);
                refreshAccounts();
              }}
            >
              Reintentar
            </button>
          </div>
        )}
        {accounts && accounts.length === 0 && (
          <OnboardingEmptyState onCreateAccount={() => setCreateAccountModalOpen(true)} />
        )}
        {selected?.currency === 'MIXED' && selectedCurrency && (
          <div className="account-currency-selector">
            <AccountCurrencySelector
              account={selected}
              currency={selectedCurrency}
              onChange={changeCurrency}
              onConvertCurrency={() => {
                setTransferInitial({
                  origen: selected.id,
                  destino: selected.id,
                  originCurrency: selectedCurrency,
                  destinationCurrency: selectedCurrency === 'EUR' ? 'USD' : 'EUR',
                });
                setTransferModalOpen(true);
              }}
            />
          </div>
        )}
        {selected &&
          (selected.kind === 'CASH' ? (
            <CashAccountView
              key={`${selected.id}:${selected.currency}:${selectedCurrency ?? ''}`}
              account={selected}
              selectedCurrency={selectedCurrency}
              ref={viewRef}
              onDataChanged={refreshAccounts}
            />
          ) : (
            <InvestmentAccountView
              key={`${selected.id}:${selected.currency}:${selectedCurrency ?? ''}`}
              account={selected}
              selectedCurrency={selectedCurrency}
              ref={viewRef}
              onDataChanged={refreshAccounts}
            />
          ))}
      </main>
      <SettingsPanel
        open={settingsOpen}
        accounts={accounts}
        selected={selected}
        onDataChanged={refreshAccounts}
        onConverted={changeCurrency}
        onClose={() => setSettingsOpen(false)}
      />
      <TransferModal
        open={transferModalOpen}
        accounts={accounts ?? []}
        onClose={() => { setTransferModalOpen(false); setTransferInitial(null); }}
        onSaved={() => { setTransferModalOpen(false); setTransferInitial(null); viewRef.current?.refreshAll(); }}
        initial={transferInitial ?? undefined}
      />
      <CreateAccountModal
        open={createAccountModalOpen}
        onClose={() => setCreateAccountModalOpen(false)}
        onCreated={(created) => {
          refreshAccounts();
          setAccount(created.id);
          if (created.currency === 'MIXED') {
            setAccountCurrencies((current) => ({ ...current, [created.id]: created.balances.USD !== 0 ? 'USD' : 'EUR' }));
          }
        }}
      />
    </ToastProvider>
  );
}

export default App;
