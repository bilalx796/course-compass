// Layouts and routes (docs/spec.md → Frontend structure → Layouts and routes; Screens table).

import { createBrowserRouter, Outlet } from "react-router-dom";
import { RequireRole } from "./auth/RequireRole";
import { SessionBoundary } from "./auth/SessionBoundary";
import { AdminLayout } from "./layouts/AdminLayout";
import { StudentLayout } from "./layouts/StudentLayout";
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

export function createRouter() {
  return createBrowserRouter([
    {
      // Every route sits under the boundary, so ending a session remounts the whole tree.
      element: (
        <SessionBoundary>
          <Outlet />
        </SessionBoundary>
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
          children: [
            { path: "/record", element: <RecordPage /> },
            // Bare /audit's redirect to a declared program comes with the audit screen (step 3).
            { path: "/audit", element: <AuditPage /> },
            { path: "/audit/:slug", element: <AuditPage /> },
            { path: "/discover", element: <DiscoverPage /> },
            { path: "/advisor", element: <AdvisorPage /> },
            { path: "/planner", element: <PlannerPage /> },
            { path: "/planner/:id", element: <PlannerPage /> },
          ],
        },
        {
          element: (
            <RequireRole role="admin">
              <AdminLayout />
            </RequireRole>
          ),
          children: [
            { path: "/admin", element: <AdminProgramsPage /> },
            { path: "/admin/versions/:id", element: <AdminReviewPage /> },
            { path: "/admin/imports/:id", element: <AdminReviewPage /> },
          ],
        },
        { path: "*", element: <NotFound /> },
      ],
    },
  ]);
}
