import type { Session } from "./session";

export const isAuthPage = (pathname: string): boolean => pathname === "/landing" || pathname === "/signin";

/**
 * Browsing remains available when background processing makes the first baseline ready. Learning still requires it.
 * Deleting the account never waits for the check (Apple requires that it can be done from the app).
 */
export const canExploreBeforeBaseline = (pathname: string): boolean =>
  pathname === "/" || pathname === "/profile" || pathname === "/delete-account" || /^\/course\/[^/]+(?:\/files)?$/.test(pathname);

/** Keep public entry pages accessible, including the emailed /signin link, and protect the rest of the app. */
export function sessionRedirect(status: Session["status"], pathname: string): "/landing" | "/" | null {
  if (status === "signedOut" && !isAuthPage(pathname)) return "/landing";
  if (status === "signedIn" && isAuthPage(pathname)) return "/";
  return null;
}

/** The ticket in a sign-in link that opened the app (exp://host/--/signin?ticket=…, syllabyte://signin?ticket=…). */
export function signInTicket(url: string | null | undefined): string | null {
  const match = /^[a-z][a-z0-9+.-]*:\/\/(?:[^?#]*\/)?signin\/?\?([^#]*)/i.exec(url ?? "");
  const value = match?.[1].split("&").find((part) => part.startsWith("ticket="))?.slice("ticket=".length);
  return value && /^[A-Za-z0-9_-]{20,}$/.test(value) ? value : null;
}
