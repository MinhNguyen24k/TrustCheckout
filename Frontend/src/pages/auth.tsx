import { Eye, EyeOff, Moon, Sun } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError, authApi } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { useLang } from '@/lib/i18n'
import { landingCopy } from '@/lib/landingCopy'
import { useTheme } from '@/lib/theme'
import { Alert } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/misc'
import { LogoMark } from '@/components/LogoMark'

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (opts: {
            client_id: string
            callback: (res: { credential: string }) => void
          }) => void
          renderButton: (
            element: HTMLElement,
            options: {
              type?: 'standard' | 'icon'
              theme?: 'outline' | 'filled_blue' | 'filled_black'
              size?: 'large' | 'medium' | 'small'
              text?: 'signin_with' | 'signup_with' | 'continue_with' | 'signin'
              shape?: 'rectangular' | 'pill' | 'circle' | 'square'
              logo_alignment?: 'left' | 'center'
              width?: number
              locale?: string
            },
          ) => void
        }
      }
    }
  }
}

const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID as string | undefined

export function GoogleButton() {
  const { t, lang } = useLang()
  const { theme } = useTheme()
  const { refresh } = useAuth()
  const navigate = useNavigate()
  const [error, setError] = useState('')
  const [buttonWidth, setButtonWidth] = useState(320)
  const buttonRef = useRef<HTMLDivElement>(null)

  // Exchange the Google credential for a session. Kept in a ref so
  // the render effect below does not re-run when the auth context
  // re-renders.
  const callbackRef = useRef<(credential: string) => void>(() => {})
  useEffect(() => {
    callbackRef.current = (credential: string) => {
      authApi
        .loginGoogle(credential)
        .then(() => refresh())
        .then(() => navigate('/app'))
        .catch((err: unknown) => {
          setError(err instanceof ApiError ? err.message : String(err))
        })
    }
  })

  // Measure the button container when it mounts: Google's official
  // button takes an explicit pixel width (120-400), so clamp the
  // container width into that range.
  const measureRef = useCallback((el: HTMLDivElement | null) => {
    buttonRef.current = el
    if (!el) return
    const w = Math.min(400, Math.max(120, Math.floor(el.clientWidth)))
    setButtonWidth((prev) => (prev === w ? prev : w))
  }, [])

  // Keep tracking the container width after mount.
  useEffect(() => {
    const el = buttonRef.current
    if (!el) return
    const observer = new ResizeObserver(() => {
      const w = Math.min(400, Math.max(120, Math.floor(el.clientWidth)))
      setButtonWidth((prev) => (prev === w ? prev : w))
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  // Load the Google Identity Services script once and render Google's
  // official button into the container. Re-renders when the width,
  // theme or language changes: dark mode gets the black variant,
  // light mode the white outline variant, and the label follows the
  // app language. Size stays "medium" on purpose: Google only renders
  // the personalized "Sign in as <name>" button (with avatar + email)
  // at the large size, and Alan wants the plain generic label.
  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return
    let cancelled = false
    const render = () => {
      const el = buttonRef.current
      if (cancelled || !el || !window.google?.accounts?.id) return
      window.google.accounts.id.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: (res) => void callbackRef.current(res.credential),
      })
      el.innerHTML = ''
      window.google.accounts.id.renderButton(el, {
        type: 'standard',
        theme: theme === 'dark' ? 'filled_black' : 'outline',
        size: 'medium',
        text: 'signin_with',
        shape: 'rectangular',
        logo_alignment: 'left',
        width: buttonWidth,
        locale: lang,
      })
    }
    if (window.google?.accounts?.id) {
      render()
      return
    }
    const existing = document.querySelector(
      'script[src="https://accounts.google.com/gsi/client"]',
    )
    if (existing) {
      existing.addEventListener('load', render)
      return () => existing.removeEventListener('load', render)
    }
    const script = document.createElement('script')
    script.src = 'https://accounts.google.com/gsi/client'
    script.async = true
    script.defer = true
    script.onload = render
    script.onerror = () => {
      if (!cancelled) setError('Could not load Google Sign-In.')
    }
    document.head.appendChild(script)
    return () => {
      cancelled = true
    }
  }, [buttonWidth, theme, lang])

  if (!GOOGLE_CLIENT_ID) {
    return (
      <Button variant="outline" className="w-full" disabled title={t.googleUnavailable}>
        G {t.googleSignIn} — {t.notImplemented}
      </Button>
    )
  }

  return (
    <div className="space-y-2">
      <div ref={measureRef} className="flex min-h-10 w-full items-center justify-center" />
      {error ? <Alert>{error}</Alert> : null}
    </div>
  )
}

