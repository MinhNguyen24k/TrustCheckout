import { useEffect, useState } from "react";
import { getHealth } from "./lib/api";

type HealthState = "loading" | "ok" | "unreachable";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

/**
 * Phase 1 skeleton home page.
 *
 * It shows only two facts, both labelled: that this is a skeleton,
 * and whether the Backend health endpoint answers. It is NOT a
 * dashboard, and it displays no business data, KPIs or demo metrics.
 */
export default function App() {
  const [health, setHealth] = useState<HealthState>("loading");

  useEffect(() => {
    let cancelled = false;
    getHealth()
      .then((data) => {
        if (!cancelled) setHealth(data.status === "ok" ? "ok" : "unreachable");
      })
      .catch(() => {
        if (!cancelled) setHealth("unreachable");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main className="flex min-h-screen items-center justify-center bg-zinc-50 text-zinc-900">
      <div className="max-w-xl rounded-xl border bg-white p-8 shadow-sm">
        <p className="text-xs font-semibold uppercase tracking-widest text-zinc-500">
          Skeleton — Phase 1
        </p>
        <h1 className="mt-2 text-3xl font-bold">TrustCheckout</h1>
        <p className="mt-2 text-zinc-600">
          E-Commerce Trust &amp; Checkout Intelligence Platform.
          This is the Phase 1 skeleton only: no business pages, no
          authentication, and no business data exist yet.
        </p>
        <p className="mt-4 rounded-md bg-zinc-100 px-3 py-2 text-sm">
          Backend health ({API_URL}/api/v1/health):{" "}
          <strong>
            {health === "loading"
              ? "checking…"
              : health === "ok"
                ? "ok"
                : "unreachable — is the backend running?"}
          </strong>
        </p>
        <p className="mt-4 text-sm text-zinc-500">
          Next: Shadcn Admin migration (pending Alan providing the
          template), then Phase 2 — identity and website management.
        </p>
      </div>
    </main>
  );
}
