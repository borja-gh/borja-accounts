import type { RankingMode } from '../../api/types';

export function RankingModeToggle({
  mode,
  onChange,
  btnClass,
  mediaLabel = 'Media/mes',
}: {
  mode: RankingMode;
  onChange: (mode: RankingMode) => void;
  btnClass: string;
  mediaLabel?: string;
}) {
  return (
    <div className="filter-bar">
      <button className={`fbtn ${btnClass} ${mode === 'media' ? 'active' : ''}`} onClick={() => onChange('media')}>
        {mediaLabel}
      </button>
      <button className={`fbtn ${btnClass} ${mode === 'total' ? 'active' : ''}`} onClick={() => onChange('total')}>
        Total
      </button>
    </div>
  );
}
