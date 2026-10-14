import type { ReactNode, TdHTMLAttributes, ThHTMLAttributes } from "react";
import { cn } from "@/lib/cn";

// Table pieces always appear together, so they share one file.

export function Table({ children, className, label }: { children: ReactNode; className?: string; label: string }) {
  return (
    <div className="w-full overflow-x-auto">
      <table aria-label={label} className={cn("w-full border-collapse text-left", className)}>
        {children}
      </table>
    </div>
  );
}

export function TableHead({ children }: { children: ReactNode }) {
  return <thead className="bg-gray-25">{children}</thead>;
}

export function TableHeadCell({ children, className, ...props }: ThHTMLAttributes<HTMLTableCellElement>) {
  return (
    <th scope="col" className={cn("h-10 border-b border-line px-4 text-label text-ink-2", className)} {...props}>
      {children}
    </th>
  );
}

export function TableRow({ children, className }: { children: ReactNode; className?: string }) {
  return <tr className={cn("h-[50px] border-b border-line last:border-b-0", className)}>{children}</tr>;
}

export function TableCell({ children, className, ...props }: TdHTMLAttributes<HTMLTableCellElement>) {
  return (
    <td className={cn("px-4 text-body text-ink", className)} {...props}>
      {children}
    </td>
  );
}

/** A path or file name in code style that truncates instead of wrapping. */
export function CodeText({ children, className }: { children: string; className?: string }) {
  return (
    <span title={children} className={cn("block truncate font-mono text-code text-ink-2", className)}>
      {children}
    </span>
  );
}
