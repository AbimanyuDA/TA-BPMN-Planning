import { FolderOpen } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Field } from "@/components/ui/Field";
import { Input } from "@/components/ui/Input";
import { FolderBrowserDialog } from "@/features/fs/FolderBrowserDialog";
import { useCreateProject } from "@/lib/api/queries";
import type { LayerRule, Project } from "@/lib/api/types";
import { t } from "@/messages/en";
import { BpmnSourcesField } from "./BpmnSourcesField";
import { LayerRulesEditor } from "./LayerRulesEditor";
import type { ProcessImportState } from "./ProcessImportNotice";
import { registerProcesses } from "./registerProcesses";
import { useBpmnSources } from "./useBpmnSources";
import { toProjectFormErrors, type ProjectFormErrors } from "./projectFormErrors";

function folderName(path: string): string {
  return path.replace(/\/+$/, "").split("/").at(-1) ?? "";
}

export function NewProjectPage() {
  const navigate = useNavigate();
  const create = useCreateProject();
  const [name, setName] = useState("");
  const [rootPath, setRootPath] = useState("");
  const [rules, setRules] = useState<LayerRule[]>([]);
  const [browsing, setBrowsing] = useState(false);
  const [errors, setErrors] = useState<ProjectFormErrors>({});
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const sources = useBpmnSources(rootPath);

  function chooseFolder(path: string) {
    setRootPath(path);
    if (!name.trim()) setName(folderName(path));
    setErrors((current) => ({ ...current, rootPath: undefined }));
    setBrowsing(false);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const sentRows = rules.flatMap((rule, row) => (rule.glob.trim() === "" ? [] : [row]));
    const layerRules = sentRows.map((row) => rules[row] as LayerRule);
    // Taken now: what is ticked when the user presses Create is what gets added.
    const chosen = sources.selected;
    let project: Project;
    try {
      project = await create.mutateAsync({ name: name.trim(), root_path: rootPath.trim(), layer_rules: layerRules });
    } catch (error) {
      setErrors(toProjectFormErrors(error, sentRows));
      return;
    }

    setProgress({ done: 0, total: chosen.length });
    const failures = await registerProcesses(project.id, chosen, (done) =>
      setProgress({ done, total: chosen.length }),
    );
    const state: ProcessImportState | null = failures.length > 0 ? { processFailures: failures } : null;
    navigate(`/projects/${project.id}`, { state });
  }

  const busy = create.isPending || progress !== null;
  const submitLabel = progress
    ? t.newProject.registering(progress.done, progress.total)
    : create.isPending
      ? t.newProject.submitting
      : t.newProject.submit;

  return (
    <>
      <PageHeader
        crumbs={[{ label: t.projects.title, to: "/" }, { label: t.newProject.title }]}
        title={t.newProject.title}
        description={t.newProject.intro}
      />
      <form onSubmit={(event) => void submit(event)} className="max-w-[760px]">
        <Card bodyClassName="flex flex-col gap-6">
          {errors.form && (
            <Alert
              tone="error"
              title={errors.form}
              action={
                errors.existingProjectId && (
                  <Button size="sm" variant="secondary" to={`/projects/${errors.existingProjectId}`}>
                    {t.newProject.existsAction}
                  </Button>
                )
              }
            />
          )}

          <Field id="project-name" label={t.newProject.nameLabel} helperText={t.newProject.nameHelper} errorText={errors.name} required>
            {(describedBy) => (
              <Input
                id="project-name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder={t.newProject.namePlaceholder}
                maxLength={80}
                required
                invalid={Boolean(errors.name)}
                aria-describedby={describedBy}
              />
            )}
          </Field>

          <Field
            id="project-folder"
            label={t.newProject.folderLabel}
            helperText={t.newProject.folderHelper}
            errorText={errors.rootPath}
            required
          >
            {(describedBy) => (
              <div className="flex gap-2">
                <Input
                  id="project-folder"
                  value={rootPath}
                  onChange={(event) => setRootPath(event.target.value)}
                  placeholder={t.newProject.folderPlaceholder}
                  required
                  spellCheck={false}
                  invalid={Boolean(errors.rootPath)}
                  aria-describedby={describedBy}
                  className="font-mono text-code"
                />
                <Button variant="secondary" icon={FolderOpen} onClick={() => setBrowsing(true)}>
                  {t.newProject.browse}
                </Button>
              </div>
            )}
          </Field>

          <div className="border-t border-line pt-6">
            <BpmnSourcesField sources={sources} disabled={busy} />
          </div>

          <div className="border-t border-line pt-6">
            <LayerRulesEditor rules={rules} errors={errors.rules} onChange={setRules} />
          </div>

          <div className="flex flex-col-reverse gap-3 border-t border-line pt-6 sm:flex-row sm:justify-end">
            <Button variant="secondary" to="/">
              {t.common.cancel}
            </Button>
            {/* Waits for the scan, so a quick click never creates the project without its processes. */}
            <Button type="submit" disabled={busy || sources.scan.isPending}>
              {submitLabel}
            </Button>
          </div>
        </Card>
      </form>

      {browsing && (
        <FolderBrowserDialog
          open
          initialPath={rootPath.startsWith("/") ? rootPath : undefined}
          onClose={() => setBrowsing(false)}
          onSelect={chooseFolder}
        />
      )}
    </>
  );
}
