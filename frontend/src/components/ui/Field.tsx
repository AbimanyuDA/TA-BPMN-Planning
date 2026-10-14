import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

interface FieldProps {
  id: string;
  label: string;
  helperText?: string;
  errorText?: string;
  required?: boolean;
  className?: string;
  /** Receives the ids to wire into aria-describedby on the actual control. */
  children: (describedBy: string | undefined) => ReactNode;
}

/** Label above, control, then helper or error text below, all linked for screen readers. */
export function Field({ id, label, helperText, errorText, required, className, children }: FieldProps) {
  const messageId = errorText || helperText ? `${id}-message` : undefined;

  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <label htmlFor={id} className="text-small font-semibold text-ink">
        {label}
        {required && <span aria-hidden="true"> *</span>}
      </label>
      {children(messageId)}
      {messageId && (
        <p id={messageId} className={cn("text-small", errorText ? "text-error" : "text-ink-3")}>
          {errorText ?? helperText}
        </p>
      )}
    </div>
  );
}
