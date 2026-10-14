import { useEffect } from "react";
import { useBlocker } from "react-router";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { t } from "@/messages/en";

/** Asks before navigating away from unsaved edits, inside the app and on tab close. */
export function LeaveGuard({ dirty }: { dirty: boolean }) {
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) => dirty && currentLocation.pathname !== nextLocation.pathname,
  );

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  if (blocker.state !== "blocked") return null;
  return (
    <Dialog
      open
      onClose={() => blocker.reset()}
      title={t.workspace.leaveTitle}
      closeLabel={t.workspace.stay}
      footer={
        <>
          <Button variant="secondary" onClick={() => blocker.reset()} data-autofocus>
            {t.workspace.stay}
          </Button>
          <Button variant="danger" onClick={() => blocker.proceed()}>
            {t.workspace.leave}
          </Button>
        </>
      }
    >
      <p className="text-body">{t.workspace.leaveBody}</p>
    </Dialog>
  );
}