function PasswordInput({
  id,
  value,
  onChange,
  minLength,
  autoComplete,
  required,
}: {
  id: string
  value: string
  onChange: (v: string) => void
  minLength?: number
  autoComplete?: string
  required?: boolean
}) {
  const [show, setShow] = useState(false)
  return (
    <div className="relative">
      <Input
        id={id}
        type={show ? 'text' : 'password'}
        required={required}
        minLength={minLength}
        autoComplete={autoComplete}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="pr-11"
      />
      <button
        type="button"
        onClick={() => setShow((s) => !s)}
        aria-label={show ? 'Hide password' : 'Show password'}
        className="absolute right-1.5 top-1/2 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-md text-muted-foreground hover:text-foreground"
      >
        {show ? <EyeOff className="h-[19px] w-[19px]" /> : <Eye className="h-[19px] w-[19px]" />}
      </button>
    </div>
  )
}

function Divider({ label }: { label: string }) {
  return (
    <div className="my-6 flex items-center gap-3.5 text-[13.5px] text-muted-foreground">
      <span className="h-px flex-1 bg-border" />
      {label}
      <span className="h-px flex-1 bg-border" />
    </div>
  )
}

export function LoginPage() {
  const { t, lang } = useLang()
  const c = landingCopy[lang]
  const { refresh } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [slow, setSlow] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    setSlow(false)
    /* Batch 26.84: the free-tier backend may need a while to
     * wake up; say so instead of leaving a silent spinner that
     * looks like a hang. */
    const slowTimer = window.setTimeout(() => setSlow(true), 4_000)
    try {
      await authApi.login({ email, password })
      await refresh()
      navigate('/app')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err))
    } finally {
      window.clearTimeout(slowTimer)
      setBusy(false)
      setSlow(false)
    }
  }

  return (
    <AuthShell title={c.signinH} subtitle={c.signinSub} panel="signin">
      <GoogleButton />
      <Divider label={c.authOr} />
      <form onSubmit={(e) => void submit(e)} className="space-y-4">
        <div className="space-y-2">
          <Label htmlFor="email">{t.email}</Label>
          <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div className="space-y-2">
          <Label htmlFor="password">{t.password}</Label>
          <p className="-mt-1 text-[13px] text-muted-foreground">{c.authPwHint}</p>
          <PasswordInput
            id="password"
            value={password}
            onChange={setPassword}
            autoComplete="current-password"
            required
          />
        </div>
        <div className="flex justify-end">
          <Link to="/forgot-password" className="text-sm font-semibold text-primary underline-offset-2 hover:underline">
            {t.forgotPassword}
          </Link>
        </div>
        {error ? <Alert>{error}</Alert> : null}
        {busy && slow ? (
          <p className="text-sm text-muted-foreground">
            {lang === 'en'
              ? 'The server is waking up — this can take up to a minute. Please keep this tab open.'
              : 'Máy chủ đang khởi động lại, có thể mất tới một phút. Bạn giữ nguyên tab này nhé.'}
          </p>
        ) : null}
        <Button className="w-full bg-navy text-white hover:bg-navy-2" disabled={busy}>
          {busy
            ? lang === 'en'
              ? 'Signing in…'
              : 'Đang đăng nhập…'
            : t.login}
        </Button>
      </form>
      <p className="mt-5 text-center text-sm text-muted-foreground">
        {t.noAccount}{' '}
        <Link to="/register" className="font-bold text-foreground underline">
          {t.signUp}
        </Link>
      </p>
    </AuthShell>
  )
}

