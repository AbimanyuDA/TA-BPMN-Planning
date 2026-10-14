import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { Input } from "@/components/ui/Input";
import { Select } from "@/components/ui/Select";
import { LAYERS, type Layer, type LayerRule } from "@/lib/api/types";
import { t } from "@/messages/en";

interface LayerRulesEditorProps {
  rules: LayerRule[];
  errors?: Record<number, string>;
  onChange: (rules: LayerRule[]) => void;
}

export function LayerRulesEditor({ rules, errors = {}, onChange }: LayerRulesEditorProps) {
  const update = (index: number, patch: Partial<LayerRule>) =>
    onChange(rules.map((rule, i) => (i === index ? { ...rule, ...patch } : rule)));
  const remove = (index: number) => onChange(rules.filter((_, i) => i !== index));
  const add = () => onChange([...rules, { glob: "", layer: "ui" }]);

  return (
    <fieldset className="flex flex-col gap-3">
      <legend className="flex items-baseline gap-2">
        <span className="text-h4 text-heading">{t.newProject.rulesTitle}</span>
        <span className="text-small text-ink-3">{t.newProject.rulesOptional}</span>
      </legend>
      <p className="max-w-[600px] text-small text-ink-2">{t.newProject.rulesHelper}</p>

      {rules.length > 0 && (
        <ol className="flex flex-col gap-2">
          {rules.map((rule, index) => (
            <li key={index} className="grid grid-cols-[1fr_auto] gap-2 sm:grid-cols-[1fr_180px_auto]">
              <Input
                aria-label={`${t.newProject.ruleGlobLabel} ${index + 1}`}
                invalid={Boolean(errors[index])}
                aria-describedby={errors[index] ? `rule-${index}-error` : undefined}
                placeholder={t.newProject.ruleGlobPlaceholder}
                value={rule.glob}
                onChange={(event) => update(index, { glob: event.target.value })}
                className="col-span-2 font-mono text-code sm:col-span-1"
              />
              <Select
                aria-label={`${t.newProject.ruleLayerLabel} ${index + 1}`}
                value={rule.layer}
                onChange={(event) => update(index, { layer: event.target.value as Layer })}
              >
                {LAYERS.map((layer) => (
                  <option key={layer} value={layer}>
                    {t.layers[layer]}
                  </option>
                ))}
              </Select>
              <button
                type="button"
                onClick={() => remove(index)}
                aria-label={t.newProject.removeRule(index + 1)}
                className="inline-flex size-10 items-center justify-center rounded-pill text-ink-2 hover:bg-error-bg hover:text-error"
              >
                <Icon icon={Trash2} size={18} />
              </button>
              {errors[index] && (
                <p id={`rule-${index}-error`} className="col-span-full text-small text-error">
                  {errors[index]}
                </p>
              )}
            </li>
          ))}
        </ol>
      )}

      <div>
        <Button variant="tertiary" size="sm" icon={Plus} onClick={add} className="-ml-3">
          {t.newProject.addRule}
        </Button>
      </div>
    </fieldset>
  );
}
