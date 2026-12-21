import { useCallback, useEffect, useState } from 'react';
import { fetchAccountKpis } from '../../api/client';
import type { Currency, AccountKpis, KpiPeriodFilter } from '../../api/types';

export function useAccountKpis(cuenta: string, period: KpiPeriodFilter, currency?: Currency) {
  const [kpi, setKpi] = useState<AccountKpis | null>(null);

  const reload = useCallback(() => {
    fetchAccountKpis(cuenta, period, currency).then(setKpi);
  }, [cuenta, period, currency]);

  useEffect(() => {
    reload();
  }, [reload]);

  return { kpi, reload };
}
