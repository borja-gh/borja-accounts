import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { AccountCurrencySelector } from './AccountCurrencySelector';

describe('AccountCurrencySelector', () => {
  it('muestra ambos saldos nativos y ofrece cambiar de divisa', () => {
    const onConvertCurrency = vi.fn();
    render(
      <AccountCurrencySelector
        account={{ id: 'mixta', name: 'Mixta', kind: 'CASH', currency: 'MIXED', balances: { EUR: 100, USD: 50 } }}
        currency="EUR"
        onChange={vi.fn()}
        onConvertCurrency={onConvertCurrency}
      />,
    );
    expect(screen.getByText('EUR · 100,00€')).toBeInTheDocument();
    expect(screen.getByText('USD · 50,00$')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar divisa' }));
    expect(onConvertCurrency).toHaveBeenCalledOnce();
  });
});
