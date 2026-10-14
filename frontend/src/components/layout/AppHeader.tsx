import { BookOpen, Menu } from "lucide-react";
import type { RefObject } from "react";
import { Link } from "react-router";
import { Icon } from "@/components/ui/Icon";
import { APP_NAME } from "@/lib/config";
import { t } from "@/messages/en";
import { LogoMark } from "./LogoMark";

interface AppHeaderProps {
  menuButtonRef: RefObject<HTMLButtonElement | null>;
  onOpenMenu: () => void;
}

export function AppHeader({ menuButtonRef, onOpenMenu }: AppHeaderProps) {
  return (
    <header className="sticky top-0 z-30 flex h-[var(--app-header-height)] items-center gap-3 bg-brand px-4 text-white lg:px-5">
      <button
        ref={menuButtonRef}
        type="button"
        onClick={onOpenMenu}
        aria-label={t.nav.openMenu}
        className="inline-flex size-10 items-center justify-center rounded-pill hover:bg-white/10 lg:hidden"
      >
        <Icon icon={Menu} />
      </button>
      <Link to="/" className="flex min-w-0 items-center gap-3 rounded-control">
        <LogoMark className="shrink-0" />
        <span className="truncate text-h3">{APP_NAME}</span>
      </Link>
      <a
        href="/docs"
        target="_blank"
        rel="noreferrer"
        className="ml-auto inline-flex h-9 shrink-0 items-center gap-2 rounded-pill px-3 text-small font-semibold text-on-brand-muted hover:bg-white/10 hover:text-white"
      >
        <Icon icon={BookOpen} size={18} />
        <span className="hidden sm:inline">{t.nav.apiDocs}</span>
      </a>
    </header>
  );
}
