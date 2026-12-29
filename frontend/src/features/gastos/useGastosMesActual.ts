import { useCallback, useEffect, useState } from 'react';
import { fetchGastosMesActual } from '../../api/client';
import type { Currency, GastosMesActualReport } from '../../api/types';

// gastos-mes-actual no acepta filtro de rango -- siempre es el mes en
// curso (ver domain/services/gastos.py), por eso no usa useRangeReport.
export function useGastosMesActual(cuenta: string, currency?: Currency) {
  const [report, setReport] = useState<GastosMesActualReport | null>(null);

  const reload = useCallback(() => {
    fetchGastosMesActual(cuenta, currency).then(setReport);
  }, [cuenta, currency]);

  useEffect(() => {
    reload();
  }, [reload]);

  return { report, reload };
}
