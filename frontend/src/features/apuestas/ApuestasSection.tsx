import { useState } from 'react';
import { fetchApuestas } from '../../api/client';
import type { AccountId, Currency } from '../../api/types';
import type { RangeFilter } from '../filters/RangeFilter';
import { useRangeReport } from '../filters/useRangeReport';
import { ClosePositionModal, type ClosePositionRequest } from '../positions/ClosePositionModal';
import { ApuestasBody } from './ApuestasBody';

interface Props {
  account: AccountId;
  filter: RangeFilter;
  currency: Currency;
  reportCurrency?: Currency;
  reloadToken: number;
  onDataChanged: () => void;
}

// El filtro de rango se gestiona en CashAccountView y es independiente de
// los rangos de los demás paneles.
export function ApuestasSection({ account, filter, currency, reportCurrency, reloadToken, onDataChanged }: Props) {
  const { report } = useRangeReport((f) => fetchApuestas(account, f, reportCurrency), filter, [account, reportCurrency, reloadToken]);
  const [closing, setClosing] = useState<ClosePositionRequest | null>(null);

  if (!report) return null;

  return (
    <div className="section section-flush">
      <ApuestasBody report={report} currency={currency} onClosePosition={setClosing} />

      <ClosePositionModal
        account={account}
        request={closing}
        currency={currency}
        reportCurrency={reportCurrency}
        onClose={() => setClosing(null)}
        onSaved={onDataChanged}
      />
    </div>
  );
}