export function RegisterPage() {
  const { t, lang } = useLang()
  const c = landingCopy[lang]
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [done, setDone] = useState<{ devUrl?: string | null } | null>(null)
  const [busy, setBusy] = useState(false)
  const [resending, setResending] = useState(false)
  const [resent, setResent] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const res = await authApi.register({ name, email, password })
      setDone({ devUrl: res.dev_verification_url ?? null })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  const resend = async () => {
    setResending(true)
    try {
      await authApi.resendVerification(email)
      setResent(true)
    } catch {
      // The endpoint answers 200 for unknown addresses too, so a
      // failure here is a real transport error — stay silent and
      // let the user try again; the button stays enabled.
    } finally {
      setResending(false)
    }
  }

  if (done) {
    return (
      <AuthShell title={t.verifyEmailTitle}>
        <Alert tone="success">{t.verifyEmailHint}</Alert>
        {done.devUrl ? (
          <p className="mt-4 text-sm">
            Dev verification link:{' '}
            <a className="break-all text-primary underline" href={done.devUrl}>
              {done.devUrl}
            </a>
          </p>
        ) : (
          // No dev link means the server sent a real verification
          // email (mailer configured): tell the user to check the
          // inbox, with a resend for mail that never arrives.
          <>
            <p className="mt-4 text-sm text-muted-foreground">{t.verifyEmailSent}</p>
            {resent ? (
              <p className="mt-3 text-sm text-muted-foreground">{t.resendVerificationSent}</p>
            ) : (
              <Button
                variant="outline"
                className="mt-4 w-full"
                onClick={() => void resend()}
                disabled={resending}
              >
                {t.resendVerification}
              </Button>
            )}
          </>
        )}
        <Button className="mt-4 w-full" onClick={() => navigate('/login')}>
          {t.signIn}
        </Button>
      </AuthShell>
    )
  }

  return (
    <AuthShell title={c.signupH} subtitle={c.signupSub} panel="signup">
      <GoogleButton />
      <Divider label={c.authOr} />
      <form onSubmit={(e) => void submit(e)} className="space-y-4">
        <div className="space-y-2">
          <Label htmlFor="name">{t.name}</Label>
          <Input id="name" required value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="space-y-2">
          <Label htmlFor="email">{t.email}</Label>
          <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div className="space-y-2">
          <Label htmlFor="password">{t.password}</Label>
          <p className="-mt-1 text-[13px] text-muted-foreground">{c.authPwHint}</p>
          <PasswordInput
            id="password"
            value={password}
            onChange={setPassword}
            autoComplete="new-password"
            minLength={8}
            required
          />
        </div>
        {error ? <Alert>{error}</Alert> : null}
        <Button className="w-full bg-navy text-white hover:bg-navy-2" disabled={busy}>
          {t.register}
        </Button>
      </form>
      <p className="mt-5 text-center text-sm text-muted-foreground">
        {t.hasAccount}{' '}
        <Link to="/login" className="font-bold text-foreground underline">
          {t.signIn}
        </Link>
      </p>
    </AuthShell>
  )
}

