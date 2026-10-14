import { Ban, Link2, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Tag, type TagTone } from "@/components/ui/Tag";
import type { LayerMapping, LayerState, LinkStatus } from "@/lib/api/types";
import { t } from "@/messages/en";
import { LinkItem } from "./LinkItem";

const STATE_TONE: Record<LayerState, TagTone> = {
  confirmed: "success",
  not_applicable: "info",
  suggested: "warning",
  missing: "neutral",
};

interface LayerRowProps {
  mapping: LayerMapping;
  busyLink: string | null;
  busyExemption: boolean;
  onLinkStatus: (linkId: string, status: LinkStatus) => void;
  onLinkRemove: (linkId: string) => void;
  onAddLink: () => void;
  onNotApplicable: () => void;
  onConfirmExemption: (reason: string) => void;
  onClearExemption: () => void;
}

export function LayerRow(props: LayerRowProps) {
  const { mapping, busyLink, busyExemption } = props;
  const open = mapping.links.filter((link) => link.status !== "rejected");
  const rejected = mapping.links.filter((link) => link.status === "rejected");
  const headingId = `layer-${mapping.layer}`;
  const exemption = mapping.exemption;

  return (
    <section aria-labelledby={headingId} className="border-b border-line py-4 last:border-b-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <h3 id={headingId} className="w-24 text-body font-semibold text-heading">
          {t.layers[mapping.layer]}
        </h3>
        <Tag tone={STATE_TONE[mapping.state]}>{t.mapping.layerStates[mapping.state]}</Tag>
        <div className="ml-auto flex gap-1">
          <Button size="sm" variant="tertiary" icon={Link2} onClick={props.onAddLink}>
            {t.mapping.addLink}
          </Button>
          {!exemption && (
            <Button size="sm" variant="tertiary" icon={Ban} onClick={props.onNotApplicable}>
              {t.mapping.notApplicable}
            </Button>
          )}
        </div>
      </div>

      {exemption && (
        <div className="mt-3 rounded-card border border-line bg-gray-25 p-3">
          <p className="text-small text-ink-2">
            {exemption.status === "suggested" && <span className="font-semibold text-ink">{t.mapping.exemptionSuggested} </span>}
            {exemption.reason}
          </p>
          <div className="mt-2 flex gap-2">
            {exemption.status === "suggested" && (
              <Button size="sm" onClick={() => props.onConfirmExemption(exemption.reason)} disabled={busyExemption}>
                {t.mapping.confirm}
              </Button>
            )}
            <Button size="sm" variant="secondary" icon={RotateCcw} onClick={props.onClearExemption} disabled={busyExemption}>
              {exemption.status === "suggested" ? t.mapping.reject : t.mapping.restore}
            </Button>
          </div>
        </div>
      )}

      {open.length > 0 && (
        <ul className="mt-3 flex flex-col gap-2">
          {open.map((link) => (
            <li key={link.id}>
              <LinkItem
                link={link}
                busy={busyLink === link.id}
                onStatus={(status) => props.onLinkStatus(link.id, status)}
                onRemove={() => props.onLinkRemove(link.id)}
              />
            </li>
          ))}
        </ul>
      )}

      {rejected.length > 0 && (
        <details className="mt-3">
          <summary className="cursor-pointer rounded-control text-small text-ink-3 hover:text-ink-2">
            {t.mapping.rejected(rejected.length)}
          </summary>
          <ul className="mt-2 flex flex-col gap-2">
            {rejected.map((link) => (
              <li key={link.id}>
                <LinkItem
                  link={link}
                  busy={busyLink === link.id}
                  onStatus={(status) => props.onLinkStatus(link.id, status)}
                  onRemove={() => props.onLinkRemove(link.id)}
                />
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
