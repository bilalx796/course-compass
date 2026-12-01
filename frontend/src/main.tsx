import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router-dom";
import { queryClient, setNavigator } from "./auth/session";
import { createRouter } from "./router";
import "./styles/global.css";

// No top-level await (Vite 5's default build target doesn't allow it), so start() is async.
async function start() {
  if (import.meta.env.MODE === "mock") {
    // Mock mode only: swap the transport before the first render, so no request reaches the
    // real API. A production build has no mock code (the dynamic import is dropped).
    const { installMocks } = await import("./mocks");
    installMocks();
  }

  const router = createRouter();
  setNavigator({
    navigate: (to, options) => void router.navigate(to, options),
    pathname: () => router.state.location.pathname,
  });

  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </StrictMode>,
  );
}

void start();
