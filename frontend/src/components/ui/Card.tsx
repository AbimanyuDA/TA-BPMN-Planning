import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

interface CardProps {
  title?: ReactNode;
  actions?: ReactNode;
  footer?: ReactNode;
  className?: string;
  bodyClassName?: string;
  children: ReactNode;
}

/** The kit's calm panel: white, 1 px line, 8 px radius, title row above a divider. */
export function Card({ title, actions, footer, className, bodyClassName, children }: CardProps) {
  return (
    <section className={cn("rounded-card border border-line bg-white", className)}>
      {(title || actions) && (
        <header className="flex min-h-14 items-center justify-between gap-4 border-b border-line px-6 py-3">
          {title && <h3 className="text-h4 text-heading">{title}</h3>}
          {actions}
        </header>
      )}
      <div className={cn("p-6", bodyClassName)}>{children}</div>
      {footer && <footer className="border-t border-line px-6 py-4">{footer}</footer>}
    </section>
  );
}
