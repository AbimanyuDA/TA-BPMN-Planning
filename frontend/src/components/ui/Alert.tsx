import { AlertTriangle, CheckCircle2, Info, XCircle, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { Icon } from "./Icon";

export type AlertTone = "info" | "warning" | "error" | "success";

const tones: Record<AlertTone, { box: string; accent: string; icon: LucideIcon }> = {
  info: { box: "bg-info-bg border-info-border", accent: "text-link", icon: Info },
  warning: { box: "bg-warning-bg border-warning-border", accent: "text-warning", icon: AlertTriangle },
  error: { box: "bg-error-bg border-error-border", accent: "text-error", icon: XCircle },
  success: { box: "bg-success-bg border-success-border", accent: "text-success", icon: CheckCircle2 },
};

interface AlertProps {
  tone?: AlertTone;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}

export function Alert({ tone = "info", title, children, action, className }: AlertProps) {
  const config = tones[tone];
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={cn("flex gap-3 rounded-card border p-4", config.box, className)}
    >
      <Icon icon={config.icon} size={20} className={cn("mt-0.5 shrink-0", config.accent)} />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <p className={cn("text-body font-bold", config.accent)}>{title}</p>
        {children && <div className="text-body text-ink">{children}</div>}
        {action && <div className="mt-2">{action}</div>}
      </div>
    </div>
  );
}
