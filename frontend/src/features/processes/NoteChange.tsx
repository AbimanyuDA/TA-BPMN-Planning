import { StickyNote } from "lucide-react";
import { Icon } from "@/components/ui/Icon";
import { t } from "@/messages/en";

/** A note as it changed: what it said, and what it says now. */
export function NoteChange({ before, after }: { before: string[]; after: string[] }) {
  return (
    <dl className="mt-2 grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-1.5 rounded-control border border-warning-border bg-warning-bg/40 px-3 py-2.5 text-small">
      {before.length > 0 && (
        <>
          <dt className="text-ink-3">{t.notes.before}</dt>
          <dd className="text-ink-2 line-through decoration-ink-3">{before.join(" ")}</dd>
        </>
      )}
      <dt className="font-semibold text-ink-2">{t.notes.now}</dt>
      <dd className="text-ink">{after.length > 0 ? after.join(" ") : <span className="text-ink-3">{t.notes.none}</span>}</dd>
    </dl>
  );
}

/** Notes that came with a new step or decision. */
export function NotesQuote({ notes }: { notes: string[] }) {
  if (notes.length === 0) return null;
  return (
    <figure className="mt-2 flex gap-2 rounded-control border border-warning-border bg-warning-bg/40 px-3 py-2 text-small">
      <Icon icon={StickyNote} size={16} className="mt-0.5 shrink-0 text-warning" />
      <div>
        <figcaption className="sr-only">{t.notes.onDiagram}</figcaption>
        {notes.map((note, index) => (
          <p key={index} className="text-ink">
            {note}
          </p>
        ))}
      </div>
    </figure>
  );
}
