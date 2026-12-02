import { Link } from "react-router";
import type { PlanStep } from "@/lib/api/types";

/** A step named by id and title, linking to its card on the Steps tab. */
export function StepLink({ step }: { step: PlanStep }) {
  return (
    <li className="text-small">
      <Link to={`?tab=steps#step-${step.id}`} className="font-mono font-semibold text-link hover:underline">
        {step.id}
      </Link>{" "}
      <span className="text-ink">{step.title}</span>
      <span className="block break-all font-mono text-code text-ink-3">{step.target.path}</span>
    </li>
  );
}
