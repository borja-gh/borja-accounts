import { useLayoutEffect, useRef, useState } from 'react';
import { fetchFxRate } from '../../api/client';
import type { Currency } from '../../api/types';
import { useToast } from '../../components/ToastContext';

interface Props {
  from: Currency;
  to: Currency;
  value: string;
  onChange: (value: string) => void;
}

export function ExchangeRateField(props: Props) {
  return <ExchangeRateInput key={`${props.from}:${props.to}`} {...props} />;
}

function ExchangeRateInput({ from, to, value, onChange }: Props) {
  const [loading, setLoading] = useState(false);
  const activeRequest = useRef<symbol | null>(null);
  const valueRef = useRef(value);
  const showToast = useToast();

  useLayoutEffect(() => () => { activeRequest.current = null; }, []);
  useLayoutEffect(() => { valueRef.current = value; }, [value]);

  async function consult() {
    const request = Symbol();
    const manualAtStart = value;
    activeRequest.current = request;
    setLoading(true);
    try {
      const body = await fetchFxRate(from, to);
      if (activeRequest.current !== request) return;
      if (!body.ok || body.rate == null) {
        showToast(body.error || `No se pudo consultar ${from}→${to}`, 'err');
        return;
      }
      if (valueRef.current !== manualAtStart) {
        showToast('Se ha conservado tu tipo introducido', 'ok');
        return;
      }
      onChange(String(body.rate));
      showToast(`Tipo ${from}→${to}: ${body.rate}`, 'ok');
    } catch {
      if (activeRequest.current === request) showToast('Error de conexión', 'err');
    } finally {
      if (activeRequest.current === request) {
        activeRequest.current = null;
        setLoading(false);
      }
    }
  }

  return (
    <div className="fg">
      <label>{`Tipo de cambio (1 ${from} = ? ${to})`}</label>
      <div className="fx-row">
        <input
          type="text"
          inputMode="decimal"
          placeholder="1.000000"
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
        <button type="button" className="btn btn-ghost btn-compact" disabled={loading} onClick={consult}>
          {loading ? 'Consultando…' : 'Consultar ahora'}
        </button>
      </div>
    </div>
  );
}
