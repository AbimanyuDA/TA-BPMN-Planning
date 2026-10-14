import { useState } from "react";
import { Outlet } from "react-router";
import { AppHeader } from "./AppHeader";
import { HealthBanner } from "./HealthBanner";
import { Sidebar } from "./Sidebar";

export function AppLayout() {
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className="min-h-dvh">
      <AppHeader onOpenMenu={() => setMenuOpen(true)} />
      <div className="flex">
        <Sidebar open={menuOpen} onClose={() => setMenuOpen(false)} />
        <main className="min-w-0 flex-1 px-4 py-8 sm:px-8 lg:px-8 lg:py-8">
          <div className="mx-auto max-w-[1112px]">
            <HealthBanner />
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
