import type { NextRequest } from "next/server";
export const runtime = "nodejs";
export const dynamic = "force-dynamic";
// Mission events stream for minutes: do not let the platform cut them early.
export const maxDuration = 300;
const routes: Record<string, RegExp> = {
  // cron and tick are server-to-server: FastAPI checks their Authorization.
  GET: /^(studio|health|status|cron|integrations|repos\/(branches|tree|file)|jobs\/[a-f0-9]{32}(\/(events|files))?)$/,
  POST: /^(jobs|push|capture|connections|consent|tick|worker\/(session|token)|hooks\/[a-zA-Z0-9_-]+|jobs\/[a-f0-9]{32}\/(approve|approve_auto|merge|rollback|retry|stop|pause|resume|refresh|close|rebase|message))$/,
};
const params = new Set(["repo", "branch", "path", "q", "semantic"]);
async function forward(
  req: NextRequest,
  ctx: { params: Promise<{ path: string[] }> },
) {
  const segments = (await ctx.params).path;
  const path = segments.join("/");
  if (
    segments.some((s) => !/^[-a-zA-Z0-9_]+$/.test(s)) ||
    !routes[req.method]?.test(path)
  )
    return Response.json({ detail: "Route inconnue" }, { status: 404 });
  // KODO_API_URL is provided only by the Vercel service binding at request time.
  const root =
    process.env.KODO_API_URL ||
    (!process.env.VERCEL ? process.env.KODO_LOCAL_API : undefined);
  if (!root)
    return Response.json(
      { detail: "Liaison FastAPI indisponible" },
      { status: 503 },
    );
  const target = new URL(path, root.replace(/\/?$/, "/"));
  for (const [key, value] of req.nextUrl.searchParams)
    if (params.has(key)) target.searchParams.append(key, value);
  const headers = new Headers();
  for (const key of [
    "authorization",
    "content-type",
    "x-kodo-signature",
    "x-kodo-time",
    "last-event-id",
  ]) {
    const value = req.headers.get(key);
    if (value) headers.set(key, value);
  }
  const limit = path === "capture" ? 3000000 : 120000;
  if (Number(req.headers.get("content-length")) > limit)
    return new Response(null, { status: 413 });
  const body = req.method === "POST" ? await req.arrayBuffer() : undefined;
  if (body && body.byteLength > limit)
    return new Response(null, { status: 413 });
  try {
    const result = await fetch(target, {
      method: req.method,
      headers,
      body,
      redirect: "error",
      cache: "no-store",
      signal: req.signal,
    });
    const safe = new Headers({
      "cache-control": "private, no-store",
      "x-accel-buffering": "no",
      "x-content-type-options": "nosniff",
    });
    for (const k of ["content-type", "retry-after", "www-authenticate"]) {
      const v = result.headers.get(k);
      if (v) safe.set(k, v);
    }
    return new Response(result.body, { headers: safe, status: result.status });
  } catch {
    return Response.json(
      { detail: "Service FastAPI inaccessible" },
      { status: 502 },
    );
  }
}
export { forward as GET, forward as POST };
