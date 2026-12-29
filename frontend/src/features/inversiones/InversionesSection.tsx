import type { Currency } from '../../api/types';
import type { AccountId, PortfolioReport } from '../../api/types';
import { InversionesBody } from './InversionesBody';

interface Props {
  account: AccountId;
  currency: string;
  reportCurrency?: Currency;
  report: PortfolioReport | null;
  onSaved: () => void;
}

export function InversionesSection({ account, currency, reportCurrency, report, onSaved }: Props) {
  if (!report) return null;

  return (
    <div className="section section-flush">
      <InversionesBody account={account} report={report} currency={currency} reportCurrency={reportCurrency} onSaved={onSaved} />
    </div>
  );
}
