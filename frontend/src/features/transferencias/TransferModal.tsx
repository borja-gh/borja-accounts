import { useEffect, useState } from 'react';
import { submitTransfer } from '../../api/client';
import type { AccountId, AccountSummary, Currency } from '../../api/types';
import { DateTimeField } from '../../components/DateTimeField';
import { useToast } from '../../components/ToastContext';
import { money, localISODateTime } from '../../lib/format';
import { parseDecimal } from '../../lib/math';
import { ExchangeRateField } from './ExchangeRateField';

interface Props {
  open: boolean;
  accounts: AccountSummary[];
  onClose: () => void;
  onSaved: () => void;
  initial?: {
    origen: AccountId;
    destino: AccountId;
    originCurrency?: Currency;
    destinationCurrency?: Currency;
  };
}

export function TransferModal({ open, accounts, onClose, onSaved, initial }: Props) {
  const [origen, setOrigen] = useState<AccountId>('');
  const [destino, setDestino] = useState<AccountId>('');
  const [originCurrency, setOriginCurrency] = useState<Currency | ''>('');
  const [destinationCurrency, setDestinationCurrency] = useState<Currency | ''>('');
  const [total, setTotal] = useState('');
  const [subconcepto, setSubconcepto] = useState('');
  const [exchangeRate, setExchangeRate] = useState('');
  const [fecha, setFecha] = useState(localISODateTime());
  const showToast = useToast();

  useEffect(() => {
    if (open) {
      setOrigen(initial?.origen ?? accounts[0]?.id ?? '');
      setDestino(initial?.destino ?? accounts[1]?.id ?? accounts[0]?.id ?? '');
      setOriginCurrency(initial?.originCurrency ?? '');
      setDestinationCurrency(initial?.destinationCurrency ?? '');
      setTotal('');
      setSubconcepto('');
      setExchangeRate('');
      setFecha(localISODateTime());
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose();
    }
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const cuentaOrigen = accounts.find((a) => a.id === origen);
  const cuentaDestino = accounts.find((a) => a.id === destino);
  const from = cuentaOrigen?.currency === 'MIXED' ? originCurrency : cuentaOrigen?.currency;
  const to = cuentaDestino?.currency === 'MIXED' ? destinationCurrency : cuentaDestino?.currency;
  const needsRate = from && to && from !== to;

  function handleDestinoChange(v: AccountId) {
    setDestino(v);
    setDestinationCurrency('');
    setExchangeRate('');
  }

  function handleOrigenChange(v: AccountId) {
    setOrigen(v);
    setOriginCurrency('');
    setExchangeRate('');
    if (v === destino && accounts.find((a) => a.id === v)?.currency !== 'MIXED') {
      const other = accounts.find((a) => a.id !== v);
      if (other) handleDestinoChange(other.id);
    }
  }

  async function handleSubmit() {
    const totalNum = parseDecimal(total);
    if (!totalNum || totalNum <= 0) {
      showToast('Introduce un importe válido', 'err');
      return;
    }
    if (!fecha) {
      showToast('Introduce una fecha', 'err');
      return;
    }
    if (!from || !to) {
      showToast('Elige la divisa del origen y del destino', 'err');
      return;
    }
    if (origen === destino && from === to) {
      showToast('Elige otro destino o una divisa distinta en la cuenta mixta', 'err');
      return;
    }
    let rateNum: number | undefined;
    if (needsRate) {
      rateNum = parseDecimal(exchangeRate);
      if (!rateNum || rateNum <= 0) {
        showToast(`Introduce el tipo de cambio ${from}→${to}`, 'err');
        return;
      }
    }
    try {
      const body = await submitTransfer({
        origen, destino, total: totalNum, fecha, exchangeRate: rateNum,
        subconcepto: subconcepto.trim() || null,
        ...(cuentaOrigen?.currency === 'MIXED' ? { originCurrency: from } : {}),
        ...(cuentaDestino?.currency === 'MIXED' ? { destinationCurrency: to } : {}),
      });
      if (!body.ok) {
        showToast(body.error || 'Error', 'err');
        return;
      }
      onClose();
      showToast(
        `Transferencia registrada · Saldo origen ${money(body.saldo_origen, from)} · Saldo destino ${money(body.saldo_destino, to)}`,
        'ok',
      );
      onSaved();
    } catch {
      showToast('Error de conexión', 'err');
    }
  }

  const totalNum = parseDecimal(total);
  const rateNum = parseDecimal(exchangeRate);
  const showPreview = needsRate && totalNum > 0 && rateNum > 0;

  return (
    <div className="overlay on">
      <div className="modal">
        <h3>⇄ Transferencia</h3>
        <div className="fg">
          <label htmlFor="transfer-origin">Origen</label>
          <select id="transfer-origin" value={origen} onChange={(e) => handleOrigenChange(e.target.value)}>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
        </div>
        {cuentaOrigen?.currency === 'MIXED' && (
          <div className="fg">
            <label htmlFor="transfer-origin-currency">Divisa de origen</label>
            <select id="transfer-origin-currency" value={originCurrency} onChange={(e) => {
              setOriginCurrency(e.target.value as Currency | '');
              setExchangeRate('');
            }}>
              <option value="">Selecciona la divisa</option>
              <option value="EUR">EUR</option>
              <option value="USD">USD</option>
            </select>
          </div>
        )}
        <div className="fg">
          <label htmlFor="transfer-destination">Destino</label>
          <select id="transfer-destination" value={destino} onChange={(e) => handleDestinoChange(e.target.value)}>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
        </div>
        {cuentaDestino?.currency === 'MIXED' && (
          <div className="fg">
            <label htmlFor="transfer-destination-currency">Divisa de destino</label>
            <select id="transfer-destination-currency" value={destinationCurrency} onChange={(e) => {
              setDestinationCurrency(e.target.value as Currency | '');
              setExchangeRate('');
            }}>
              <option value="">Selecciona la divisa</option>
              <option value="EUR">EUR</option>
              <option value="USD">USD</option>
            </select>
          </div>
        )}
        <div className="fg">
          <label>Importe{from ? ` (${from})` : ''}</label>
          <input type="text" inputMode="decimal" placeholder="0.00" value={total} onChange={(e) => setTotal(e.target.value)} />
        </div>
        <div className="fg">
          <label>Subconcepto <span className="muted">(opcional)</span></label>
          <input type="text" placeholder="Detalle compartido en origen y destino" value={subconcepto} onChange={(e) => setSubconcepto(e.target.value)} />
        </div>
        {from && to && needsRate && (
          <>
            <ExchangeRateField
              key={`${origen}:${from}:${destino}:${to}`}
              from={from}
              to={to}
              value={exchangeRate}
              onChange={setExchangeRate}
            />
            {showPreview && (
              <span className="hint-total">
                {money(totalNum, from)} → {money(totalNum * rateNum, to)}
                {' '}(1 {from} = {rateNum} {to}; se confirmará al pulsar Transferir)
              </span>
            )}
          </>
        )}
        <div className="fg">
          <label>Fecha y hora</label>
          <DateTimeField className="date-input" value={fecha} onChange={setFecha} />
        </div>
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" onClick={handleSubmit}>
            Transferir
          </button>
        </div>
      </div>
    </div>
  );
}
