import { Outlet } from "react-router-dom";
import { useMe } from "../auth/useMe";
import { Footer } from "../components/Footer";
import { Nav } from "../components/Nav";
import { SignOutButton } from "../components/SignOutButton";

export function StudentLayout() {
  const { data: me } = useMe();
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">Course Compass</div>
        <Nav />
        <div className="user">
          <b data-testid="username">{me?.username}</b>
          <span>Student</span>
          <SignOutButton className="btn btn-sidebar" />
        </div>
      </aside>
      <div className="main-column">
        <Outlet />
        <Footer />
      </div>
    </div>
  );
}
