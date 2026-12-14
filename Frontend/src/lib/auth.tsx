import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { apiErrorStatus, authApi, isTransientApiError, orgApi, refreshSessionProactively } from './api'
import type { Organization, User } from './types'

interface AuthCtx {
  user: User | null
  loading: boolean
  refresh: () => Promise<void>
  logout: () => Promise<void>
}

const Ctx = createContext<AuthCtx>({
  user: null,
  loading: true,
  refresh: async () => undefined,
  logout: async () => undefined,
})

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    try {
      const me = await authApi.me()
      setUser(me)
    } catch (err) {
      /* Batch 26.84: only a real auth rejection means logged out.
       * A transient failure (backend waking up) must not bounce a
       * signed-in user to the login page — keep the current user
       * and let the next request / proactive renewal recover. On
       * first load there is no user yet, so fall through to null. */
      if (!isTransientApiError(err)) setUser(null)
      else if (apiErrorStatus(err) === 401) setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  /* Batch 26.86: a request whose silent refresh truly failed
   * (session revoked/expired) broadcasts this event; clearing the
   * user sends the app back to the login page instead of leaving
   * "Authentication required" error cards on every page. */
  useEffect(() => {
    const onExpired = () => setUser(null)
    window.addEventListener('tc-auth-expired', onExpired)
    return () => window.removeEventListener('tc-auth-expired', onExpired)
  }, [])

  /* Batch 26.84: renew the 15-minute access token proactively
   * every 12 minutes while signed in (and when the tab becomes
   * visible again after sleep), instead of discovering the
   * expiry on the next click. Transient failures are ignored —
   * the next tick retries; a real 401 ends the session. */
  useEffect(() => {
    if (!user) return
    let cancelled = false
    const renew = () => {
      refreshSessionProactively().catch((err) => {
        if (!cancelled && apiErrorStatus(err) === 401) {
          /* Another tab may already hold a fresh cookie; re-probe
           * /auth/me (which itself recovers via refresh) before
           * treating the session as gone. */
          void refresh()
        }
      })
    }
    const timer = window.setInterval(renew, 12 * 60_000)
    const onVisible = () => {
      if (document.visibilityState === 'visible') renew()
    }
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('focus', onVisible)
    return () => {
      cancelled = true
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('focus', onVisible)
    }
  }, [user, refresh])

  const logout = useCallback(async () => {
    try {
      await authApi.logout()
    } catch {
      /* already logged out server-side */
    }
    setUser(null)
    qc.clear()
  }, [qc])

  return (
    <Ctx.Provider value={{ user, loading, refresh, logout }}>
      {children}
    </Ctx.Provider>
  )
}

export function useAuth() {
  return useContext(Ctx)
}

/* ---------------- Selected organization ---------------- */

interface OrgCtx {
  org: Organization | null
  orgs: Organization[]
  orgsLoading: boolean
  selectOrg: (id: string) => void
  refetchOrgs: () => void
}

const OrgContext = createContext<OrgCtx>({
  org: null,
  orgs: [],
  orgsLoading: true,
  selectOrg: () => undefined,
  refetchOrgs: () => undefined,
})

export function OrgProvider({
  children,
  user,
}: {
  children: ReactNode
  user: User | null
}) {
  const [selectedId, setSelectedId] = useState<string | null>(() =>
    localStorage.getItem('tc-org-id'),
  )
  const { data, isLoading, refetch } = useQuery({
    queryKey: ['orgs'],
    queryFn: async () => {
      const page = await orgApi.list()
      return page.items
    },
    enabled: !!user,
    staleTime: 60_000,
  })
  const orgs = data ?? []

  // A stored org id can go stale (e.g. the user switched local folders /
  // databases): if it is not in the current org list, fall back to the
  // first org instead of leaving `org` null forever.
  useEffect(() => {
    if (!user || orgs.length === 0) return
    if (!selectedId || !orgs.some((o) => o.id === selectedId)) {
      setSelectedId(orgs[0].id)
      localStorage.setItem('tc-org-id', orgs[0].id)
    }
  }, [user, orgs, selectedId])

  const selectOrg = (id: string) => {
    setSelectedId(id)
    localStorage.setItem('tc-org-id', id)
  }

  const org = orgs.find((o) => o.id === selectedId) ?? null

  return (
    <OrgContext.Provider
      value={{
        org,
        orgs,
        orgsLoading: isLoading,
        selectOrg,
        refetchOrgs: () => void refetch(),
      }}
    >
      {children}
    </OrgContext.Provider>
  )
}

export function useOrg() {
  return useContext(OrgContext)
}
