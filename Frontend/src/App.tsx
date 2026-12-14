import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/layout'
import { LoadingState } from './components/common'
import { ErrorBoundary } from './components/ErrorBoundary'
import { AuthProvider, OrgProvider, useAuth } from './lib/auth'
import { isTransientApiError } from './lib/api'
import { LangProvider } from './lib/i18n'
import { ThemeProvider } from './lib/theme'

// Route-based code splitting: each page is its own chunk so the
// initial bundle stays under Vite's 500 kB warning limit.
const AdminPage = lazy(() =>
  import('./pages/admin').then((m) => ({ default: m.AdminPage })),
)
const AuditsPage = lazy(() =>
  import('./pages/audits').then((m) => ({ default: m.AuditsPage })),
)
const LoginPage = lazy(() =>
  import('./pages/auth').then((m) => ({ default: m.LoginPage })),
)
const RegisterPage = lazy(() =>
  import('./pages/auth').then((m) => ({ default: m.RegisterPage })),
)
const VerifyEmailPage = lazy(() =>
  import('./pages/auth').then((m) => ({ default: m.VerifyEmailPage })),
)
const ForgotPasswordPage = lazy(() =>
  import('./pages/auth').then((m) => ({ default: m.ForgotPasswordPage })),
)
const ResetPasswordPage = lazy(() =>
  import('./pages/auth').then((m) => ({ default: m.ResetPasswordPage })),
)
const BillingPage = lazy(() =>
  import('./pages/billing').then((m) => ({ default: m.BillingPage })),
)
const SepayTransferPage = lazy(() =>
  import('./pages/sepay-transfer').then((m) => ({ default: m.SepayTransferPage })),
)
const DataPage = lazy(() =>
  import('./pages/data').then((m) => ({ default: m.DataPage })),
)
const FindingsPage = lazy(() =>
  import('./pages/findings').then((m) => ({ default: m.FindingsPage })),
)
const JourneyPage = lazy(() =>
  import('./pages/journey').then((m) => ({ default: m.JourneyPage })),
)
const LandingPage = lazy(() =>
  import('./pages/landing').then((m) => ({ default: m.LandingPage })),
)
const OverviewPage = lazy(() =>
  import('./pages/overview').then((m) => ({ default: m.OverviewPage })),
)
const ProcessMiningPage = lazy(() =>
  import('./pages/process-mining').then((m) => ({ default: m.ProcessMiningPage })),
)
const RecommendationsPage = lazy(() =>
  import('./pages/recommendations').then((m) => ({ default: m.RecommendationsPage })),
)
const ReportsPage = lazy(() =>
  import('./pages/reports').then((m) => ({ default: m.ReportsPage })),
)
const RiskPage = lazy(() =>
  import('./pages/risk').then((m) => ({ default: m.RiskPage })),
)
const SettingsPage = lazy(() =>
  import('./pages/settings').then((m) => ({ default: m.SettingsPage })),
)
const WebsitesPage = lazy(() =>
  import('./pages/websites').then((m) => ({ default: m.WebsitesPage })),
)

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      /* Batch 26.84: a waking free-tier backend can outlast the
       * 15s request timeout several times in a row. Transient
       * failures (timeout / no response / gateway errors) retry
       * up to 3 times with backoff so the page recovers by
       * itself instead of showing a manual "Thử lại" error;
       * real errors keep the previous single retry. */
      retry: (failureCount, error) =>
        isTransientApiError(error) ? failureCount < 3 : failureCount < 1,
      retryDelay: (attempt) => Math.min(1_000 * 2 ** attempt, 8_000),
      staleTime: 30_000,
    },
  },
})

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth()
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-muted-foreground">
        Loading…
      </div>
    )
  }
  if (!user) return <Navigate to="/login" replace />
  return <>{children}</>
}

function AppRoutes() {
  const { user } = useAuth()
  return (
    <OrgProvider user={user}>
      {/* Top-level backstop: a render error anywhere must show the
          fallback, never a blank app. Page-level crashes are caught
          nearer, by the boundary inside AppLayout (sidebar stays). */}
      <ErrorBoundary>
        <Suspense fallback={<LoadingState />}>
          <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/verify-email" element={<VerifyEmailPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route
          path="/app"
          element={
            <RequireAuth>
              <AppLayout />
            </RequireAuth>
          }
        >
          <Route index element={<OverviewPage />} />
          <Route path="websites" element={<WebsitesPage />} />
          <Route path="audits" element={<AuditsPage />} />
          <Route path="findings" element={<FindingsPage />} />
          <Route path="data" element={<DataPage />} />
          <Route path="journey" element={<JourneyPage />} />
          <Route path="process-mining" element={<ProcessMiningPage />} />
          <Route path="risk" element={<RiskPage />} />
          <Route path="recommendations" element={<RecommendationsPage />} />
          <Route path="reports" element={<ReportsPage />} />
          <Route path="billing" element={<BillingPage />} />
          <Route path="billing/sepay-transfer" element={<SepayTransferPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="admin" element={<AdminPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
      </ErrorBoundary>
    </OrgProvider>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <LangProvider>
        <ThemeProvider>
          <AuthProvider>
            <AppRoutes />
          </AuthProvider>
        </ThemeProvider>
      </LangProvider>
    </QueryClientProvider>
  )
}
