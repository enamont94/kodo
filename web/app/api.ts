/** Origin of the web deployment; empty except in the native (Capacitor) bundle. */
export const origin = process.env.NEXT_PUBLIC_NATIVE_ORIGIN || "";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
export const aborted = (e: unknown) =>
  e instanceof Error && e.name === "AbortError";
/** The server could not be reached, or answered that it is unavailable. */
export const transient = (e: unknown) =>
  !(e instanceof ApiError) || e.status >= 500 || e.status === 429;
export const message = (e: unknown) =>
  e instanceof ApiError
    ? e.message
    : e instanceof TypeError ||
        (e instanceof Error && e.name === "TimeoutError")
      ? "Serveur inaccessible. Vérifiez la connexion."
      : e instanceof Error
        ? e.message
        : "Erreur inattendue";

export function createApi(token: () => Promise<string | undefined>) {
  async function request(path: string, body?: unknown, signal?: AbortSignal) {
    const raw = body instanceof Blob;
    const bearer = await token();
    const headers: Record<string, string> = {};
    if (body !== undefined)
      headers["Content-Type"] = raw
        ? "application/octet-stream"
        : "application/json";
    if (bearer) headers.Authorization = "Bearer " + bearer;
    const r = await fetch(origin + "/api" + path, {
      method: body === undefined ? "GET" : "POST",
      headers,
      body: raw ? body : body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
    if (!r.ok) {
      const detail = (await r.json().catch(() => ({}))).detail;
      throw new ApiError(
        typeof detail === "string"
          ? detail
          : "Requête refusée (" + r.status + ")",
        r.status,
      );
    }
    return r;
  }
  return {
    request,
    get: async (path: string, signal?: AbortSignal) =>
      (await request(path, undefined, signal)).json(),
    post: async (path: string, body: unknown) =>
      (await request(path, body)).json(),
  };
}
export type Api = ReturnType<typeof createApi>;
