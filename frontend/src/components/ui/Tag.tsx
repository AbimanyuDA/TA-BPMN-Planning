import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export type TagTone = "neutral" | "success" | "warning" | "error" | "info" | "tau";

const tones: Record<TagTone, string> = {
  neutral: "bg-gray-50 text-ink-2 border-line-strong",
  success: "bg-success-bg text-success border-success-border",
  warning: "bg-warning-bg text-warning border-warning-border",
  error: "bg-error-bg text-error border-error-border",
  info: "bg-info-bg text-link border-info-border",
  tau: "bg-tau-bg text-tau border-tau-border",
};

export function Tag({ tone = "neutral", children, className }: { tone?: TagTone; children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex h-6 items-center rounded-control border px-2 text-label", tones[tone], className)}>
      {children}
    </span>
  );
}
