import { cn } from "@/lib/cn";

/** The lab mark: start event, sequence flow carrying an amber token, gateway. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 44 24" className={cn("h-6 w-11", className)} fill="none" aria-hidden="true">
      <circle cx="8" cy="12" r="6" stroke="currentColor" strokeWidth="2.5" />
      <path d="M14 12h14" stroke="currentColor" strokeWidth="2.5" />
      <circle cx="21" cy="12" r="3.5" fill="var(--color-token)" />
      <path d="M36 4.5 43.5 12 36 19.5 28.5 12z" fill="currentColor" />
    </svg>
  );
}
