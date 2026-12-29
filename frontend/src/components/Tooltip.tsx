import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';

interface Props {
  label: string;
  content: ReactNode;
  className?: string;
}

interface Position { top: number; left: number; width: number; below: boolean }

export function Tooltip({ label, content, className }: Props) {
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<Position | null>(null);
  const id = useId();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const popoverRef = useRef<HTMLSpanElement>(null);
  const suppressFocusOpen = useRef(false);

  function measure() {
    const rect = buttonRef.current?.getBoundingClientRect();
    if (!rect) return;
    const width = Math.min(320, Math.max(120, window.innerWidth - 24));
    const left = Math.min(Math.max(rect.left, 12), window.innerWidth - width - 12);
    setPosition({ top: rect.top - 8, left, width, below: false });
  }

  function openAt() {
    measure();
    setOpen(true);
  }

  function close(returnFocus = false) {
    setOpen(false);
    if (returnFocus) {
      suppressFocusOpen.current = true;
      buttonRef.current?.focus();
      suppressFocusOpen.current = false;
    }
  }

  useEffect(() => {
    if (!open || !position) return;
    const rect = buttonRef.current?.getBoundingClientRect();
    const height = popoverRef.current?.offsetHeight ?? 0;
    if (!rect || !height) return;
    const aboveTop = rect.top - 8 - height;
    const belowTop = rect.bottom + 8;
    const next = aboveTop >= 12
      ? { top: rect.top - 8, below: false }
      : belowTop + height <= window.innerHeight - 12
        ? { top: belowTop, below: true }
        : { top: Math.min(Math.max(belowTop, 12), Math.max(window.innerHeight - height - 12, 12)), below: true };
    if (next.top !== position.top || next.below !== position.below) setPosition({ ...position, ...next });
  }, [open, position]);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        close(true);
      }
    }
    function onScroll() { setOpen(false); }
    function onResize() { setOpen(false); }
    function onPointerDown(event: PointerEvent) {
      const target = event.target as HTMLElement;
      if (!target.closest('[data-tooltip-root]') && !target.closest(`#${CSS.escape(id)}`)) setOpen(false);
    }
    document.addEventListener('keydown', onKeyDown, true);
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', onResize);
    window.addEventListener('orientationchange', onResize);
    document.addEventListener('pointerdown', onPointerDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown, true);
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', onResize);
      window.removeEventListener('orientationchange', onResize);
      document.removeEventListener('pointerdown', onPointerDown);
    };
  }, [open, id]);

  return (
    <span className={`tooltip ${className ?? ''}`} data-tooltip-root>
      <button
        ref={buttonRef}
        type="button"
        className="tooltip-trigger"
        aria-label={label}
        aria-expanded={open}
        aria-controls={id}
        aria-describedby={open ? id : undefined}
        onClick={openAt}
        onPointerEnter={(event) => { if (event.pointerType !== 'touch') openAt(); }}
        onPointerLeave={(event) => { if (event.pointerType !== 'touch') setOpen(false); }}
        onFocus={() => { if (!suppressFocusOpen.current) openAt(); }}
        onBlur={() => setOpen(false)}
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="M12 10.5V17M12 7.25v.5" />
        </svg>
      </button>
      {open && position && createPortal(
        <span
          ref={popoverRef}
          className="tooltip-popover"
          role="tooltip"
          id={id}
          data-tooltip-root
          style={{
            top: position.top,
            left: position.left,
            width: position.width,
            transform: position.below ? undefined : 'translateY(-100%)',
          }}
        >
          {content}
        </span>,
        document.body,
      )}
    </span>
  );
}
