import { NextResponse, type NextRequest } from "next/server";
import {
  LOGIN_PATH,
  canAccess,
  homePathFor,
  isPublicRoute,
} from "@/config/routes";
import { ACCESS_TOKEN_COOKIE, SESSION_COOKIE, parseSessionCookie } from "@/lib/session-cookie";

/**
 * Route-group role guard.
 *
 * In Next.js 16 `middleware.ts` is deprecated: the convention is this file,
 * `proxy.ts` at the project root, exporting a function named `proxy`. The
 * runtime is Node.js and is not configurable.
 *
 * ⚠️ This guard is **UX convenience only**. README section 4 is explicit that
 * enforcement is two-layered and that *the API is the source of truth*: FastAPI
 * `require_role` / `require_investor_access` dependencies decide what a caller
 * may see. Everything here does is decide which URL to show — it reads an
 * unverified identity cookie and never validates the JWT signature, so it must
 * never be the only thing standing between a user and someone else's data.
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;

  const hasToken = Boolean(request.cookies.get(ACCESS_TOKEN_COOKIE)?.value);
  const user = hasToken
    ? parseSessionCookie(request.cookies.get(SESSION_COOKIE)?.value)
    : null;

  // Signed in and heading for /login → send them to their own home instead.
  if (user && isPublicRoute(pathname)) {
    return NextResponse.redirect(new URL(homePathFor(user.role), request.url));
  }

  if (isPublicRoute(pathname)) return NextResponse.next();

  // Signed out → login, remembering where they were going.
  if (!user) {
    const url = new URL(LOGIN_PATH, request.url);
    if (pathname !== "/") url.searchParams.set("next", `${pathname}${search}`);
    return NextResponse.redirect(url);
  }

  // Advisor reaching an admin surface (/rules, /models, /scoring, /users,
  // /audit, /overview) → back to the advisor home. The API would return 403
  // anyway; this just avoids showing a broken screen.
  if (!canAccess(user.role, pathname)) {
    return NextResponse.redirect(new URL(homePathFor(user.role), request.url));
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    /*
     * Everything except:
     *  - /api/**            (the BFF route handler; FastAPI does the authz)
     *  - /_next/**          (build output, HMR, image optimisation)
     *  - static asset files
     */
    "/((?!api|_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico|txt|xml|webmanifest)$).*)",
  ],
};
