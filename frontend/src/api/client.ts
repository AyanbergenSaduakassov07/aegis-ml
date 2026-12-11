import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export type S = components["schemas"];
export type Environment = "staging" | "production";
export const ENVIRONMENTS: Environment[] = ["staging", "production"];

const KEY = "aegis.apiKey";

// The API key lives in sessionStorage only: it dies with the tab and is never persisted.
export const keyStore = {
  get: (): string | null => sessionStorage.getItem(KEY),
  set: (k: string): void => sessionStorage.setItem(KEY, k),
  clear: (): void => sessionStorage.removeItem(KEY),
};

export const api = createClient<paths>({ baseUrl: "" });
api.use({
  onRequest({ request }) {
    const k = keyStore.get();
    if (k) request.headers.set("Authorization", `Bearer ${k}`);
    return request;
  },
});

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
  }
}

/** Server `detail` verbatim: strings as-is, validation arrays as JSON. */
function detailOf(error: unknown, response: Response): string {
  if (error && typeof error === "object" && "detail" in error) {
    const d = (error as { detail: unknown }).detail;
    return typeof d === "string" ? d : JSON.stringify(d);
  }
  return typeof error === "string" && error ? error : response.statusText || "request failed";
}

/** Unwrap an openapi-fetch result: return data or throw ApiError with the server's detail. */
export async function call<T>(
  p: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await p;
  if (!response.ok) throw new ApiError(response.status, detailOf(error, response));
  return data as T;
}
