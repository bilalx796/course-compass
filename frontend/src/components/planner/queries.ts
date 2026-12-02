// Planner queries (docs/spec.md → Frontend structure → Step 5 → Data).

import { keepPreviousData, useQueries, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { getAudit } from "../../api/programs";
import { getCourse, searchCatalog } from "../../api/courses";
import { getPlan, listPlans, projectPlan, wouldCount } from "../../api/plans";
import type { ProjectIn, WouldCountIn } from "../../api/types";
import { auditKey } from "../audit/queries";
import { courseKey } from "../record/queries";

export const PLANS_KEY = ["plans"] as const;
export const PROJECTION_PREFIX = ["plans", "project"] as const;

export function planKey(id: number) {
  return ["plans", id] as const;
}

export function usePlans() {
  return useQuery({ queryKey: PLANS_KEY, queryFn: listPlans });
}

export function usePlan(id: number) {
  return useQuery({ queryKey: planKey(id), queryFn: () => getPlan(id) });
}

/** A value that only changes after `ms` without changes (compared as JSON). */
export function useDebounced<T>(value: T, ms: number): T {
  const json = JSON.stringify(value);
  const [settled, setSettled] = useState(json);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(json), ms);
    return () => window.clearTimeout(timer);
  }, [json, ms]);
  return JSON.parse(settled) as T;
}

/**
 * The projection, 300 ms after the last edit, keyed by the plan's content: a late answer for an
 * older body lands in its own key and never replaces the current results. Meanwhile the previous
 * results stay (marked as placeholder, shown dimmed with "Updating…").
 */
export function useProjection(body: ProjectIn | null) {
  const settled = useDebounced(body, 300);
  return useQuery({
    queryKey: [...PROJECTION_PREFIX, settled],
    queryFn: () => projectPlan(settled as ProjectIn),
    enabled: settled !== null,
    placeholderData: keepPreviousData,
  });
}

export function useWouldCount(body: WouldCountIn | null) {
  return useQuery({
    queryKey: ["plans", "would-count", body],
    queryFn: () => wouldCount(body as WouldCountIn),
    enabled: body !== null && body.candidates.length > 0,
  });
}

/** Catalog search, 250 ms after typing stops, at least 2 characters. */
export function useCatalogSearch(q: string) {
  const settled = useDebounced(q.trim(), 250);
  return useQuery({
    queryKey: ["courses", "catalog", settled],
    queryFn: () => searchCatalog(settled),
    enabled: settled.length >= 2,
  });
}

/** Current-path audits for the projected programs. */
export function useCurrentAudits(slugs: string[]) {
  return useQueries({
    queries: slugs.map((slug) => ({ queryKey: auditKey(slug), queryFn: () => getAudit(slug) })),
  });
}

/** Code and title for entries that don't carry them (an advisor draft). One failure: no retry. */
export function useCourseFacts(courseIds: string[]) {
  return useQueries({
    queries: courseIds.map((id) => ({ queryKey: courseKey(id), queryFn: () => getCourse(id), retry: false })),
  });
}
