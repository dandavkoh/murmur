import type { ParseKeys } from "i18next";
import i18n from "./i18n";

/** Error with the stable backend `code` (architecture.md §4); `message` is the German fallback. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }

  /** Translated via errors.<code>; unknown codes fall back to the server message. */
  get userMessage(): string {
    const key = `errors.${this.code}` as ParseKeys;
    return i18n.exists(key) ? String(i18n.t(key)) : this.message || i18n.t("errors.unknown");
  }
}

export class NetworkError extends ApiError {
  constructor() {
    super(0, "network", "network");
  }
}

let onUnauthorized: () => void = () => {};
/** The router registers its "go to /login" here; keeps api.ts free of React. */
export const setUnauthorizedHandler = (fn: () => void) => {
  onUnauthorized = fn;
};

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { credentials: "same-origin", ...init });
  } catch {
    throw new NetworkError();
  }
  if (res.ok) return (res.status === 204 ? undefined : await res.json()) as T;

  const body = await res.json().catch(() => null);
  const detail = body?.detail;
  // The backend always sends detail.code. A code-less 5xx comes from a proxy in front of a dead backend.
  if (res.status >= 500 && typeof detail?.code !== "string") throw new NetworkError();
  const err = new ApiError(
    res.status,
    typeof detail?.code === "string" ? detail.code : "unknown",
    typeof detail?.message === "string" ? detail.message : res.statusText,
  );
  if (res.status === 401 && path !== "/auth/login") onUnauthorized();
  throw err;
}
