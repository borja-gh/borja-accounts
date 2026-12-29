import { useCallback, useEffect, useState } from 'react';
import { fetchInvestmentKpis } from '../../api/client';
import type { Currency, InvestmentKpis, KpiPeriod } from '../../api/types';

export function useInvestmentKpis(cuenta: string, period: KpiPeriod, currency?: Currency) {
  const [kpi, setKpi] = useState<InvestmentKpis | null>(null);

  const reload = useCallback(() => {
    fetchInvestmentKpis(cuenta, period, currency).then(setKpi);
  }, [cuenta, period, currency]);

  useEffect(() => {
    reload();
  }, [reload]);

  return { kpi, reload };
}
