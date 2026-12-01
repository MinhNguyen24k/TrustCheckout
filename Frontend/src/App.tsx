import { Link, Outlet, useRouterState } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { getHealth } from "./lib/api";
import { useAuthStore } from "./stores/auth";
import { LanguageSwitcher } from "./components/LanguageSwitcher";
import { ThemeToggle } from "./components/ThemeToggle";
import { LogoutButton } from "./features/auth/LogoutButton";
import { OrganizationSwitcher } from "./features/organizations/OrganizationSwitcher";

/**
 * Root layout (Phase 2) — replaces the Phase 1 skeleton home page.
 *
 * Header: brand, nav (Dashboard / Organizations / Websites),
 * organisation switcher, language switcher (vi/en), theme toggle
 * (light/dark), signed-in email, log out. Auth pages (/login,
 * /register, /verify-email) render without the header.
 *
 * Footer: an honest Phase 2 note (Shadcn Admin migration still
 * pending) and the real Backend health status.
 */

const AUTH_PATHS = ["/login", "/register", "/verify-email"];

export default function RootLayout() {
  const { t } = useTranslation();
  const pathname = useRouterState({
    select: (state) => state.location.pathname,
  });
  const user = useAuthStore((s) => s.user);
  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: getHealth,
    staleTime: 60_000,
    retry: false,
  });

  if (AUTH_PATHS.includes(pathname)) {
    return (
      <main className="min-h-screen bg-background text-foreground">
        <Outlet />
      </main>
    );
  }

  const backendStatus = healthQuery.isError
    ? t("layout.backendUnreachable")
    : healthQuery.data
      ? healthQuery.data.status === "ok"
        ? t("layout.backendOk")
        : healthQuery.data.status
      : t("layout.backendChecking");

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="border-b border-border bg-card">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-3 px-4 py-3">
          <Link to="/" className="text-lg font-bold tracking-tight">
            TrustCheckout
          </Link>
          <nav
            className="flex items-center gap-1 text-sm"
            aria-label="TrustCheckout"
          >
            <Link
              to="/"
              activeOptions={{ exact: true }}
              className="rounded-md px-3 py-2 text-muted-foreground hover:bg-accent hover:text-accent-foreground"
            >
              {t("nav.dashboard")}
            </Link>
            <Link
              to="/overview"
              className="rounded-md px-3 py-2 text-muted-foreground hover:bg-accent hover:text-accent-foreground"
            >
              {t("nav.overview")}
            </Link>
            <Link
              to="/organizations"
              className="rounded-md px-3 py-2 text-muted-foreground hover:bg-accent hover:text-accent-foreground"
            >
              {t("nav.organizations")}
            </Link>
            <Link
              to="/websites"
              className="rounded-md px-3 py-2 text-muted-foreground hover:bg-accent hover:text-accent-foreground"
            >
              {t("nav.websites")}
            </Link>
          </nav>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <OrganizationSwitcher />
            <LanguageSwitcher />
            <ThemeToggle />
            {user ? (
              <span className="hidden max-w-55 truncate text-sm text-muted-foreground sm:inline">
                {user.email}
              </span>
            ) : null}
            <LogoutButton />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Outlet />
      </main>
      <footer className="mx-auto max-w-6xl px-4 pb-6 text-xs text-muted-foreground">
        {t("layout.footerNote")}{" "}
        <span aria-live="polite">
          {t("layout.backendStatus", { status: backendStatus })}
        </span>
      </footer>
    </div>
  );
}
