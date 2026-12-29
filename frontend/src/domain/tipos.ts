import type { AccountKind, Movement } from '../api/types';

export const TIPOS_NEGATIVOS = new Set(['Gasto', 'Apuestas', 'Transferencia']);

export const TIPOS_POR_KIND: Record<AccountKind, string[]> = {
  CASH: ['Gasto', 'Devolución', 'Ingreso', 'Nómina', 'Apuestas', 'Apuestas_r', 'Transferencia'],
  INVESTMENT: ['Gasto', 'Ingreso', 'Inversión', 'Inversión_r', 'Transferencia'],
};

export const TIPOS_PARA_ALTA: Record<AccountKind, string[]> = {
  CASH: TIPOS_POR_KIND.CASH.filter((tipo) => tipo !== 'Transferencia'),
  INVESTMENT: TIPOS_POR_KIND.INVESTMENT,
};

const BADGE_MAP: Record<string, string> = {
  Gasto: 'gasto',
  Ingreso: 'ingreso',
  Nómina: 'nomina',
  Devolución: 'devolucion',
  Apuestas: 'apuestas',
  Apuestas_r: 'apuestasr',
  Inversión: 'inversion',
  Inversión_r: 'inversionr',
  Transferencia: 'transferencia',
  'Saldo Inicial': 'saldo',
};

export function badgeClass(tipo: string): string {
  return `b-${BADGE_MAP[tipo] || 'saldo'}`;
}

const DISPLAY_TIPO: Record<string, string> = {
  Apuestas: 'Apuesta',
  Apuestas_r: 'Liquidación de apuesta',
  Inversión: 'Inversión',
  Inversión_r: 'Liquidación de inversión',
};

export function displayTipo(tipo: string): string {
  return DISPLAY_TIPO[tipo] || tipo;
}

type LinkedRow = Pick<Movement, 'Tipo' | 'transferLinked' | '_linkedTransfer'>;

export function isLinkedTransfer(row: LinkedRow): boolean {
  return Boolean(row.transferLinked || row._linkedTransfer);
}

export function functionalTipo(row: LinkedRow, kind?: AccountKind): string {
  if (isLinkedTransfer(row)) {
    if (row.Tipo === 'Transferencia') return 'Transferencia saliente';
    if (row.Tipo === 'Ingreso') return 'Transferencia entrante';
  }
  if (row.Tipo === 'Transferencia' && !isLinkedTransfer(row) && kind === 'CASH') return 'Gasto';
  return displayTipo(row.Tipo);
}

export function displayTipoForMovement(row: LinkedRow, kind?: AccountKind): string {
  return functionalTipo(row, kind);
}

export function badgeClassForMovement(row: LinkedRow, kind?: AccountKind): string {
  const functional = functionalTipo(row, kind);
  if (functional === 'Transferencia saliente' || functional === 'Transferencia entrante' || functional === 'Transferencia') {
    return badgeClass('Transferencia');
  }
  if (functional === 'Gasto') return badgeClass('Gasto');
  return badgeClass(row.Tipo);
}

export const LINKED_TRANSFER_FILTERS = [
  { value: 'Transferencia_saliente', label: 'Transferencia saliente' },
  { value: 'Transferencia_entrante', label: 'Transferencia entrante' },
] as const;

export function functionalFilterValue(row: LinkedRow, kind?: AccountKind): string {
  const functional = functionalTipo(row, kind);
  if (functional === 'Transferencia saliente') return 'Transferencia_saliente';
  if (functional === 'Transferencia entrante') return 'Transferencia_entrante';
  if (functional === 'Gasto' && row.Tipo === 'Transferencia') return 'Gasto';
  return row.Tipo;
}

export function tipoFilterOptions(kind: AccountKind): { value: string; label: string }[] {
  const options = TIPOS_POR_KIND[kind]
    .filter((t) => t !== 'Transferencia')
    .map((t) => ({ value: t, label: displayTipo(t) }));
  options.push(...LINKED_TRANSFER_FILTERS.map((f) => ({ ...f })));
  if (kind !== 'CASH') options.push({ value: 'Transferencia', label: 'Transferencia' });
  return options;
}

export function matchesTipoFilter(row: LinkedRow, tipoFilter: string, kind?: AccountKind): boolean {
  if (tipoFilter === 'Transferencia_saliente' || tipoFilter === 'Transferencia_entrante') {
    return functionalFilterValue(row, kind) === tipoFilter;
  }
  if (tipoFilter === 'Gasto' || tipoFilter === 'Ingreso' || tipoFilter === 'Transferencia') {
    return functionalFilterValue(row, kind) === tipoFilter;
  }
  return row.Tipo === tipoFilter;
}

export function tipoHint(tipo: string, kind?: AccountKind): string {
  switch (tipo) {
    case 'Apuestas':
      return 'Apuesta: indica el subconcepto con el número de la apuesta.';
    case 'Apuestas_r':
      return 'Liquidación de apuesta: el concepto debe coincidir con una apuesta abierta.';
    case 'Inversión':
      return 'Inversión: apertura de posición; el saldo no se mueve hasta liquidar.';
    case 'Inversión_r':
      return 'Liquidación de inversión: el concepto debe coincidir con una posición abierta.';
    case 'Gasto':
      return kind === 'CASH' ? 'Gasto: el reembolso va como Devolución con el mismo concepto.' : 'Gasto de la cuenta.';
    case 'Devolución':
      return 'Devolución: usa el mismo concepto que el gasto.';
    case 'Transferencia':
      return 'El traspaso entre cuentas se crea con el flujo enlazado.';
    default:
      return '';
  }
}
