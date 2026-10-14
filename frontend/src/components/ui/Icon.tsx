import type { LucideIcon } from "lucide-react";

interface IconProps {
  icon: LucideIcon;
  size?: number;
  className?: string;
}

/** Every icon goes through here so the kit's 1.75 stroke never drifts. Decorative by default. */
export function Icon({ icon: Glyph, size = 24, className }: IconProps) {
  return <Glyph size={size} strokeWidth={1.75} className={className} aria-hidden="true" />;
}
