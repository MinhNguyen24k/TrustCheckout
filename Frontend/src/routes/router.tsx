import {
  createRootRoute,
  createRoute,
  createRouter,
  redirect,
} from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import RootLayout from "../App";
import { LoginForm } from "../features/auth/LoginForm";
import { RegisterForm } from "../features/auth/RegisterForm";
import { VerifyEmail } from "../features/auth/VerifyEmail";
import { AuditDetailPage } from "../features/audits/AuditDetailPage";
import { AuditListPage } from "../features/audits/AuditListPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { DataManagementPage } from "../features/data/DataManagementPage";
import { DatasetDetailPage } from "../features/data/DatasetDetailPage";
import { ImportWizardPage } from "../features/data/ImportWizardPage";
import { OverviewPage } from "../features/overview/OverviewPage";
import { OrganizationList } from "../features/organizations/OrganizationList";
import { WebsiteList } from "../features/websites/WebsiteList";
import { useAuthStore } from "../stores/auth";

/**
 * Code-based TanStack Router (Phase 2).
 *
 * Routes: /login, /register, /verify-email, / (dashboard,
 * protected), /organizations, /websites (both protected).
 * The root route hydrates the session from the HttpOnly cookie;
 * protected routes redirect to /login when there is no session,
 * and auth pages redirect to / when a session already exists.
 */

async function ensureHydrated(): Promise<void> {
  const { hydrated, hydrate } = useAuthStore.getState();
  if (!hydrated) await hydrate();
}

async function requireAuth(): Promise<void> {
  await ensureHydrated();
  if (!useAuthStore.getState().user) {
    throw redirect({ to: "/login" });
  }
}

async function redirectIfAuthenticated(): Promise<void> {
  await ensureHydrated();
  if (useAuthStore.getState().user) {
    throw redirect({ to: "/" });
  }
}

const rootRoute = createRootRoute({
  component: RootLayout,
  beforeLoad: ensureHydrated,
  notFoundComponent: NotFound,
});

function NotFound() {
  const { t } = useTranslation();
  return (
    <div className="p-8 text-center">
      <h1 className="text-xl font-bold">404</h1>
      <p className="mt-2 text-sm text-muted-foreground">
        {t("errors.pageNotFoundMessage")}
      </p>
    </div>
  );
}

const loginRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/login",
  component: LoginForm,
  beforeLoad: redirectIfAuthenticated,
});

const registerRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/register",
  component: RegisterForm,
  beforeLoad: redirectIfAuthenticated,
});

const verifyEmailRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/verify-email",
  component: VerifyEmail,
});

const dashboardRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: DashboardPage,
  beforeLoad: requireAuth,
});

const overviewRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/overview",
  component: OverviewPage,
  beforeLoad: requireAuth,
});

const organizationsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/organizations",
  component: OrganizationList,
  beforeLoad: requireAuth,
});

const websitesRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/websites",
  component: WebsiteList,
  beforeLoad: requireAuth,
});

const dataManagementRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/websites/$websiteId/data",
  component: DataManagementPage,
  beforeLoad: requireAuth,
});

const importWizardRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/websites/$websiteId/data/import/$jobId",
  component: ImportWizardPage,
  beforeLoad: requireAuth,
});

const datasetDetailRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/datasets/$datasetId",
  component: DatasetDetailPage,
  beforeLoad: requireAuth,
});

const auditListRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/websites/$websiteId/audits",
  component: AuditListPage,
  beforeLoad: requireAuth,
});

const auditDetailRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/audits/$auditId",
  component: AuditDetailPage,
  beforeLoad: requireAuth,
});

const routeTree = rootRoute.addChildren([
  loginRoute,
  registerRoute,
  verifyEmailRoute,
  dashboardRoute,
  overviewRoute,
  organizationsRoute,
  websitesRoute,
  dataManagementRoute,
  importWizardRoute,
  datasetDetailRoute,
  auditListRoute,
  auditDetailRoute,
]);

export const router = createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
