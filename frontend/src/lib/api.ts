export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly fields: Record<string, string> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type Query = Record<string, string | number | boolean | null | undefined>;

interface Options {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  json?: unknown;
  form?: FormData;
  query?: Query;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

/** Leaves out empty values, so that unset filters do not reach the API. */
export function toQueryString(query: Query): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== "" && value !== null && value !== undefined && value !== false) {
      params.set(key, String(value));
    }
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const { method = "GET", json, form, query, signal, headers } = options;
  let response: Response;
  try {
    response = await fetch(`/api${path}${query ? toQueryString(query) : ""}`, {
      method,
      signal,
      credentials: "same-origin",
      headers: { ...headers, ...(json !== undefined && { "Content-Type": "application/json" }) },
      body: form ?? (json === undefined ? undefined : JSON.stringify(json)),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError("Cannot reach the server. Check your connection.", 0, "network");
  }
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const fields: Record<string, string> = {};
    for (const item of body?.errors ?? []) fields[item.field] ??= item.message;
    throw new ApiError(
      body?.detail ?? "The server is not responding correctly. Please try again shortly.",
      response.status,
      body?.code ?? "unknown",
      fields,
    );
  }
  return body as T;
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}
