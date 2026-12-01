// The app's route patterns per role and the remembered-page target check
// (docs/spec.md → Frontend structure → Remembered page → Target check, Layouts and routes).
// router.tsx builds the router from these same lists, so the check and the router can't drift.

import { matchRoutes } from "react-router-dom";
import type { Role } from "./api/types";

export const STUDENT_PATHS = [
  "/record",
  "/audit",
  "/audit/:slug",
  "/discover",
  "/advisor",
  "/planner",
  "/planner/:id",
] as const;

export const ADMIN_PATHS = ["/admin", "/admin/versions/:id", "/admin/imports/:id"] as const;

export type StudentPath = (typeof STUDENT_PATHS)[number];
export type AdminPath = (typeof ADMIN_PATHS)[number];

const PATHS_BY_ROLE: Record<Role, readonly string[]> = {
  student: STUDENT_PATHS,
  admin: ADMIN_PATHS,
};

export function homeFor(role: Role): string {
  return role === "admin" ? "/admin" : "/record";
}

/**
 * Whether a role may be sent to this pathname: it starts with one slash, has no backslash (raw or
 * %5C), and matches one of that role's own routes. `/`, `/signin` and unknown paths never match.
 */
export function canSee(role: Role, pathname: string): boolean {
  if (!pathname.startsWith("/") || pathname.startsWith("//")) return false;
  if (pathname.includes("\\") || /%5c/i.test(pathname)) return false;
  const routes = PATHS_BY_ROLE[role].map((path) => ({ path }));
  return matchRoutes(routes, pathname) !== null;
}

export interface TargetLocation {
  pathname: string;
  search?: string;
  hash?: string;
}

/**
 * Where sign-in or sign-up goes: the remembered location if the role may see its pathname (search
 * and hash kept when each is empty or starts with "?" / "#", else dropped), otherwise home.
 */
export function targetFor(role: Role, from: TargetLocation | null | undefined): string {
  if (!from || typeof from.pathname !== "string" || !canSee(role, from.pathname)) {
    return homeFor(role);
  }
  const keep = (value: unknown, mark: string) =>
    typeof value === "string" && (value === "" || value.startsWith(mark)) ? value : "";
  return from.pathname + keep(from.search, "?") + keep(from.hash, "#");
}
