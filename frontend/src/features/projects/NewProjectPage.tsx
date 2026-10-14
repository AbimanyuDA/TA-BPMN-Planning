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
import type { LayerRule } from "@/lib/api/types";
import { t } from "@/messages/en";
import { LayerRulesEditor } from "./LayerRulesEditor";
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

  function chooseFolder(path: string) {
    setRootPath(path);
    if (!name.trim()) setName(folderName(path));
    setErrors((current) => ({ ...current, rootPath: undefined }));
    setBrowsing(false);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const sentRows = rules.flatMap((rule, row) => (rule.glob.trim() === "" ? [] : [row]));
    const layerRules = sentRows.map((row) => rules[row] as LayerRule);
    create.mutate(
      { name: name.trim(), root_path: rootPath.trim(), layer_rules: layerRules },
      {
        onSuccess: (project) => navigate(`/projects/${project.id}`),
        onError: (error) => setErrors(toProjectFormErrors(error, sentRows)),
      },
    );
  }

  return (
    <>
      <PageHeader
        crumbs={[{ label: t.projects.title, to: "/" }, { label: t.newProject.title }]}
        title={t.newProject.title}
        description={t.newProject.intro}
      />
      <form onSubmit={submit} className="max-w-[760px]">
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
            <LayerRulesEditor rules={rules} errors={errors.rules} onChange={setRules} />
          </div>

          <div className="flex flex-col-reverse gap-3 border-t border-line pt-6 sm:flex-row sm:justify-end">
            <Button variant="secondary" to="/">
              {t.common.cancel}
            </Button>
            <Button type="submit" disabled={create.isPending}>
              {create.isPending ? t.newProject.submitting : t.newProject.submit}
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
