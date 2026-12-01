// The student sidebar nav: screens 2–6 of docs/spec.md → Screens.

import { NavLink } from "react-router-dom";

const ITEMS = [
  { to: "/record", label: "My record" },
  { to: "/audit", label: "Degree audit" },
  { to: "/discover", label: "Explore programs" },
  { to: "/advisor", label: "Advisor" },
  { to: "/planner", label: "Planner" },
];

export function Nav() {
  return (
    <nav className="nav" aria-label="Main">
      {ITEMS.map((item) => (
        <NavLink key={item.to} to={item.to} className={({ isActive }) => (isActive ? "active" : "")}>
          {item.label}
        </NavLink>
      ))}
    </nav>
  );
}