export function VerifyEmailPage() {
  const { t } = useLang()
  const [params] = useSearchParams()
  const [state, setState] = useState<'idle' | 'ok' | 'error'>('idle')
  const [message, setMessage] = useState('')
  const token = params.get('token') ?? ''

  useEffect(() => {
    if (!token) {
      setState('error')
      setMessage('Missing token.')
      return
    }
    authApi
      .verifyEmail(token)
      .then(() => setState('ok'))
      .catch((err: unknown) => {
        setState('error')
        setMessage(err instanceof ApiError ? err.message : String(err))
      })
  }, [token])

  return (
    <AuthShell title={t.verifyEmailTitle}>
      {state === 'idle' && <p className="text-sm text-muted-foreground">{t.loading}</p>}
      {state === 'ok' && (
        <Alert tone="success">
          Email verified. You can now sign in.{' '}
          <Link to="/login" className="font-medium underline">
            {t.signIn}
          </Link>
        </Alert>
      )}
      {state === 'error' && <Alert>{message}</Alert>}
    </AuthShell>
  )
}

export function ForgotPasswordPage() {
  const { t } = useLang()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      // The endpoint always answers 200, even for unknown
      // addresses, so the user sees the same "sent" screen either
      // way — it never reveals whether an address is registered.
      await authApi.forgotPassword(email)
      setSent(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  if (sent) {
    return (
      <AuthShell title={t.forgotPasswordTitle} panel="signin">
        <Alert tone="success">{t.forgotPasswordSent}</Alert>
        <Button className="mt-4 w-full" onClick={() => navigate('/login')}>
          {t.backToLogin}
        </Button>
      </AuthShell>
    )
  }

  return (
    <AuthShell title={t.forgotPasswordTitle} subtitle={t.forgotPasswordHint} panel="signin">
      <form onSubmit={(e) => void submit(e)} className="space-y-4">
        <div className="space-y-2">
          <Label htmlFor="email">{t.email}</Label>
          <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        {error ? <Alert>{error}</Alert> : null}
        <Button className="w-full bg-navy text-white hover:bg-navy-2" disabled={busy}>
          {t.forgotPasswordTitle}
        </Button>
      </form>
      <p className="mt-5 text-center text-sm text-muted-foreground">
        <Link to="/login" className="font-bold text-foreground underline">
          {t.backToLogin}
        </Link>
      </p>
    </AuthShell>
  )
}

export function ResetPasswordPage() {
  const { t, lang } = useLang()
  const c = landingCopy[lang]
  const navigate = useNavigate()
  const { refresh } = useAuth()
  const [params] = useSearchParams()
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [done, setDone] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const token = params.get('token') ?? ''

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    if (password !== confirm) {
      setError(t.passwordsMismatch)
      return
    }
    setBusy(true)
    try {
      // Batch #26.4: a successful reset also verifies the email
      // and signs the user in (the endpoint sets the auth
      // cookies), so go straight to the dashboard. If the
      // session refresh fails for any reason, fall back to the
      // success screen with a manual sign-in button.
      await authApi.resetPassword(token, password)
      try {
        await refresh()
        navigate('/app')
      } catch {
        setDone(true)
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  if (!token) {
    return (
      <AuthShell title={t.resetPasswordTitle} panel="signin">
        <Alert>Missing token.</Alert>
        <Button className="mt-4 w-full" onClick={() => navigate('/forgot-password')}>
          {t.forgotPasswordTitle}
        </Button>
      </AuthShell>
    )
  }

  if (done) {
    return (
      <AuthShell title={t.resetPasswordTitle} panel="signin">
        <Alert tone="success">{t.resetPasswordSuccess}</Alert>
        <Button className="mt-4 w-full" onClick={() => navigate('/login')}>
          {t.signIn}
        </Button>
      </AuthShell>
    )
  }

  return (
    <AuthShell title={t.resetPasswordTitle} panel="signin">
      <form onSubmit={(e) => void submit(e)} className="space-y-4">
        <div className="space-y-2">
          <Label htmlFor="password">{t.newPassword}</Label>
          <p className="-mt-1 text-[13px] text-muted-foreground">{c.authPwHint}</p>
          <PasswordInput
            id="password"
            value={password}
            onChange={setPassword}
            autoComplete="new-password"
            minLength={8}
            required
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="confirm">{t.confirmPassword}</Label>
          <PasswordInput
            id="confirm"
            value={confirm}
            onChange={setConfirm}
            autoComplete="new-password"
            minLength={8}
            required
          />
        </div>
        {error ? <Alert>{error}</Alert> : null}
        <Button className="w-full bg-navy text-white hover:bg-navy-2" disabled={busy}>
          {t.resetPassword}
        </Button>
      </form>
      <p className="mt-5 text-center text-sm text-muted-foreground">
        <Link to="/login" className="font-bold text-foreground underline">
          {t.backToLogin}
        </Link>
      </p>
    </AuthShell>
  )
}

/** Mini dashboard inside the auth side panel. */
function PanelMiniDash() {
  const kpis: { v: string; label: string }[] = [
    { v: '78', label: 'Trust Score' },
    { v: '34', label: 'BPS' },
    { v: '48', label: 'Pages' },
    { v: '11', label: 'Findings' },
  ]
  return (
    <div className="rounded-[14px] bg-card p-4 text-foreground shadow-[0_18px_40px_rgba(0,0,0,0.3)]">
      <div className="flex flex-wrap items-center gap-2 text-[13.5px] font-bold">
        <span className="h-2.5 w-2.5 rounded-full bg-red-400" />
        <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
        <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
        <span className="ml-1">TrustCheckout — yourstore.com</span>
      </div>
      <div className="mb-1.5 mt-3.5 grid grid-cols-4 gap-2.5">
        {kpis.map((k) => (
          <div key={k.label}>
            <b className="block text-[21px] font-extrabold leading-none">{k.v}</b>
            <span className="mt-1 block text-[11px] font-semibold text-muted-foreground">{k.label}</span>
          </div>
        ))}
      </div>
      <svg width="100%" height="64" viewBox="0 0 520 120" preserveAspectRatio="none" aria-hidden="true">
        <path
          d="M0 96 C40 88 55 60 90 66 S150 40 190 48 S260 26 310 34 S400 18 450 24 S500 12 520 10 L520 120 L0 120 Z"
          fill="rgba(14,124,102,0.1)"
        />
        <path
          d="M0 96 C40 88 55 60 90 66 S150 40 190 48 S260 26 310 34 S400 18 450 24 S500 12 520 10"
          fill="none"
          stroke="#0e7c66"
          strokeWidth="2.5"
        />
      </svg>
      <div className="mt-1 flex justify-between border-t py-1.5 text-[12.5px] first:border-t-0">
        <span>Fake countdown — /checkout</span>
        <span className="rounded-full bg-red-soft px-2 py-0.5 text-[11px] font-bold text-red-600">Cao</span>
      </div>
      <div className="flex justify-between border-t py-1.5 text-[12.5px]">
        <span>Phí ẩn — /checkout</span>
        <span className="rounded-full bg-red-soft px-2 py-0.5 text-[11px] font-bold text-red-600">Cao</span>
      </div>
      <div className="flex justify-between border-t py-1.5 text-[12.5px]">
        <span>Link hỏng — /blog/sale</span>
        <span className="rounded-full bg-green-soft px-2 py-0.5 text-[11px] font-bold text-green-700">Thấp</span>
      </div>
    </div>
  )
}

function AuthShell({
  title,
  subtitle,
  panel,
  children,
}: {
  title: string
  subtitle?: string
  panel?: 'signup' | 'signin'
  children: React.ReactNode
}) {
  const { t, lang, setLang } = useLang()
  const { theme, toggle } = useTheme()
  const c = landingCopy[lang]

  // No side panel (e.g. verify-email): keep the old centered card.
  if (!panel) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background px-4">
        <Card className="w-full max-w-md">
          <CardHeader>
            <CardTitle className="text-center text-xl">{t.appName}</CardTitle>
            <CardDescription className="text-center">{title}</CardDescription>
          </CardHeader>
          <CardContent>{children}</CardContent>
        </Card>
      </div>
    )
  }

  const panelH = panel === 'signup' ? c.signupPanelH : c.signinPanelH
  const panelQuote = panel === 'signup' ? c.signupPanelQuote : c.signinPanelQuote
  const panelQuoteBy = panel === 'signup' ? c.signupPanelQuoteBy : c.signinPanelQuoteBy

  return (
    <div className="min-h-screen bg-background">
      <div className="mx-auto max-w-[1240px] px-6">
        <nav className="flex flex-wrap items-center gap-6 border-b py-4" aria-label="Auth">
          <Link to="/" className="flex items-center gap-2.5 text-xl font-extrabold tracking-tight">
            <LogoMark />
            TrustCheckout
          </Link>
          <div className="hidden gap-5 text-sm font-semibold text-muted-foreground md:flex">
            <Link to="/#features" className="px-0.5 py-2 hover:text-foreground">{c.navFeatures}</Link>
            <Link to="/#pricing" className="px-0.5 py-2 hover:text-foreground">{c.navPricing}</Link>
            <Link to="/#faq" className="px-0.5 py-2 hover:text-foreground">{c.navFaq}</Link>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2.5">
            <div className="flex rounded-full border bg-secondary p-[3px]" role="group" aria-label="Language">
              <button
                type="button"
                onClick={() => setLang('vi')}
                className={`rounded-full px-3 py-1.5 text-xs font-semibold ${lang === 'vi' ? 'bg-foreground text-background' : 'text-muted-foreground'}`}
              >
                VI
              </button>
              <button
                type="button"
                onClick={() => setLang('en')}
                className={`rounded-full px-3 py-1.5 text-xs font-semibold ${lang === 'en' ? 'bg-foreground text-background' : 'text-muted-foreground'}`}
              >
                EN
              </button>
            </div>
            <button
              type="button"
              onClick={toggle}
              aria-label="Theme"
              className="grid h-[38px] w-[38px] place-items-center rounded-full border bg-card hover:border-muted-foreground"
            >
              {theme === 'dark' ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
            </button>
            <Link to="/login" className="hidden px-2 py-2.5 text-sm font-bold sm:inline">
              {t.signIn}
            </Link>
            <Link
              to="/register"
              className="inline-flex items-center gap-2 rounded-[10px] bg-navy px-4 py-2.5 text-sm font-bold text-white hover:bg-navy-2"
            >
              {t.signUp}
            </Link>
          </div>
        </nav>

        <div className="grid items-stretch gap-8 py-8 lg:grid-cols-[1fr_1.08fr]">
          <div className="flex items-center justify-center py-4">
            <div className="w-full max-w-[452px]">
              <h1 className="text-[clamp(28px,3.4vw,36px)] font-extrabold leading-tight tracking-[-0.025em]">
                {title}
              </h1>
              {subtitle ? (
                <p className="mb-8 mt-2.5 text-base leading-relaxed text-muted-foreground">{subtitle}</p>
              ) : null}
              {children}
            </div>
          </div>

          <aside className="flex flex-col gap-6 rounded-[18px] bg-gradient-to-b from-navy-2 to-navy p-9 text-white">
            <h2 className="text-[clamp(23px,2.6vw,29px)] font-extrabold leading-snug tracking-[-0.02em]">
              {panelH}
            </h2>
            {panel === 'signup' ? (
              <div className="grid gap-4">
                {c.signupPanelFeats.map((f) => (
                  <p key={f} className="text-sm leading-relaxed text-[#b9cbdc]">
                    {f}
                  </p>
                ))}
              </div>
            ) : (
              <p className="-mt-3.5 text-[15.5px] leading-relaxed text-[#b9cbdc]">{c.signinPanelSub}</p>
            )}
            <PanelMiniDash />
            <div className="mt-auto border-t border-white/15 pt-5">
              <p className="text-base italic leading-relaxed">{panelQuote}</p>
              <p className="pt-3 text-[13.5px] text-[#9db0bc]">{panelQuoteBy}</p>
            </div>
          </aside>
        </div>
      </div>
    </div>
  )
}
