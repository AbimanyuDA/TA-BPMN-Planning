import { X } from "lucide-react";
import { useEffect, useId, useRef, type MouseEvent, type ReactNode } from "react";
import { cn } from "@/lib/cn";
import { Icon } from "./Icon";

interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  closeLabel?: string;
  children: ReactNode;
  footer?: ReactNode;
  className?: string;
}

/**
 * Native <dialog> with showModal(): focus trap, Escape and the backdrop come from the browser
 * instead of hand-written code. Put `data-autofocus` on the control that should get focus first.
 */
export function Dialog({ open, onClose, title, closeLabel = "Close", children, footer, className }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const pressedOnBackdrop = useRef(false);
  const closingFromCleanup = useRef(false);
  const titleId = useId();

  useEffect(() => {
    const node = ref.current;
    if (!node || !open) return;
    // Callers often unmount the dialog instead of closing it, which skips the browser's own
    // focus return; remember the opener and hand focus back ourselves.
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (!node.open) node.showModal();
    node.querySelector<HTMLElement>("[data-autofocus]")?.focus();
    return () => {
      if (node.open) {
        // Not a user action: don't report it, or StrictMode's double effect would close the dialog.
        closingFromCleanup.current = true;
        node.close();
      }
      opener?.focus();
    };
  }, [open]);

  function handleClose() {
    if (closingFromCleanup.current) {
      closingFromCleanup.current = false;
      return;
    }
    onClose();
  }

  // Only a press that both starts and ends on the backdrop closes the dialog, so a text
  // selection dragged out of an input doesn't throw away what was typed.
  function rememberPress(event: MouseEvent<HTMLDialogElement>) {
    pressedOnBackdrop.current = event.target === ref.current;
  }

  function closeOnBackdrop(event: MouseEvent<HTMLDialogElement>) {
    if (pressedOnBackdrop.current && event.target === ref.current) onClose();
    pressedOnBackdrop.current = false;
  }

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={handleClose}
      onMouseDown={rememberPress}
      onClick={closeOnBackdrop}
      className={cn(
        "m-auto w-[calc(100%-32px)] max-w-[480px] rounded-card border border-line bg-white p-0 text-ink shadow-overlay backdrop:bg-ink/40",
        className,
      )}
    >
      <div className="flex max-h-[85vh] flex-col">
        <header className="flex items-center justify-between gap-4 border-b border-line px-6 py-4">
          <h2 id={titleId} className="text-h3 text-heading">
            {title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label={closeLabel}
            className="inline-flex size-9 items-center justify-center rounded-pill text-ink-2 hover:bg-gray-50"
          >
            <Icon icon={X} size={20} />
          </button>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto px-6 py-4">{children}</div>
        {footer && <footer className="flex justify-end gap-3 border-t border-line px-6 py-4">{footer}</footer>}
      </div>
    </dialog>
  );
}
