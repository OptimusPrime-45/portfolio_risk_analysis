import { NextResponse, type NextRequest } from "next/server";
import { API_BASE_URL } from "@/lib/env";
import { ACCESS_TOKEN_COOKIE } from "@/lib/session-cookie";

/**
 * Backend-for-frontend proxy.
 *
 * Everything the browser calls under `/api/**` lands here. This handler:
 *   1. reads the JWT out of the httpOnly cookie (the browser never sees it),
 *   2. forwards the request verbatim to FastAPI with `Authorization: Bearer …`,
 *   3. streams the upstream response back with its status code intact.
 *
 * Request and response bodies are streamed, so multipart CAS uploads and large
 * holdings payloads pass through without being buffered in memory.
 *
 * It deliberately adds no authorisation of its own: FastAPI is the source of
 * truth (README section 4). A missing cookie simply means no bearer header and
 * the API answers 401.
 */

// Streaming a request body needs Node's fetch, and the token comes from a cookie.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

/** Never forwarded upstream — hop-by-hop or set by fetch itself. */
const STRIPPED_REQUEST_HEADERS = new Set([
  "host",
  "connection",
  "keep-alive",
  "transfer-encoding",
  "content-length",
  "upgrade",
  "proxy-authorization",
  "proxy-connection",
  // The session cookie is Next's business, not the API's.
  "cookie",
]);

/** Never copied back — fetch has already decoded/de-chunked the body. */
const STRIPPED_RESPONSE_HEADERS = new Set([
  "content-encoding",
  "content-length",
  "transfer-encoding",
  "connection",
  "keep-alive",
]);

const METHODS_WITHOUT_BODY = new Set(["GET", "HEAD"]);

function buildRequestHeaders(request: NextRequest, token: string | undefined) {
  const headers = new Headers();
  request.headers.forEach((value, key) => {
    if (!STRIPPED_REQUEST_HEADERS.has(key.toLowerCase())) headers.set(key, value);
  });
  if (token) headers.set("authorization", `Bearer ${token}`);
  return headers;
}

function buildResponseHeaders(upstream: Response) {
  const headers = new Headers();
  upstream.headers.forEach((value, key) => {
    if (!STRIPPED_RESPONSE_HEADERS.has(key.toLowerCase())) headers.set(key, value);
  });
  return headers;
}

async function handle(
  request: NextRequest,
  context: RouteContext<"/api/[...proxy]">,
): Promise<Response> {
  // `params` is a Promise in Next.js 16.
  const { proxy } = await context.params;
  const path = (proxy ?? []).map(encodeURIComponent).join("/");
  const target = `${API_BASE_URL}/api/${path}${request.nextUrl.search}`;

  const token = request.cookies.get(ACCESS_TOKEN_COOKIE)?.value;
  const method = request.method.toUpperCase();

  const init: RequestInit & { duplex?: "half" } = {
    method,
    headers: buildRequestHeaders(request, token),
    redirect: "manual",
    cache: "no-store",
  };

  if (!METHODS_WITHOUT_BODY.has(method) && request.body) {
    init.body = request.body;
    // Required by undici whenever the body is a stream.
    init.duplex = "half";
  }

  let upstream: Response;
  try {
    upstream = await fetch(target, init);
  } catch (cause) {
    return NextResponse.json(
      {
        detail:
          "Cannot reach the analysis service. Check that the API is running and API_BASE_URL is correct.",
        upstream: API_BASE_URL,
        error: cause instanceof Error ? cause.message : String(cause),
      },
      { status: 502 },
    );
  }

  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: buildResponseHeaders(upstream),
  });
}

export const GET = handle;
export const POST = handle;
export const PUT = handle;
export const PATCH = handle;
export const DELETE = handle;
export const HEAD = handle;
export const OPTIONS = handle;
