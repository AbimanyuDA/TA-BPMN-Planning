import { API_BASE_URL } from "@/lib/config";
import { ApiError, type ErrorDetails } from "./errors";

interface RequestOptions extends Omit<RequestInit, "body"> {
  json?: unknown;
}

interface ErrorEnvelope {
  error: { code: string; message: string; details?: ErrorDetails };
}

function isEnvelope(value: unknown): value is ErrorEnvelope {
  if (typeof value !== "object" || value === null || !("error" in value)) return false;
  const error = (value as { error: unknown }).error;
  return typeof error === "object" && error !== null && "code" in error && "message" in error;
}

function resolveUrl(path: string): string {
  // Node's fetch (used under Vitest) rejects relative URLs, so resolve against the page origin.
  return new URL(`${API_BASE_URL}${path}`, window.location.origin).toString();
}

function networkError(): ApiError {
  return new ApiError(0, "NETWORK", "The backend is not reachable. Check that it is running on port 8100.");
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { json, headers, ...init } = options;
  const finalHeaders = new Headers(headers);
  if (json !== undefined) finalHeaders.set("content-type", "application/json");

  let response: Response;
  try {
    response = await fetch(resolveUrl(path), {
      ...init,
      headers: finalHeaders,
      body: json === undefined ? undefined : JSON.stringify(json),
    });
  } catch {
    throw networkError();
  }

  if (response.status === 204) return undefined as T;

  const body: unknown = await response.json().catch(() => null);
  if (response.ok) return body as T;

  if (isEnvelope(body)) {
    const { code, message, details } = body.error;
    throw new ApiError(response.status, code, message, details);
  }
  // The backend always sends the envelope, so an empty 5xx comes from the Vite proxy
  // failing to reach it.
  if (body === null && response.status >= 500) throw networkError();
  throw new ApiError(
    response.status,
    `HTTP_${response.status}`,
    `The backend answered with status ${response.status}. Its log has the details.`,
  );
}
