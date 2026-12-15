import type { Movement } from '../../api/types';
import { MonthRangeChip } from './MonthRangeChip';
import { YearPickerChip } from './YearPickerChip';
import { rangeOptions, type RangeOption } from './rangeOptions';
import type { RangeFilter } from './RangeFilter';

interface Props {
  data: Movement[];
  filter: RangeFilter;
  onChange: (filter: RangeFilter) => void;
  allLabel?: string;
  oneMonthLabel?: string;
  historicalAndRecentMonthsOnly?: boolean;
  aggregation?: 'mes' | 'año';
}

// Cada instancia controla el rango de su propio grupo de paneles.
export function RangeFilterBar({
  data,
  filter,
  onChange,
  allLabel = 'Todo',
  oneMonthLabel = 'Mes',
  historicalAndRecentMonthsOnly = false,
  aggregation = 'mes',
}: Props) {
  const now = new Date();
  const previousMonth = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const previousYm = `${previousMonth.getFullYear()}-${String(previousMonth.getMonth() + 1).padStart(2, '0')}`;
  const firstYear = data.reduce((year, movement) => Math.min(year, Number(movement.Fecha.slice(0, 4))), previousMonth.getFullYear());
  const lastYear = data.reduce((year, movement) => Math.max(year, Number(movement.Fecha.slice(0, 4))), now.getFullYear());
  const years = Array.from({ length: lastYear - firstYear + 1 }, (_, index) => String(firstYear + index));
  const yearly = aggregation === 'año';
  const quickYears = [now.getFullYear(), now.getFullYear() - 1];
  const options: RangeOption[] = yearly
    ? [
      { label: allLabel, type: 'all' },
      { label: 'Este año', type: 'year', year: quickYears[0] },
      { label: 'Año anterior', type: 'year', year: quickYears[1] },
    ]
    : historicalAndRecentMonthsOnly
      ? [
        { label: allLabel, type: 'all' },
        { label: oneMonthLabel, type: '1m' },
        { label: 'Mes anterior', type: 'custom', fromYm: previousYm, toYm: previousYm },
      ]
      : rangeOptions(data);

  return (
    <div className="filter-bar">
      {options.map(({ label, ...option }) => {
        const active = filter.type === option.type
          && filter.year === option.year
          && filter.fromYm === option.fromYm
          && filter.toYm === option.toYm;
        return (
          <button
            key={`${option.type}-${option.year ?? ''}`}
            className={`fbtn ${active ? 'active' : ''}`}
            onClick={() => onChange(option)}
          >
            {label}
          </button>
        );
      })}
      {yearly ? (
        <YearPickerChip
          key={filter.type}
          active={filter.type === 'year' && !quickYears.includes(filter.year ?? -1)}
          year={filter.year}
          years={years.map(Number)}
          onApply={(year) => onChange({ type: 'year', year })}
        />
      ) : historicalAndRecentMonthsOnly ? (
        <MonthRangeChip
          key={filter.type}
          active={filter.type === 'custom' && filter.fromYm !== previousYm}
          fromYm={filter.fromYm}
          singleMonth
          years={years}
          onApply={(month) => onChange({ type: 'custom', fromYm: month, toYm: month })}
        />
      ) : (
        <MonthRangeChip
          key={filter.type}
          active={filter.type === 'custom'}
          fromYm={filter.fromYm}
          toYm={filter.toYm}
          onApply={(fromYm, toYm) => onChange({ type: 'custom', fromYm, toYm })}
        />
      )}
    </div>
  );
}
