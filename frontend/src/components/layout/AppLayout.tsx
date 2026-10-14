import { useRef, useState } from "react";
import { Outlet, useLocation } from "react-router";
import { AppHeader } from "./AppHeader";
import { HealthBanner } from "./HealthBanner";
import { Sidebar } from "./Sidebar";

export function AppLayout() {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const { pathname } = useLocation();
  const [shownPath, setShownPath] = useState(pathname);

  // Any navigation from the drawer (a nav link, "New project") closes it.
  if (pathname !== shownPath) {
    setShownPath(pathname);
    setMenuOpen(false);
  }

  function closeMenu() {
    setMenuOpen(false);
    menuButton.current?.focus();
  }

  return (
    <div className="min-h-dvh">
      <AppHeader menuButtonRef={menuButton} onOpenMenu={() => setMenuOpen(true)} />
      <div className="flex">
        <Sidebar open={menuOpen} onClose={closeMenu} />
        <main className="min-w-0 flex-1 px-4 py-8 sm:px-8">
          <div className="mx-auto max-w-[1112px]">
            <HealthBanner />
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
