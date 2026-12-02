// Layouts and routes (docs/spec.md → Frontend structure → Layouts and routes; Screens table).

import type { ReactElement } from "react";
import { createBrowserRouter, Outlet } from "react-router-dom";
import { AccountNotice } from "./auth/AccountNotice";
import { RequireRole } from "./auth/RequireRole";
import { SessionBoundary } from "./auth/SessionBoundary";
import { AdminLayout } from "./layouts/AdminLayout";
import { StudentLayout } from "./layouts/StudentLayout";
import { AdminImportPage } from "./pages/AdminImportPage";
import { AdminProgramsPage } from "./pages/AdminProgramsPage";
import { AdminReviewPage } from "./pages/AdminReviewPage";
import { AdvisorPage } from "./pages/AdvisorPage";
import { AuditPage } from "./pages/AuditPage";
import { DiscoverPage } from "./pages/DiscoverPage";
import { NotFound } from "./pages/NotFound";
import { PlannerPage } from "./pages/PlannerPage";
import { RecordPage } from "./pages/RecordPage";
import { RootRedirect } from "./pages/RootRedirect";
import { SignInPage } from "./pages/SignInPage";
import { ADMIN_PATHS, STUDENT_PATHS, type AdminPath, type StudentPath } from "./routes";

// One page per pattern in routes.ts; the Record types make tsc fail if a pattern has no page.
// /audit and /audit/:slug share AuditPage (bare /audit redirects, Step 3b).
const STUDENT_PAGES: Record<StudentPath, ReactElement> = {
  "/record": <RecordPage />,
  "/audit": <AuditPage />,
  "/audit/:slug": <AuditPage />,
  "/discover": <DiscoverPage />,
  "/advisor": <AdvisorPage />,
  "/planner": <PlannerPage />,
  "/planner/:id": <PlannerPage />,
};

const ADMIN_PAGES: Record<AdminPath, ReactElement> = {
  "/admin": <AdminProgramsPage />,
  "/admin/versions/:id": <AdminReviewPage />,
  "/admin/imports/:id": <AdminImportPage />,
};

export function createRouter() {
  return createBrowserRouter([
    {
      // Every route sits under the boundary, so ending a session remounts the whole tree. The
      // account notice sits outside it, so it survives that reset (Signed-in state → Expected user).
      element: (
        <>
          <AccountNotice />
          <SessionBoundary>
            <Outlet />
          </SessionBoundary>
        </>
      ),
      children: [
        { path: "/", element: <RootRedirect /> },
        { path: "/signin", element: <SignInPage /> },
        {
          element: (
            <RequireRole role="student">
              <StudentLayout />
            </RequireRole>
          ),
          children: STUDENT_PATHS.map((path) => ({ path, element: STUDENT_PAGES[path] })),
        },
        {
          element: (
            <RequireRole role="admin">
              <AdminLayout />
            </RequireRole>
          ),
          children: ADMIN_PATHS.map((path) => ({ path, element: ADMIN_PAGES[path] })),
        },
        { path: "*", element: <NotFound /> },
      ],
    },
  ]);
}
