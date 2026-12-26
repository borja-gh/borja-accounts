import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { Tooltip } from './Tooltip';

function renderTooltip(onDocumentEscape?: () => void) {
  const handler = vi.fn(onDocumentEscape);
  document.addEventListener('keydown', handler);
  const utils = render(
    <span>
      <Tooltip label="Ayuda de prueba" content="Contenido de ayuda" />
    </span>,
  );
  return { ...utils, handler, cleanup: () => document.removeEventListener('keydown', handler) };
}

describe('Tooltip', () => {
  it('renderiza en portal, abre por clic y cierra con Escape sin propagar al documento', () => {
    const { handler, cleanup } = renderTooltip();
    const trigger = screen.getByRole('button', { name: 'Ayuda de prueba' });
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    fireEvent.click(trigger);
    const popover = screen.getByRole('tooltip');
    expect(popover).toHaveTextContent('Contenido de ayuda');
    expect(popover.parentElement).toBe(document.body);
    expect(trigger).toHaveAttribute('aria-describedby', popover.id);
    fireEvent.keyDown(trigger, { key: 'Escape' });
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    expect(handler).not.toHaveBeenCalled();
    expect(trigger).toHaveFocus();
    cleanup();
  });

  it('no cierra ante pointerLeave táctil tras abrir por clic, pero sí ante pointerLeave de ratón', () => {
    const { cleanup } = renderTooltip();
    const trigger = screen.getByRole('button', { name: 'Ayuda de prueba' });
    fireEvent.pointerEnter(trigger, { pointerType: 'touch' });
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    fireEvent.click(trigger);
    expect(screen.getByRole('tooltip')).toBeInTheDocument();
    fireEvent.pointerLeave(trigger, { pointerType: 'touch' });
    expect(screen.getByRole('tooltip')).toBeInTheDocument();
    fireEvent.pointerDown(document.body, { pointerType: 'touch' });
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    fireEvent.pointerEnter(trigger, { pointerType: 'mouse' });
    expect(screen.getByRole('tooltip')).toBeInTheDocument();
    fireEvent.pointerLeave(trigger, { pointerType: 'mouse' });
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    cleanup();
  });

  it('cierra al pulsar fuera y al hacer scroll', () => {
    const { cleanup } = renderTooltip();
    fireEvent.click(screen.getByRole('button', { name: 'Ayuda de prueba' }));
    expect(screen.getByRole('tooltip')).toBeInTheDocument();
    fireEvent.pointerDown(document.body);
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Ayuda de prueba' }));
    fireEvent.scroll(window);
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    cleanup();
  });
});
