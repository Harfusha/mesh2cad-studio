export interface ApiRequestError extends Error {
  status: number;
  data: unknown;
}

export type ApiClient = (
  path: string,
  method?: string,
  body?: unknown | null,
  binary?: boolean,
  timeoutMs?: number,
) => Promise<unknown>;

export function createApiClient(fetcher: typeof fetch = globalThis.fetch): ApiClient {
  return async function api(path, method = "GET", body = null, binary = false, timeoutMs = 0): Promise<unknown> {
    const headers: HeadersInit = body && !binary ? { "Content-Type": "application/json" } : {};
    const controller = timeoutMs > 0 ? new AbortController() : null;
    const timeout = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
    const init: RequestInit = {
      method,
      headers,
      credentials: "same-origin",
      ...(body ? { body: binary ? body as BodyInit : JSON.stringify(body) } : {}),
      ...(controller ? { signal: controller.signal } : {}),
    };

    try {
      const response = await fetcher(`/api/v1${path}`, init);
      let data: unknown;
      try {
        data = await response.json();
      } catch {
        data = {};
      }
      if (!response.ok) {
        const error = new Error("API request failed") as ApiRequestError;
        error.status = response.status;
        error.data = data;
        throw error;
      }
      return data;
    } catch (error: unknown) {
      if (controller?.signal.aborted) {
        const timeoutError = new Error("API request timed out");
        timeoutError.name = "TimeoutError";
        throw timeoutError;
      }
      throw error;
    } finally {
      if (timeout !== null) clearTimeout(timeout);
    }
  };
}
