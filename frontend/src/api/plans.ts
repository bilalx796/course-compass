// Plan endpoints (docs/spec.md → API → Endpoints → Plans; Projection and would-count-toward).

import { api } from "./api";
import type { PlanIn, PlanOut, PlanSummary, Projection, ProjectIn, WouldCount, WouldCountIn } from "./types";

export function listPlans(): Promise<PlanSummary[]> {
  return api<PlanSummary[]>("/api/plans");
}

export function getPlan(id: number): Promise<PlanOut> {
  return api<PlanOut>(`/api/plans/${id}`);
}

export function createPlan(plan: PlanIn): Promise<PlanOut> {
  return api<PlanOut>("/api/plans", { method: "POST", body: plan });
}

export function updatePlan(id: number, plan: PlanIn): Promise<PlanOut> {
  return api<PlanOut>(`/api/plans/${id}`, { method: "PUT", body: plan });
}

export function deletePlan(id: number): Promise<void> {
  return api<void>(`/api/plans/${id}`, { method: "DELETE" });
}

export function projectPlan(body: ProjectIn): Promise<Projection> {
  return api<Projection>("/api/plans/project", { method: "POST", body });
}

export function wouldCount(body: WouldCountIn): Promise<WouldCount> {
  return api<WouldCount>("/api/plans/would-count", { method: "POST", body });
}
