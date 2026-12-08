// The student sidebar nav: screens 2–6 of docs/spec.md → Screens, with the labels and icons of
// Frontend structure → Restyle → Navigation and titles (each page's <h1> is its label).

import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { AdvisorIcon, AuditIcon, ExploreIcon, PlannerIcon, RecordIcon } from "./Icons";

const ITEMS: { to: string; label: string; icon: ReactNode }[] = [
  { to: "/record", label: "Academic Record", icon: <RecordIcon /> },
  { to: "/audit", label: "Degree Audit", icon: <AuditIcon /> },
  { to: "/discover", label: "Explore Programs", icon: <ExploreIcon /> },
  { to: "/advisor", label: "Advisor", icon: <AdvisorIcon /> },
  { to: "/planner", label: "Planner", icon: <PlannerIcon /> },
];

export function Nav() {
  return (
    <nav className="nav" aria-label="Main">
      {ITEMS.map((item) => (
        <NavLink key={item.to} to={item.to} className={({ isActive }) => (isActive ? "active" : "")}>
          {item.icon}
          <span>{item.label}</span>
        </NavLink>
      ))}
    </nav>
  );
}
