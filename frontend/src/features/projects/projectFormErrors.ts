import { ApiError } from "@/lib/api/errors";

export interface ProjectFormErrors {
  name?: string;
  rootPath?: string;
  form?: string;
  existingProjectId?: string;
}

const FOLDER_CODES = new Set([
  "PATH_NOT_ABSOLUTE",
  "FOLDER_NOT_FOUND",
  "NOT_A_FOLDER",
  "FOLDER_NOT_READABLE",
]);

/** Puts each backend error next to the field it is about, instead of one generic banner. */
export function toProjectFormErrors(error: unknown): ProjectFormErrors {
  if (!(error instanceof ApiError)) return { form: "The project could not be created. Try again." };

  if (FOLDER_CODES.has(error.code)) return { rootPath: error.message };
  if (error.code === "PROJECT_EXISTS") {
    const id = error.details.project_id;
    return { form: error.message, existingProjectId: typeof id === "string" ? id : undefined };
  }

  const fields = error.fieldErrors();
  if (fields.name || fields.root_path) {
    return { name: fields.name, rootPath: fields.root_path };
  }
  return { form: error.message };
}
