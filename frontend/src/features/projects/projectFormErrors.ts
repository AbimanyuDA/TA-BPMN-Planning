import { ApiError } from "@/lib/api/errors";

export interface ProjectFormErrors {
  name?: string;
  rootPath?: string;
  form?: string;
  existingProjectId?: string;
  /** Keyed by the rule's row in the editor. */
  rules?: Record<number, string>;
}

const FOLDER_CODES = new Set([
  "PATH_NOT_ABSOLUTE",
  "FOLDER_NOT_FOUND",
  "NOT_A_FOLDER",
  "FOLDER_NOT_READABLE",
  "PATH_NOT_USABLE",
]);

const RULE_FIELD = /^layer_rules\.(\d+)/;

/**
 * Puts each backend error next to the field it is about, instead of one generic banner.
 * `sentRuleRows[i]` is the editor row of the i-th rule sent; empty rows are not sent.
 */
export function toProjectFormErrors(error: unknown, sentRuleRows: number[] = []): ProjectFormErrors {
  if (!(error instanceof ApiError)) return { form: "The project could not be created. Try again." };

  if (FOLDER_CODES.has(error.code)) return { rootPath: error.message };
  if (error.code === "PROJECT_EXISTS") {
    const id = error.details.project_id;
    return { form: error.message, existingProjectId: typeof id === "string" ? id : undefined };
  }

  const fields = error.fieldErrors();
  const rules: Record<number, string> = {};
  for (const [field, message] of Object.entries(fields)) {
    const match = RULE_FIELD.exec(field);
    if (match) rules[sentRuleRows[Number(match[1])] ?? Number(match[1])] = message;
  }
  const hasRuleErrors = Object.keys(rules).length > 0;
  if (fields.name || fields.root_path || hasRuleErrors) {
    return { name: fields.name, rootPath: fields.root_path, rules: hasRuleErrors ? rules : undefined };
  }
  return { form: error.message };
}
