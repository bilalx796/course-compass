import { Link } from "react-router-dom";

export function NotFound() {
  return (
    <main className="page-state">
      <p>Page not found.</p>
      <Link to="/">Go home</Link>
    </main>
  );
}
