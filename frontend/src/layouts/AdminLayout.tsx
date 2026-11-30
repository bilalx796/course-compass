import { NavLink, Outlet } from "react-router-dom";
import { useMe } from "../auth/useMe";
import { SignOutButton } from "../components/SignOutButton";

export function AdminLayout() {
  const { data: me } = useMe();
  return (
    <div className="admin">
      <header className="topbar">
        <div className="brand">Course Compass</div>
        <NavLink to="/admin" end className={({ isActive }) => (isActive ? "active" : "")}>
          Programs
        </NavLink>
        <span className="spacer" />
        <b data-testid="username">{me?.username}</b>
        <SignOutButton />
      </header>
      <Outlet />
    </div>
  );
}
