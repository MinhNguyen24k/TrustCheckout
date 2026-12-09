import {
  BarChart3,
  CreditCard,
  Database,
  FileText,
  Globe,
  LayoutDashboard,
  ListChecks,
  Moon,
  MessageCircle,
  ScanSearch,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Waypoints,
  LogOut,
  Building2,
  Plus,
} from 'lucide-react'
import { useState, Suspense } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth, useOrg } from '@/lib/auth'
import { useLang } from '@/lib/i18n'
import { useTheme } from '@/lib/theme'
import { cn } from '@/lib/utils'
import { ErrorBoundary } from './ErrorBoundary'
import { LoadingState } from './common'
import { LogoMark } from './LogoMark'
import { Button } from './ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from './ui/dialog'
import { Input } from './ui/input'
import { Label } from './ui/misc'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './ui/select'
import { orgApi } from '@/lib/api'
import { AssistantPanel } from '@/components/chat'
import { NotificationBell } from './NotificationBell'

const nav = [
  { to: '/app', icon: LayoutDashboard, key: 'overview' as const, end: true },
  { to: '/app/websites', icon: Globe, key: 'websites' as const },
  { to: '/app/audits', icon: ScanSearch, key: 'audits' as const },
  { to: '/app/findings', icon: ShieldAlert, key: 'findings' as const },
  { to: '/app/data', icon: Database, key: 'data' as const },
  { to: '/app/journey', icon: Waypoints, key: 'journey' as const },
  { to: '/app/process-mining', icon: BarChart3, key: 'processMining' as const },
  { to: '/app/risk', icon: ShieldAlert, key: 'risk' as const },
  { to: '/app/recommendations', icon: ListChecks, key: 'recommendations' as const },
  { to: '/app/reports', icon: FileText, key: 'reports' as const },
  { to: '/app/billing', icon: CreditCard, key: 'billing' as const },
  { to: '/app/settings', icon: Settings, key: 'settings' as const },
]

// Shown only to platform superadmins. The backend enforces the
// same check on every /admin endpoint — hiding the link is
// cosmetic only.
const adminNav = {
  to: '/app/admin',
  icon: ShieldCheck,
  key: 'admin' as const,
  end: false,
}

export function AppLayout() {
  const { t, lang, setLang } = useLang()
  const { theme, toggle } = useTheme()
  const { user, logout } = useAuth()
  const { org, orgs, selectOrg, refetchOrgs } = useOrg()
  const navigate = useNavigate()
  const location = useLocation()
  const [newOrgOpen, setNewOrgOpen] = useState(false)
  const [newOrgName, setNewOrgName] = useState('')
  const [newOrgError, setNewOrgError] = useState('')
  const [assistantOpen, setAssistantOpen] = useState(false)

  const createOrg = async () => {
    setNewOrgError('')
    try {
      const created = await orgApi.create(newOrgName.trim())
      setNewOrgOpen(false)
      setNewOrgName('')
      refetchOrgs()
      selectOrg(created.id)
    } catch (err) {
      setNewOrgError(err instanceof Error ? err.message : String(err))
    }
  }

  return (
    <div className="flex min-h-screen bg-background">
      <aside className="hidden w-64 shrink-0 flex-col border-r bg-card md:flex">
        <Link to="/" className="flex h-14 items-center gap-2 border-b px-4" title={t.appName}>
          <LogoMark />
          <span className="font-bold">{t.appName}</span>
        </Link>
        <nav className="flex-1 space-y-1 overflow-y-auto p-3">
          {[...nav, ...(user?.is_platform_admin ? [adminNav] : [])].map((item) => (
            <NavLink
              key={item.key}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors',
                  isActive
                    ? 'bg-accent text-accent-foreground'
                    : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground',
                )
              }
            >
              <item.icon className="h-4 w-4" />
              {t[item.key]}
            </NavLink>
          ))}
        </nav>
        <div className="border-t p-3">
          <div className="text-xs text-muted-foreground">
            {user?.email}
            <br />
            {user?.email_verified ? '✓ Email verified' : 'Email chưa xác minh'}
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center gap-2 border-b bg-card px-4">
          <div className="flex items-center gap-2">
            <Building2 className="h-4 w-4 text-muted-foreground" />
            {orgs.length > 0 ? (
              <Select
                value={org?.id ?? ''}
                onValueChange={(id) => selectOrg(id)}
              >
                <SelectTrigger className="w-56">
                  <SelectValue placeholder={t.selectOrganization} />
                </SelectTrigger>
                <SelectContent>
                  {orgs.map((o) => (
                    <SelectItem key={o.id} value={o.id}>
                      {o.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            ) : (
              <span className="text-sm text-muted-foreground">
                {t.noOrganization}
              </span>
            )}
            <Button variant="ghost" size="icon" onClick={() => setNewOrgOpen(true)} title={t.newOrganization}>
              <Plus className="h-4 w-4" />
            </Button>
          </div>
          <div className="ml-auto flex items-center gap-1">
            <NotificationBell />
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setAssistantOpen(true)}
              title={t.chatAssistant}
            >
              <MessageCircle className="h-4 w-4" />
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setLang(lang === 'vi' ? 'en' : 'vi')}>
              {lang === 'vi' ? 'EN' : 'VI'}
            </Button>
            <Button variant="ghost" size="icon" onClick={toggle} title="Theme">
              {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={() => void logout().then(() => navigate('/'))}
              title={t.signOut}
            >
              <LogOut className="h-4 w-4" />
            </Button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-6">
          {/*
            Suspense + error boundary live *inside* the layout, so the
            sidebar and header stay visible while a lazy page chunk
            loads, and a page crash shows the fallback here instead of
            blanking the whole app. The key resets the boundary when
            the user navigates to another route.
          */}
          <ErrorBoundary key={location.pathname}>
            <Suspense fallback={<LoadingState />}>
              <Outlet />
            </Suspense>
          </ErrorBoundary>
        </main>
      </div>

      <Dialog open={newOrgOpen} onOpenChange={setNewOrgOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t.newOrganization}</DialogTitle>
            <DialogDescription>{t.organizations}</DialogDescription>
          </DialogHeader>
          <div className="space-y-2">
            <Label htmlFor="org-name">{t.organizations}</Label>
            <Input
              id="org-name"
              value={newOrgName}
              onChange={(e) => setNewOrgName(e.target.value)}
              placeholder="Acme Shop"
            />
            {newOrgError ? <p className="text-sm text-destructive">{newOrgError}</p> : null}
            <Button onClick={() => void createOrg()} disabled={!newOrgName.trim()}>
              {t.create}
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      <AssistantPanel
        orgId={org?.id ?? null}
        open={assistantOpen}
        onOpenChange={setAssistantOpen}
      />
    </div>
  )
}
