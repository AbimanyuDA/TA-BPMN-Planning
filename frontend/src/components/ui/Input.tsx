import type { InputHTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean;
}

export function Input({ invalid, className, ...props }: InputProps) {
  return (
    <input
      className={cn(
        "h-10 w-full rounded-control border bg-white px-3 text-body text-ink placeholder:text-ink-3",
        "focus-visible:border-link",
        "disabled:cursor-not-allowed disabled:bg-gray-25 disabled:text-ink-3",
        invalid ? "border-error" : "border-line-strong",
        className,
      )}
      aria-invalid={invalid || undefined}
      {...props}
    />
  );
}
