import { useEffect, useRef, useState } from 'react';

/** Chip de rango por año: popover con selector de año y Aplicar, igual que
 * MonthRangeChip en modo mes único. */
export function YearPickerChip({ active, year, years, onApply }: {
  active: boolean;
  year?: number;
  years: number[];
  onApply: (year: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(year ?? years[years.length - 1] ?? new Date().getFullYear());
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: MouseEvent) {
      if (wrapRef.current && !wrapRef.current.contains(event.target as Node)) setOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') setOpen(false);
    }
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div className="range-popover-wrap" ref={wrapRef}>
      <button
        className={`fbtn ${active ? 'active' : ''}`}
        aria-expanded={open}
        onClick={() => {
          if (open) { setOpen(false); return; }
          setDraft(year ?? years[years.length - 1] ?? new Date().getFullYear());
          setOpen(true);
        }}
      >
        {active && year ? String(year) : 'Elegir año'}
      </button>
      {open && (
        <div className="range-popover">
          <div className="range-popover-row">
            <label>Año</label>
            <select aria-label="Año" value={draft} onChange={(event) => setDraft(Number(event.target.value))}>
              {years.map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </div>
          <div className="range-popover-actions">
            <button className="btn btn-ghost btn-compact" onClick={() => setOpen(false)}>Cancelar</button>
            <button className="btn btn-primary btn-compact" onClick={() => { onApply(draft); setOpen(false); }}>Aplicar</button>
          </div>
        </div>
      )}
    </div>
  );
}