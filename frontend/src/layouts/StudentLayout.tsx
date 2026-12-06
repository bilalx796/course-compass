import { Outlet } from "react-router-dom";
import { useMe } from "../auth/useMe";
import { Brand } from "../components/Brand";
import { Footer } from "../components/Footer";
import { Nav } from "../components/Nav";
import { SignOutButton } from "../components/SignOutButton";
import { ThemeToggle } from "../components/ThemeToggle";

export function StudentLayout() {
  const { data: me } = useMe();
  return (
    <div className="app">
      <aside className="sidebar">
        <Brand />
        <Nav />
        <div className="user">
          <b data-testid="username">{me?.username}</b>
          <span>Student</span>
          {/* Restyle → Sidebar: under the username, always in view (the sidebar stays put). */}
          <div className="user-tools">
            <ThemeToggle className="theme-toggle compact" />
            <SignOutButton className="btn btn-sidebar" />
          </div>
        </div>
      </aside>
      <div className="main-column">
        <Outlet />
        <Footer />
      </div>
    </div>
  );
}
