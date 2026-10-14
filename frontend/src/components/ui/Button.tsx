import type { LucideIcon } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Link } from "react-router";
import { cn } from "@/lib/cn";
import { Icon } from "./Icon";

export type ButtonVariant = "primary" | "secondary" | "tertiary" | "danger";
export type ButtonSize = "lg" | "md" | "sm";

const sizeClasses: Record<ButtonSize, string> = {
  lg: "h-12 px-6 text-body",
  md: "h-10 px-5 text-body",
  sm: "h-8 px-4 text-small",
};

const variantClasses: Record<ButtonVariant, string> = {
  primary: "bg-button text-white hover:bg-button-hover active:bg-brand-deep",
  secondary: "border border-line-strong bg-white text-ink hover:bg-gray-25 active:bg-gray-50",
  tertiary: "px-3 text-link hover:bg-gray-50 hover:text-link-hover",
  danger: "bg-error text-white hover:opacity-90 active:opacity-80",
};

const baseClasses =
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-pill font-semibold transition-colors disabled:pointer-events-none disabled:opacity-40";

interface CommonProps {
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: LucideIcon;
  className?: string;
  children: ReactNode;
}

type ButtonProps = CommonProps &
  Omit<ButtonHTMLAttributes<HTMLButtonElement>, keyof CommonProps> & { to?: undefined };
type LinkButtonProps = CommonProps & { to: string };

/** Pill button from the lab kit. Pass `to` for an in-app link styled as a button. */
export function Button(props: ButtonProps | LinkButtonProps) {
  const { variant = "primary", size = "md", icon, className, children } = props;
  const classes = cn(baseClasses, sizeClasses[size], variantClasses[variant], className);
  const glyph = icon ? <Icon icon={icon} size={size === "sm" ? 18 : 20} /> : null;

  if (props.to !== undefined) {
    return (
      <Link to={props.to} className={classes}>
        {glyph}
        {children}
      </Link>
    );
  }

  const {
    variant: _variant,
    size: _size,
    icon: _icon,
    className: _className,
    children: _children,
    type = "button",
    ...rest
  } = props;
  return (
    <button type={type} className={classes} {...rest}>
      {glyph}
      {children}
    </button>
  );
}
