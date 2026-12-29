import type { AccountKind, Movement } from '../api/types';

export function isExternalOutflow(movement: Movement): boolean {
  return movement.Tipo === 'Transferencia' && !movement.transferLinked && !movement._linkedTransfer;
}

export function expenseAmount(movement: Movement, kind: AccountKind = 'CASH'): number {
  if (movement.Tipo === 'Gasto') return movement.Total;
  if (movement.Tipo === 'Devolución') return -movement.Total;
  if (kind === 'CASH' && isExternalOutflow(movement)) return movement.Total;
  return 0;
}
