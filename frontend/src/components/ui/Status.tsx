import { cn } from "@/lib/cn";

export type StatusTone = "success" | "warning" | "error" | "info" | "neutral";

const dots: Record<StatusTone, string> = {
  success: "bg-success",
  warning: "bg-token",
  error: "bg-error",
  info: "bg-link",
  neutral: "bg-ink-3",
};

/** The kit's status: an 8 px dot and plain text. */
export function Status({ tone = "neutral", children, className }: { tone?: StatusTone; children: string; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2 text-small text-ink", className)}>
      <span className={cn("size-2 shrink-0 rounded-full", dots[tone])} aria-hidden="true" />
      {children}
    </span>
  );
}
