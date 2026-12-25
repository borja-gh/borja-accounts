import type { AccountSummary, Currency } from '../../api/types';
import { money } from '../../lib/format';

interface Props {
  account: Extract<AccountSummary, { currency: 'MIXED' }>;
  currency: Currency;
  onChange: (currency: Currency) => void;
  onConvertCurrency?: () => void;
}

export function AccountCurrencySelector({ account, currency, onChange, onConvertCurrency }: Props) {
  return (
    <div className="account-currency-selector-row">
      <div className="estimate-seg" role="group" aria-label="Divisa de la cuenta">
        {(['EUR', 'USD'] as const).map((value) => (
          <button
            key={value}
            type="button"
            className={`estimate-seg-btn ${currency === value ? 'active' : ''}`}
            aria-pressed={currency === value}
            onClick={() => onChange(value)}
          >
            {value} · {money(account.balances[value], value)}
          </button>
        ))}
      </div>
      {onConvertCurrency && (
        <button type="button" className="btn btn-ghost btn-compact" onClick={onConvertCurrency}>
          Cambiar divisa
        </button>
      )}
    </div>
  );
}
