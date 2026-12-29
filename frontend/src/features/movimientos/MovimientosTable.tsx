import type { AccountKind, Movement } from '../../api/types';
import { badgeClassForMovement, displayTipoForMovement, TIPOS_NEGATIVOS } from '../../domain/tipos';
import { CURRENCY_SUFFIX, fdt } from '../../lib/format';

interface Props {
  rows: Movement[];
  kind?: AccountKind;
  currency: string;
  showCurrency?: boolean;
  onFilterByConcept: (concepto: string) => void;
  onDuplicate?: (idx: number) => void;
  onEdit: (idx: number) => void;
  onDelete: (idx: number) => void;
}

// `rows` llega ya ordenado por searchedMovs() -- a diferencia del vanilla
// (que reordenaba también aquí), no se repite el sort porque el resultado
// observable es idéntico.
//
// Muestra el importe en la divisa nativa de la cuenta (money()). Una
// transferencia entrante entre cuentas de distinta divisa ya llega con el
// amount convertido al tipo de cambio introducido al registrarla (ver
// TransferBetweenAccountsUseCase) -- ya no hace falta forzar € en una
// cuenta USD como antes de que existiera esa conversión.
export function MovimientosTable({ rows, kind, currency, showCurrency = false, onFilterByConcept, onDuplicate, onEdit, onDelete }: Props) {
  if (!rows.length) {
    return (
      <div className="empty">
        Sin movimientos visibles. Revisa los filtros o registra actividad en esta cuenta.
      </div>
    );
  }
  const currencyLabel = showCurrency || !rows.some((row) => row.Moneda) ? '' : ` (${currency})`;
  return (
    <table className="movements-table">
      <thead>
        <tr>
          <th>Fecha</th>
          <th>Tipo</th>
          <th>Concepto</th>
          <th>Subconcepto</th>
          {showCurrency && <th>Divisa</th>}
          <th className="r">Importe{currencyLabel}</th>
          <th className="r">Saldo{currencyLabel}</th>
          <th className="r" aria-label="Acciones"></th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r, rowIndex) => {
          const denomination = r.Moneda ?? currency;
          const symbol = CURRENCY_SUFFIX[denomination] ?? denomination;
          const canAct = r.Tipo !== 'Saldo Inicial' && r._idx != null;
          // Inversión no mueve el saldo al abrir (ver ledger.py) -- ni
          // resta ni suma, así que no lleva signo.
          const isNeutral = r.Tipo === 'Inversión';
          const isNeg = !isNeutral && TIPOS_NEGATIVOS.has(r.Tipo);
          return (
            <tr key={r._idx ?? `synthetic-${rowIndex}-${r.Fecha}-${r.Concepto}-${r.Moneda ?? ''}-${r.Total}`}>
              <td className="nowrap date-cell">
                {fdt(r.Fecha)}
              </td>
              <td>
                <span className={`badge ${badgeClassForMovement(r, kind)}`}>{displayTipoForMovement(r, kind)}</span>
              </td>
              <td>
                <span className="concepto-click" title="Filtrar por este concepto" onClick={() => onFilterByConcept(r.Concepto)}>
                  {r.Concepto}
                </span>
              </td>
              <td>{r.Subconcepto ?? '—'}</td>
              {showCurrency && <td className="nowrap">{denomination}</td>}
              <td className={`r nowrap ${isNeutral ? '' : isNeg ? 'num-neg' : 'num-pos'}`}>{`${isNeutral ? '' : isNeg ? '-' : '+'}${r.Total.toFixed(2)}${symbol}`}</td>
              <td className="r nowrap saldo-cell">{`${r.Saldo.toFixed(2)}${symbol}`}</td>
              <td className="r movement-actions-cell">
                {canAct && (
                  <div className="row-actions">
                    {onDuplicate && !r.transferLinked && !r._linkedTransfer && !r.holdingManaged && (
                      <button className="btn btn-ghost btn-tiny" onClick={() => onDuplicate(r._idx!)}>
                        Duplicar
                      </button>
                    )}
                    {!r.holdingManaged && (
                      <button className="btn btn-ghost btn-tiny" onClick={() => onEdit(r._idx!)}>
                        Editar
                      </button>
                    )}
                    {!r.holdingManaged && (
                      <button className="btn btn-danger btn-tiny" onClick={() => onDelete(r._idx!)}>
                        Borrar
                      </button>
                    )}
                  </div>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
