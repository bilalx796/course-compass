import { NavLink, Outlet } from "react-router-dom";
import { useMe } from "../auth/useMe";
import { Brand } from "../components/Brand";
import { ProgramsIcon } from "../components/Icons";
import { SignOutButton } from "../components/SignOutButton";
import { ThemeToggle } from "../components/ThemeToggle";

export function AdminLayout() {
  const { data: me } = useMe();
  return (
    <div className="admin">
      <header className="topbar">
        <Brand size={36} />
        <NavLink to="/admin" end className={({ isActive }) => (isActive ? "active" : "")}>
          <ProgramsIcon />
          <span>Programs</span>
        </NavLink>
        <span className="spacer" />
        <ThemeToggle className="theme-toggle compact" />
        <b data-testid="username">{me?.username}</b>
        <SignOutButton />
      </header>
      <Outlet />
    </div>
  );
}
