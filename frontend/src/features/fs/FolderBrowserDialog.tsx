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

export function FolderBrowserDialog({ open, initialPath, onClose, onSelect }: FolderBrowserDialogProps) {
  const [path, setPath] = useState<string | undefined>(initialPath || undefined);
  const listing = useDirectories(path, open);
  const current = listing.data;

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
          <Button disabled={!current} onClick={() => current && onSelect(current.path)}>
            {t.folderBrowser.select}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-[160px_1fr]">
        <Places listing={current} onOpen={setPath} />
        <div className="min-w-0">
          <div className="mb-3 flex items-center gap-2">
            <button
              type="button"
              aria-label={t.folderBrowser.up}
              title={t.folderBrowser.up}
              disabled={!current?.parent}
              onClick={() => current?.parent && setPath(current.parent)}
              className="inline-flex size-9 shrink-0 items-center justify-center rounded-pill border border-line-strong text-ink-2 hover:bg-gray-25 disabled:opacity-40"
            >
              <Icon icon={ArrowUp} size={18} />
            </button>
            <p className="min-w-0 truncate font-mono text-code text-ink" title={current?.path ?? path}>
              {current?.path ?? path ?? "~"}
            </p>
          </div>
          {listing.isError && (
            <Alert tone="error" title={errorMessage(listing.error)} className="mb-3" />
          )}
          <FolderList listing={current} loading={listing.isPending} onOpen={setPath} />
        </div>
      </div>
    </Dialog>
  );
}

function Places({ listing, onOpen }: { listing?: DirectoryListing; onOpen: (path: string) => void }) {
  return (
    <nav aria-label={t.folderBrowser.places} className="flex gap-1 overflow-x-auto sm:flex-col">
      <p className="hidden px-2 pb-1 text-label text-ink-2 sm:block">{t.folderBrowser.places}</p>
      {listing?.shortcuts.map((place) => (
        <button
          key={place.path}
          type="button"
          onClick={() => onOpen(place.path)}
          className={cn(
            "flex h-9 shrink-0 items-center gap-2 rounded-control px-2 text-small text-ink-2 hover:bg-gray-50 hover:text-ink",
            place.path === listing.path && "bg-selected font-semibold text-heading",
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
  loading: boolean;
  onOpen: (path: string) => void;
}

function FolderList({ listing, loading, onOpen }: FolderListProps) {
  if (loading) {
    return <div className="h-72 animate-pulse rounded-card bg-gray-25" aria-busy="true" />;
  }
  if (!listing) return null;
  if (listing.entries.length === 0) {
    return (
      <p className="flex h-72 items-center justify-center rounded-card border border-line text-small text-ink-2">
        {t.folderBrowser.empty}
      </p>
    );
  }

  return (
    <>
      <ul className="h-72 overflow-y-auto rounded-card border border-line">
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
