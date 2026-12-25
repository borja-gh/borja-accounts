import { useMemo, useRef, useState } from 'react';
import { deleteMovement } from '../../api/client';
import type { AccountId, AccountKind, Currency, Movement } from '../../api/types';
import { useToast } from '../../components/ToastContext';
import { fd, money } from '../../lib/format';
import { AddMovementForm, type AddMovementFormHandle } from './AddMovementForm';
import { EditMovementModal } from './EditMovementModal';
import { MovimientosSearch } from './MovimientosSearch';
import { MovimientosTable } from './MovimientosTable';
import { MovementTotalPanel } from './MovementTotalPanel';
import './movimientos.css';
import { displayTipoForMovement, isLinkedTransfer } from '../../domain/tipos';
import { EMPTY_SEARCH, isSearchActive, searchedMovs, type MovSearch } from './search';

interface Props {
  account: AccountId;
  kind: AccountKind;
  currency: string;
  data: Movement[];
  allData?: Movement[];
  reportCurrency?: Currency;
  visiblePanels: string[];
  onDataChanged: () => void;
}

export function MovimientosSection({ account, kind, currency, data, allData, reportCurrency, visiblePanels, onDataChanged }: Props) {
  const [search, setSearch] = useState<MovSearch>(EMPTY_SEARCH);
  const [viewCurrency, setViewCurrency] = useState<'all' | Currency>('all');
  const jointView = reportCurrency !== undefined && allData !== undefined;
  const source = useMemo(() => {
    if (!jointView) return data;
    return viewCurrency === 'all' ? allData! : allData!.filter((row) => row.Moneda === viewCurrency);
  }, [jointView, allData, data, viewCurrency]);
  const [editingMovement, setEditingMovement] = useState<Movement | null>(null);
  const formRef = useRef<AddMovementFormHandle>(null);
  const formSectionRef = useRef<HTMLDivElement>(null);
  const showToast = useToast();

  const movs = searchedMovs(source, search, kind);
  const countLabel = isSearchActive(search) ? `${movs.length} resultado(s)` : 'Últimos 20';
  const canAddMovement = visiblePanels.includes('add_movement');
  const canShowMovementTotal = kind === 'CASH' && visiblePanels.includes('movement_total');
  const hasSidePanels = canAddMovement || canShowMovementTotal;

  function afterMutation() {
    onDataChanged();
  }

  function handleDuplicate(idx: number) {
    const row = source.find((r) => r._idx === idx);
    if (!row || row.Tipo === 'Saldo Inicial' || row.holdingManaged || row.transferLinked || row._linkedTransfer) return;
    if (formRef.current?.fillFrom(row)) {
      showToast('Duplicado en el formulario · revisa y guarda', 'ok');
      formSectionRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' });
    }
  }

  async function handleDelete(idx: number) {
    const row = source.find((item) => item._idx === idx);
    if (!row || row.Tipo === 'Saldo Inicial' || row.holdingManaged) return;
    const denomination = row.Moneda ?? currency;
    const message = `¿Borrar este movimiento?\n\n${fd(row.Fecha)} · ${displayTipoForMovement(row, kind)} · ${row.Concepto} · ${money(row.Total, denomination)}${isLinkedTransfer(row) ? '\n\nSi es una transferencia, se borrarán las dos patas.' : ''}`;
    if (!window.confirm(message)) return;
    try {
      const result = await deleteMovement(account, idx, row._etag);
      if (!result.ok) {
        showToast(result.error || 'Error al borrar', 'err');
        return;
      }
      showToast(`Borrado · Saldo: ${money(result.saldo, denomination)}`, 'ok');
      afterMutation();
    } catch {
      showToast('Error de conexión', 'err');
    }
  }

  return (
    <div className={`bottom-grid ${hasSidePanels ? 'has-side-panels' : ''}`}>
      <div className="section section-raised">
        <div className="section-head">
          <span className="section-title">
            Movimientos · <span className="mov-count">{countLabel}</span>
          </span>
        </div>
        {jointView && (
          <div className="mov-view-currency" role="group" aria-label="Divisa de la vista de movimientos">
            {(['all', 'EUR', 'USD'] as const).map((option) => (
              <button
                key={option}
                type="button"
                className={`fbtn ${viewCurrency === option ? 'active' : ''}`}
                aria-pressed={viewCurrency === option}
                onClick={() => setViewCurrency(option)}
              >
                {option === 'all' ? 'Todas' : option}
              </button>
            ))}
          </div>
        )}
        <MovimientosSearch kind={kind} data={source} search={search} onChange={setSearch} />
        <div className="table-scroll table-scroll-y">
          <MovimientosTable
            rows={movs}
            kind={kind}
            currency={currency}
            showCurrency={jointView}
            onFilterByConcept={(concepto) => setSearch((s) => ({ ...s, concepto }))}
            onDuplicate={canAddMovement ? handleDuplicate : undefined}
            onEdit={(idx) => setEditingMovement(source.find((row) => row._idx === idx) ?? null)}
            onDelete={handleDelete}
          />
        </div>
      </div>

      {hasSidePanels && (
        <div className="movement-side-panels">
          {canAddMovement && (
            <div className="section section-raised" ref={formSectionRef}>
              <div className="section-head">
                <span className="section-title">Añadir movimiento</span>
              </div>
              <AddMovementForm ref={formRef} account={account} kind={kind} currency={currency} reportCurrency={reportCurrency} data={data} allData={allData} onSaved={afterMutation} />
            </div>
          )}
          {canShowMovementTotal && (
            <MovementTotalPanel account={account} kind={kind} currency={currency} data={data} />
          )}
        </div>
      )}

      <EditMovementModal
        row={editingMovement}
        account={account}
        kind={kind}
        currency={currency}
        reportCurrency={reportCurrency}
        data={allData ?? data}
        onClose={() => setEditingMovement(null)}
        onSaved={afterMutation}
      />
    </div>
  );
}
