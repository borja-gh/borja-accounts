import { describe, expect, it } from 'vitest';
import { badgeClassForMovement, displayTipo, displayTipoForMovement, TIPOS_PARA_ALTA } from './tipos';

describe('nombres funcionales de tipos', () => {
  it('centraliza Apuesta, liquidación de apuesta e inversión', () => {
    expect(displayTipo('Apuestas')).toBe('Apuesta');
    expect(displayTipo('Apuestas_r')).toBe('Liquidación de apuesta');
    expect(displayTipo('Inversión')).toBe('Inversión');
    expect(displayTipo('Inversión_r')).toBe('Liquidación de inversión');
  });

  it('marca saliente y entrante solo en patas enlazadas por ID', () => {
    expect(displayTipoForMovement({ Tipo: 'Transferencia', transferLinked: true }, 'CASH')).toBe('Transferencia saliente');
    expect(displayTipoForMovement({ Tipo: 'Ingreso', _linkedTransfer: true }, 'CASH')).toBe('Transferencia entrante');
    expect(displayTipoForMovement({ Tipo: 'Ingreso' }, 'CASH')).toBe('Ingreso');
    expect(displayTipoForMovement({ Tipo: 'Ingreso', transferLinked: false }, 'CASH')).toBe('Ingreso');
  });

  it('presenta la Transferencia CASH sin vínculo como Gasto y conserva INVESTMENT', () => {
    expect(displayTipoForMovement({ Tipo: 'Transferencia' }, 'CASH')).toBe('Gasto');
    expect(badgeClassForMovement({ Tipo: 'Transferencia' }, 'CASH')).toBe('b-gasto');
    expect(displayTipoForMovement({ Tipo: 'Transferencia' }, 'INVESTMENT')).toBe('Transferencia');
    expect(badgeClassForMovement({ Tipo: 'Transferencia' }, 'INVESTMENT')).toBe('b-transferencia');
  });

  it('el alta CASH no ofrece Transferencia como tipo propio', () => {
    expect(TIPOS_PARA_ALTA.CASH).not.toContain('Transferencia');
    expect(TIPOS_PARA_ALTA.INVESTMENT).toContain('Transferencia');
  });
});
