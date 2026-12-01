import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { router } from "./routes/router";
import "./lib/i18n";
import { initTheme } from "./lib/theme";
import "./index.css";

// Phase 2: TanStack Router is wired (routes in src/routes/router.tsx)
// and i18n is initialised before first render (default: Vietnamese).
// The theme class on <html> was already set by the inline script in
// index.html to avoid a flash; re-apply it here as well.
initTheme();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 30_000,
    },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
