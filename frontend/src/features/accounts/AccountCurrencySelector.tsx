import type { AccountSummary, Currency } from '../../api/types';
import { money } from '../../lib/format';

interface Props {
  account: Extract<AccountSummary, { currency: 'MIXED' }>;
  currency: Currency;
  onChange: (currency: Currency) => void;
}

export function AccountCurrencySelector({ account, currency, onChange }: Props) {
  return (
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
  );
}
