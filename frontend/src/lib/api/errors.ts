export type ErrorDetails = Record<string, unknown>;

export interface FieldError {
  field: string;
  message: string;
}

/** Mirrors the backend envelope: { error: { code, message, details } }. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ErrorDetails;

  constructor(status: number, code: string, message: string, details: ErrorDetails = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }

  /** Field-level messages from a 422, keyed by path without "body." ("body.layer_rules.0.glob" -> "layer_rules.0.glob"). */
  fieldErrors(): Record<string, string> {
    const fields = this.details.fields;
    if (!Array.isArray(fields)) return {};
    return Object.fromEntries(
      (fields as FieldError[]).map(({ field, message }) => [field.replace(/^body\./, ""), message]),
    );
  }
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return "Something went wrong. Reload the page and try again.";
}
