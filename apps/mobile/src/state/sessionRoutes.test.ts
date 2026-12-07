import { describe, expect, it } from "vitest";
import { canExploreBeforeBaseline, sessionRedirect, signInTicket } from "./sessionRoutes";

describe("public landing and email sign-in routes", () => {
  it.each(["/", "/welcome", "/profile", "/course/c1", "/player/ku-a"])("opens the landing page instead of a protected route: %s", (pathname) => {
    expect(sessionRedirect("signedOut", pathname)).toBe("/landing");
  });

  it.each(["/landing", "/signin"])("allows signed-out users through the public flow: %s", (pathname) => {
    // usePathname excludes query parameters, so /signin?mode=signup and emailed tickets remain accessible.
    expect(sessionRedirect("signedOut", pathname)).toBeNull();
    expect(sessionRedirect("signedIn", pathname)).toBe("/");
  });

  it("waits for saved-session loading and keeps signed-in users on their course", () => {
    expect(sessionRedirect("loading", "/")).toBeNull();
    expect(sessionRedirect("loading", "/signin")).toBeNull();
    expect(sessionRedirect("signedIn", "/course/c1")).toBeNull();
  });
});

describe("exploring while uploaded materials finish processing", () => {
  it.each(["/", "/profile", "/course/c1", "/course/c1/files"])("does not interrupt browsing when the baseline becomes ready: %s", (pathname) => {
    expect(canExploreBeforeBaseline(pathname)).toBe(true);
  });

  it("lets a student delete their account without taking the check first", () => {
    expect(canExploreBeforeBaseline("/delete-account")).toBe(true);
  });

  it.each(["/player/ku-a","/course/c1/feed", "/course/c1/lecture/1"])("still requires the baseline before learning: %s", (pathname) => {
    expect(canExploreBeforeBaseline(pathname)).toBe(false);
  });
});

describe("the ticket in the link that opened the app", () => {
  const ticket = "abcDEF_123-abcDEF_123-abc";
  it.each([`exp://10.0.0.1:8081/--/signin?ticket=${ticket}`, `syllabyte://signin?ticket=${ticket}`, `exp://h:1/--/signin?mode=signup&ticket=${ticket}`])(
    "is found in %s", (url) => expect(signInTicket(url)).toBe(ticket));
  it.each([null, undefined, "", "exp://10.0.0.1:8081", "exp://h:1/--/signin", `exp://h:1/--/profile?ticket=${ticket}`, "exp://h:1/--/signin?ticket=short", "not a url"])(
    "is nothing in %s", (url) => expect(signInTicket(url)).toBeNull());
});
