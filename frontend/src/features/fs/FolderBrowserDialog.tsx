import { ArrowUp, Folder, FolderGit2, Home } from "lucide-react";
import { useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Icon } from "@/components/ui/Icon";
import { Tag } from "@/components/ui/Tag";
import { errorMessage } from "@/lib/api/errors";
import { useDirectories } from "@/lib/api/queries";
import type { DirectoryListing } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";

interface FolderBrowserDialogProps {
  open: boolean;
  initialPath?: string;
  onClose: () => void;
  onSelect: (path: string) => void;
}

function parentOf(path: string): string | undefined {
  if (path === "/") return undefined;
  return path.replace(/\/[^/]+\/?$/, "") || "/";
}

export function FolderBrowserDialog({ open, initialPath, onClose, onSelect }: FolderBrowserDialogProps) {
  const [path, setPath] = useState<string | undefined>(initialPath || undefined);
  const listing = useDirectories(path, open);
  // Shortcuts never change, so the last listing that loaded keeps the sidebar usable after an error.
  const [lastGood, setLastGood] = useState<DirectoryListing>();
  if (listing.data && !listing.isPlaceholderData && listing.data !== lastGood) setLastGood(listing.data);

  const current = listing.isError ? undefined : listing.data;
  const shownPath = path ?? current?.path ?? "~";
  const upTo = current ? (current.parent ?? undefined) : path && parentOf(path);

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t.folderBrowser.title}
      closeLabel={t.common.cancel}
      className="max-w-[760px]"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button disabled={!current || listing.isPlaceholderData} onClick={() => current && onSelect(current.path)}>
            {t.folderBrowser.select}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-[160px_1fr]">
        <Places shortcuts={lastGood?.shortcuts ?? []} activePath={current?.path} onOpen={setPath} />
        <div className="min-w-0">
          <div className="mb-3 flex items-center gap-2">
            <button
              type="button"
              aria-label={t.folderBrowser.up}
              title={t.folderBrowser.up}
              disabled={!upTo}
              onClick={() => upTo && setPath(upTo)}
              className="inline-flex size-9 shrink-0 items-center justify-center rounded-pill border border-line-strong text-ink-2 hover:bg-gray-25 disabled:opacity-40"
            >
              <Icon icon={ArrowUp} size={18} />
            </button>
            <p className="min-w-0 truncate font-mono text-code text-ink" title={shownPath}>
              {shownPath}
            </p>
          </div>
          {listing.isError ? (
            <Alert
              tone="error"
              title={t.folderBrowser.loadFailedTitle}
              action={
                <Button size="sm" variant="secondary" icon={Home} onClick={() => setPath(undefined)}>
                  {t.folderBrowser.home}
                </Button>
              }
            >
              {errorMessage(listing.error)}
            </Alert>
          ) : (
            <FolderList listing={current} busy={listing.isPending || listing.isPlaceholderData} onOpen={setPath} />
          )}
        </div>
      </div>
    </Dialog>
  );
}

interface PlacesProps {
  shortcuts: DirectoryListing["shortcuts"];
  activePath?: string;
  onOpen: (path: string) => void;
}

function Places({ shortcuts, activePath, onOpen }: PlacesProps) {
  return (
    <nav aria-label={t.folderBrowser.places} className="flex gap-1 overflow-x-auto sm:flex-col">
      <p className="hidden px-2 pb-1 text-label text-ink-2 sm:block">{t.folderBrowser.places}</p>
      {shortcuts.map((place) => (
        <button
          key={place.path}
          type="button"
          onClick={() => onOpen(place.path)}
          className={cn(
            "flex h-9 shrink-0 items-center gap-2 rounded-control px-2 text-small text-ink-2 hover:bg-gray-50 hover:text-ink",
            place.path === activePath && "bg-selected font-semibold text-heading",
          )}
        >
          <Icon icon={place.name === "Home" ? Home : Folder} size={18} />
          {place.name}
        </button>
      ))}
    </nav>
  );
}

interface FolderListProps {
  listing?: DirectoryListing;
  busy: boolean;
  onOpen: (path: string) => void;
}

function FolderList({ listing, busy, onOpen }: FolderListProps) {
  if (!listing) {
    return <div className="h-72 animate-pulse rounded-card bg-gray-25" aria-busy="true" />;
  }
  if (listing.entries.length === 0) {
    return (
      <p className="flex h-72 items-center justify-center rounded-card border border-line text-small text-ink-2">
        {t.folderBrowser.empty}
      </p>
    );
  }

  return (
    <>
      <ul
        aria-busy={busy}
        className={cn("h-72 overflow-y-auto rounded-card border border-line", busy && "opacity-60")}
      >
        {listing.entries.map((entry) => {
          const isProject = entry.markers.length > 0;
          return (
            <li key={entry.path} className="border-b border-line last:border-b-0">
              <button
                type="button"
                onClick={() => onOpen(entry.path)}
                className="flex min-h-11 w-full items-center gap-3 px-3 py-2 text-left hover:bg-gray-25"
              >
                <Icon
                  icon={isProject ? FolderGit2 : Folder}
                  size={20}
                  className={isProject ? "shrink-0 text-brand" : "shrink-0 text-ink-3"}
                />
                <span className="min-w-0 flex-1 truncate text-body text-ink">{entry.name}</span>
                {isProject && (
                  <span className="hidden gap-1 sm:flex" title={t.folderBrowser.projectHint}>
                    {entry.markers.map((marker) => (
                      <Tag key={marker} tone="info" className="font-mono font-normal">
                        {marker}
                      </Tag>
                    ))}
                  </span>
                )}
              </button>
            </li>
          );
        })}
      </ul>
      {listing.truncated && <p className="mt-2 text-small text-ink-3">{t.folderBrowser.truncated}</p>}
    </>
  );
}
