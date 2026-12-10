import { useQuery } from '@tanstack/react-query'
import {
  ArrowRight,
  Camera,
  Check,
  ChevronDown,
  Globe,
  Languages,
  Moon,
  Scale,
  Shield,
  ShieldCheck,
  Sparkles,
  Sun,
  Zap,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { billingApi } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { useLang } from '@/lib/i18n'
import { landingCopy } from '@/lib/landingCopy'
import { planCoreLines, planDescription, planExtraLines } from '@/lib/planDisplay'
import { premiumFeatureLines, premiumTitle } from '@/lib/processMiningLevel'
import { useTheme } from '@/lib/theme'
import type { Plan } from '@/lib/types'
import { PublicChatWidget } from '@/components/chat'
import { FeatureShowcase, HeroCarousel, HeroProgress } from '@/components/LandingShowcase'
import { LogoMark } from '@/components/LogoMark'

const fmtVnd = (n: number) => `${new Intl.NumberFormat('vi-VN').format(n)}₫`

const DOMAIN_RE = /^[a-z0-9-]+(\.[a-z0-9-]+)+$/i

/** Session key carrying the domain typed in the hero scan form through
 * register/login, so the Websites page can prefill the add-website form. */
export const SCAN_URL_KEY = 'tc:scan-url'

function Pricing({ c, lang }: { c: (typeof landingCopy)['vi']; lang: 'vi' | 'en' }) {
  const { user } = useAuth()
  const { data: plans, isLoading, isError } = useQuery({
    queryKey: ['landing-plans'],
    queryFn: () => billingApi.publicPlans(),
    retry: false,
  })
  // Billing period, monthly by default. Prices always come from the
  // API (stored monthly + yearly prices) — never hardcoded. Yearly
  // is 10 monthly payments (2 months free).
  const [period, setPeriod] = useState<'monthly' | 'yearly'>('monthly')

  // Prices come from the public plans endpoint, so anonymous visitors
  // see real prices too — never hardcoded numbers, never the
  // template's invented prices. The fallback below only shows when
  // the endpoint itself fails to load.
  const anonTiers = ['Free', 'Starter', 'Growth', 'Enterprise']
  const ctaTo = user ? '/app/billing' : '/register'

  return (
    <div className="rounded-[28px] bg-secondary px-4 py-14 sm:px-8">
      <div className="mx-auto mb-10 max-w-2xl text-center">
        <h2 className="text-3xl font-extrabold tracking-tight sm:text-4xl">{c.priceH}</h2>
        <p className="mt-3 text-[17px] leading-relaxed text-muted-foreground">{c.priceP}</p>
        <div className="mt-6 inline-flex rounded-full border bg-card p-1" role="group">
          {(['monthly', 'yearly'] as const).map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => setPeriod(p)}
              aria-pressed={period === p}
              className={
                period === p
                  ? 'rounded-full bg-navy px-4 py-1.5 text-sm font-bold text-white'
                  : 'rounded-full px-4 py-1.5 text-sm font-semibold text-muted-foreground hover:text-foreground'
              }
            >
              {p === 'monthly' ? c.monthly : c.yearly}
            </button>
          ))}
        </div>
        {/* The yearly saving is one shared rule (pay 10, use 12), so
            say it once here instead of repeating it on every card. */}
        {period === 'yearly' ? (
          <p className="mt-4 text-sm font-semibold text-teal">{c.saveTwoMonths}</p>
        ) : null}
      </div>
      {isLoading ? (
        <p className="py-10 text-center text-sm text-muted-foreground">Đang tải…</p>
      ) : isError || !plans ? (
        <div>
          <p className="mx-auto mb-8 max-w-xl text-center text-sm leading-relaxed text-muted-foreground">
            {c.priceLoadError}
          </p>
          <div className="mx-auto grid max-w-4xl gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {anonTiers.map((name) => (
              <div key={name} className="rounded-2xl border bg-card p-6">
                <h4 className="text-[17px] font-bold">{name}</h4>
                <p className="mt-3 text-sm font-semibold text-muted-foreground">
                  {c.priceLoadErrorDetail}
                </p>
                <Link
                  to="/register"
                  className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-[10px] bg-navy px-4 py-2.5 text-sm font-bold text-white hover:bg-navy-2"
                >
                  {c.priceCta} <ArrowRight className="h-4 w-4" />
                </Link>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="mx-auto grid max-w-5xl items-stretch gap-4 lg:grid-cols-4">
          {plans.map((plan: Plan) => {
            // Featured ("best value") plan from the API flag
            // (batch 26.29, admin-chosen — not hardcoded): gradient
            // border, tinted body, floating gradient badge, gradient
            // CTA and a soft teal glow, slightly enlarged.
            const featured = plan.is_featured
            const inner = (
              <>
                <h4 className="text-[17px] font-bold">{plan.name}</h4>
                {/* Price + unit stay inside the card (batch #23, Task 7):
                    flex row, price never wraps mid-number, unit never
                    shrinks, price scales down on narrow cards, and the
                    unit wraps underneath instead of overflowing. */}
                <div className="mt-2.5 flex min-w-0 flex-wrap items-baseline gap-x-1.5">
                  <span
                    className={`min-w-0 whitespace-nowrap text-[clamp(20px,1.9vw,28px)] font-extrabold leading-none tracking-tight ${
                      featured ? 'text-teal-2' : ''
                    }`}
                  >
                    {period === 'yearly'
                      ? fmtVnd(plan.price_yearly_vnd)
                      : fmtVnd(plan.price_monthly_vnd)}
                  </span>
                  <small className="shrink-0 whitespace-nowrap text-sm font-semibold text-muted-foreground">
                    {period === 'yearly' ? c.perYear : c.perMonth}
                  </small>
                </div>
                {/* Yearly price is the full 12-month total; show its
                    monthly equivalent so the big number reads clearly. */}
                {period === 'yearly' && plan.price_yearly_vnd > 0 ? (
                  <p className="mt-1 text-xs text-muted-foreground">
                    ≈ {fmtVnd(Math.round(plan.price_yearly_vnd / 12))}
                    {c.perMonth}
                  </p>
                ) : null}
                <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                  {planDescription(plan.code, lang, plan.description)}
                </p>
                <ul className="mt-5 grid flex-1 gap-2.5 text-sm">
                  {/* Batch 26.28: plan limits are only organizations +
                      browser scans/month (1 website per organization
                      for every plan, audits unlimited). */}
                  <li className="flex gap-2">
                    <Check className="mt-0.5 h-4 w-4 flex-none text-teal" />
                    {plan.max_organizations === null
                      ? `${c.unlimited} ${c.orgsUnit}`
                      : `${plan.max_organizations} ${
                          plan.max_organizations === 1 ? c.orgOne : c.orgsUnit
                        }`}
                  </li>
                  <li className="flex gap-2">
                    <Check className="mt-0.5 h-4 w-4 flex-none text-teal" />
                    {plan.max_browser_scans_per_month === null
                      ? `${c.unlimited} ${c.browserScansPerMonth}`
                      : `${plan.max_browser_scans_per_month} ${
                          plan.max_browser_scans_per_month === 1
                            ? c.browserScanPerMonth
                            : c.browserScansPerMonth
                        }`}
                  </li>
                  {/* Batch 26.71: core-first cards — limits, then the
                      core line ("Mọi tính năng …" inherits the tier
                      below), then the Premium block (title + at most
                      3 short lines, no activation status), then any
                      extra lines. Free shows no Premium block. */}
                  {planCoreLines(plan.code, lang).map((line) => (
                    <li key={line} className="flex gap-2">
                      <Check className="mt-0.5 h-4 w-4 flex-none text-teal" />
                      {line}
                    </li>
                  ))}
                  {plan.process_mining_premium_enabled ? (
                    <li className="flex gap-2">
                      <Check className="mt-0.5 h-4 w-4 flex-none text-teal" />
                      <span>
                        {premiumTitle(lang)}
                        <ul className="mt-1.5 grid gap-1 text-[13px] leading-snug text-muted-foreground">
                          {premiumFeatureLines(lang).map((line) => (
                            <li key={line} className="flex gap-1.5">
                              <span aria-hidden="true" className="flex-none text-teal">
                                ·
                              </span>
                              {line}
                            </li>
                          ))}
                        </ul>
                      </span>
                    </li>
                  ) : null}
                  {planExtraLines(plan.code, lang).map((line) => (
                    <li key={line} className="flex gap-2">
                      <Check className="mt-0.5 h-4 w-4 flex-none text-teal" />
                      {line}
                    </li>
                  ))}
                </ul>
                <Link
                  to={ctaTo}
                  className={
                    featured
                      ? 'mt-5 inline-flex w-full items-center justify-center gap-2 rounded-[10px] bg-gradient-to-r from-teal to-blue-600 px-4 py-2.5 text-sm font-bold text-white shadow-lg shadow-teal/25 hover:opacity-90'
                      : 'mt-5 inline-flex w-full items-center justify-center gap-2 rounded-[10px] bg-navy px-4 py-2.5 text-sm font-bold text-white hover:bg-navy-2'
                  }
                >
                  {user ? c.priceCtaApp : c.priceCta} <ArrowRight className="h-4 w-4" />
                </Link>
              </>
            )
            if (!featured) {
              return (
                <div key={plan.code} className="flex flex-col rounded-2xl border bg-card p-6">
                  {inner}
                </div>
              )
            }
            return (
              <div
                key={plan.code}
                className="relative rounded-2xl bg-gradient-to-b from-teal via-blue-600 to-teal p-[2px] shadow-[0_24px_60px_-16px_rgba(14,124,102,0.45)] lg:-translate-y-2 lg:scale-[1.02]"
              >
                <span className="absolute -top-3.5 left-1/2 z-10 inline-flex -translate-x-1/2 items-center gap-1.5 whitespace-nowrap rounded-full bg-gradient-to-r from-teal to-blue-600 px-3.5 py-1.5 text-xs font-bold text-white shadow-lg">
                  <Sparkles className="h-3.5 w-3.5" />
                  {c.bestValue}
                </span>
                <div className="flex h-full flex-col rounded-[14px] bg-gradient-to-b from-teal-soft/70 to-card p-6">
                  {inner}
                </div>
              </div>
            )
          })}
        </div>
      )}
      {/* Batch 26.71: the Free note is shown once below the whole
          pricing grid, not repeated under every card. */}
      {!isLoading && !isError && plans ? (
        <p className="mt-4 text-center text-xs text-muted-foreground">{c.trialNote}</p>
      ) : null}
    </div>
  )
}

export function LandingPage() {
  const { t, lang, setLang } = useLang()
  const { user } = useAuth()
  const { theme, toggle } = useTheme()
  const navigate = useNavigate()
  const location = useLocation()
  const c = landingCopy[lang]

  const [domain, setDomain] = useState('')
  const [scanError, setScanError] = useState('')
  const [faqOpen, setFaqOpen] = useState<number | null>(0)
  // Pauses the hero strip + progress line while the pointer is over the hero.
  const [heroPaused, setHeroPaused] = useState(false)

  // Anchor links from the auth pages (/#features, /#pricing, /#faq).
  useEffect(() => {
    if (location.hash) {
      const el = document.getElementById(location.hash.slice(1))
      if (el) el.scrollIntoView({ behavior: 'smooth' })
    }
  }, [location.hash])

  const submitScan = (e: React.FormEvent) => {
    e.preventDefault()
    const host = domain
      .trim()
      .replace(/^https?:\/\//i, '')
      .replace(/\/.*$/, '')
    if (!DOMAIN_RE.test(host)) {
      setScanError(c.heroInvalidDomain)
      return
    }
    sessionStorage.setItem(SCAN_URL_KEY, `https://${host}`)
    navigate('/register')
  }

  const heroPointIcons = [ShieldCheck, Camera, Zap, Languages]
  const whyIcons = [ShieldCheck, Shield, Scale, Zap]

  return (
    <div className="min-h-screen bg-background">
      {/* ================= HERO (dark navy, template) ================= */}
      <header
        className="tc-hero tc-hero-grid overflow-hidden rounded-b-[28px] text-white"
        onMouseEnter={() => setHeroPaused(true)}
        onMouseLeave={() => setHeroPaused(false)}
      >
        <div className="relative z-[5] mx-auto max-w-[1240px] px-6">
          <nav className="flex flex-wrap items-center gap-7 py-5" aria-label="Main">
            <Link to="/" className="flex items-center gap-2.5 text-xl font-extrabold tracking-tight">
              <LogoMark />
              TrustCheckout
            </Link>
            <div className="ml-2 hidden gap-6 text-sm font-semibold text-[#dbe7f0] md:flex">
              <a href="#features" className="px-0.5 py-2 hover:text-white">{c.navFeatures}</a>
              <a href="#how" className="px-0.5 py-2 hover:text-white">{c.navHow}</a>
              <a href="#pricing" className="px-0.5 py-2 hover:text-white">{c.navPricing}</a>
              <a href="#faq" className="px-0.5 py-2 hover:text-white">{c.navFaq}</a>
            </div>
            <div className="ml-auto flex flex-wrap items-center gap-2.5">
              <div className="flex rounded-full border border-white/20 bg-white/10 p-[3px]" role="group" aria-label="Language">
                <button
                  type="button"
                  onClick={() => setLang('vi')}
                  className={`rounded-full px-3 py-1.5 text-xs font-semibold ${lang === 'vi' ? 'bg-white text-[#0a1c33]' : 'text-[#cfe0ec]'}`}
                >
                  VI
                </button>
                <button
                  type="button"
                  onClick={() => setLang('en')}
                  className={`rounded-full px-3 py-1.5 text-xs font-semibold ${lang === 'en' ? 'bg-white text-[#0a1c33]' : 'text-[#cfe0ec]'}`}
                >
                  EN
                </button>
              </div>
              <button
                type="button"
                onClick={toggle}
                aria-label="Theme"
                className="grid h-9 w-9 place-items-center rounded-full border border-white/20 bg-white/10 text-white hover:border-white/50"
              >
                {theme === 'dark' ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
              </button>
              {user ? (
                <Link
                  to="/app"
                  className="inline-flex items-center gap-2 rounded-[10px] bg-white px-5 py-2.5 text-sm font-bold text-[#0a1c33] hover:bg-[#e8f2ee]"
                >
                  {c.navEnterApp} <ArrowRight className="h-4 w-4" />
                </Link>
              ) : (
                <>
                  <Link to="/login" className="hidden px-2 py-2.5 text-sm font-bold text-white sm:inline">
                    {c.navSignin}
                  </Link>
                  <Link
                    to="/register"
                    className="inline-flex items-center gap-2 rounded-[10px] bg-white px-5 py-2.5 text-sm font-bold text-[#0a1c33] hover:bg-[#e8f2ee]"
                  >
                    {c.navCta} <ArrowRight className="h-4 w-4" />
                  </Link>
                </>
              )}
            </div>
          </nav>

          {/* Split hero (batch #16): text left, large product panel
              right on desktop; stacked (text first) on mobile. Batch
              26.16: the panel is 66vw wide, pulled left under the
              text column (which stays above it) and bleeds to the
              viewport edge, dissolving into the hero
              (tc-hero-visual), OpenReplay style. */}
          <div className="grid items-center gap-12 pb-14 pt-12 lg:grid-cols-[0.92fr_1.08fr] lg:gap-10 lg:pb-10 lg:pt-10">
            <div className="relative z-[2] text-left">
              <h1 className="max-w-[600px] text-[clamp(38px,4.8vw,62px)] font-extrabold leading-[1.05] tracking-[-0.03em]">
                {c.heroH1a}
                <em className="not-italic text-teal-bright">{c.heroH1em}</em>
              </h1>
              <HeroProgress paused={heroPaused} />
              <p className="mt-5 max-w-[560px] text-[clamp(16px,1.6vw,18px)] leading-relaxed text-[#c9dae8]">
                {c.heroSub}
              </p>
              <form onSubmit={submitScan} className="mt-8 grid max-w-[400px] gap-3" noValidate>
                <label className="flex items-center gap-2.5 rounded-[10px] border border-white/35 bg-white/10 px-4 py-1 backdrop-blur-sm">
                  <Globe className="h-[17px] w-[17px] flex-none text-[#9fb6c9]" />
                  <input
                    value={domain}
                    onChange={(e) => {
                      setDomain(e.target.value)
                      setScanError('')
                    }}
                    type="text"
                    inputMode="url"
                    autoComplete="off"
                    placeholder={c.heroPlaceholder}
                    aria-label="Website"
                    className="min-w-0 flex-1 bg-transparent py-2.5 text-[15px] font-medium text-white outline-none placeholder:text-[#9fb6c9]"
                  />
                </label>
                <button
                  type="submit"
                  className="inline-flex items-center justify-center gap-2 rounded-[10px] bg-white px-5 py-3.5 text-sm font-bold text-[#0a1c33] hover:bg-[#e8f2ee]"
                >
                  {c.heroBtn} <ArrowRight className="h-4 w-4" />
                </button>
                <div className="min-h-5 text-[13.5px] font-semibold text-[#8fe3c8]" role="status">
                  {scanError ? <span className="text-[#fda4a4]">{scanError}</span> : null}
                </div>
              </form>
            <div className="mt-3.5 flex max-w-[560px] flex-wrap gap-x-8 gap-y-3 text-sm font-semibold text-[#e2edf5]">
              {c.heroPoints.map((p, i) => {
                const Icon = heroPointIcons[i]
                return (
                  <span key={p} className="inline-flex items-center gap-2">
                    <Icon className="h-4 w-4 text-teal-bright" />
                    {p}
                  </span>
                )
              })}
            </div>
            <div className="mt-6 flex flex-wrap items-center gap-3.5 text-sm text-[#d7e5ef]">
              <p>
                <b className="text-white">{c.proofB}</b> {c.proofT}
              </p>
            </div>
            </div>
            <div className="relative z-[1] min-w-0">
              <div className="tc-hero-visual lg:-ml-[11vw]">
                <div aria-hidden="true" className="tc-hero-demo-glow" />
                <HeroCarousel c={c} paused={heroPaused} />
              </div>
            </div>
          </div>
        </div>
      </header>

      <main>
        {/* ================= FEATURE SHOWCASE (auto-playing tabs, batch #15) ================= */}
        <section id="features" className="py-[88px]">
          <FeatureShowcase c={c} />
        </section>


        {/* ================= HOW ================= */}
        <section id="how" className="pb-[88px] pt-2.5">
          <div className="mx-auto max-w-[1240px] px-6">
            <div className="mx-auto mb-14 max-w-[760px] text-center">
              <h2 className="text-[clamp(30px,4.4vw,44px)] font-extrabold leading-tight tracking-[-0.025em]">{c.howH}</h2>
              <p className="mt-3.5 text-[17px] leading-relaxed text-muted-foreground">{c.howP}</p>
            </div>
            <div className="grid gap-[18px] md:grid-cols-3">
              {c.steps.map((s, i) => (
                <div key={s.h} className="rounded-[14px] border bg-card p-6">
                  <div className="mb-3.5 grid h-[38px] w-[38px] place-items-center rounded-[10px] bg-teal-soft font-extrabold text-teal-2">
                    {i + 1}
                  </div>
                  <h4 className="mb-2 text-base font-bold">{s.h}</h4>
                  <p className="text-sm leading-relaxed text-muted-foreground">{s.p}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ================= PRICING ================= */}
        <div id="pricing" className="mx-3">
          <Pricing c={c} lang={lang} />
        </div>

        {/* ================= WHY ================= */}
        <section className="py-[88px]">
          <div className="mx-auto max-w-[1240px] px-6">
            <div className="mb-8 max-w-[760px]">
              <h2 className="text-[clamp(30px,4.4vw,44px)] font-extrabold leading-tight tracking-[-0.025em]">{c.whyH}</h2>
            </div>
            <div className="grid gap-8 lg:grid-cols-3">
              <div>
                <p className="text-[15px] leading-relaxed text-muted-foreground">{c.whyP1}</p>
                <p className="mt-4 text-[15px] leading-relaxed text-muted-foreground">{c.whyP2}</p>
                <div className="mt-6 flex flex-wrap items-center gap-4">
                  <Link
                    to="/register"
                    className="inline-flex items-center gap-2 rounded-[10px] bg-navy px-5 py-2.5 text-sm font-bold text-white hover:bg-navy-2"
                  >
                    {c.ctaTrial} <ArrowRight className="h-4 w-4" />
                  </Link>
                  <a href="#faq" className="py-2.5 text-sm font-semibold hover:underline">
                    {c.whyLink}
                  </a>
                </div>
              </div>
              <div>
                {c.whyItems.slice(0, 2).map((w, i) => {
                  const Icon = whyIcons[i]
                  return (
                    <div key={w.h} className="mb-6">
                      <h4 className="mb-2 flex items-center gap-2 text-[15.5px] font-bold">
                        <Icon className="h-[17px] w-[17px] text-teal" />
                        {w.h}
                      </h4>
                      <p className="text-sm leading-relaxed text-muted-foreground">{w.p}</p>
                    </div>
                  )
                })}
              </div>
              <div>
                {c.whyItems.slice(2).map((w, i) => {
                  const Icon = whyIcons[i + 2]
                  return (
                    <div key={w.h} className="mb-6">
                      <h4 className="mb-2 flex items-center gap-2 text-[15.5px] font-bold">
                        <Icon className="h-[17px] w-[17px] text-teal" />
                        {w.h}
                      </h4>
                      <p className="text-sm leading-relaxed text-muted-foreground">{w.p}</p>
                    </div>
                  )
                })}
              </div>
            </div>
          </div>
        </section>

        {/* ================= FAQ ================= */}
        <section id="faq" className="pb-[88px] pt-1.5">
          <div className="mx-auto max-w-[1240px] px-6">
            <div className="mx-auto mb-10 max-w-[760px] text-center">
              <h2 className="text-[clamp(30px,4.4vw,44px)] font-extrabold leading-tight tracking-[-0.025em]">{c.faqH}</h2>
            </div>
            <div className="mx-auto max-w-[820px]">
              {c.faq.map((item, i) => {
                const open = faqOpen === i
                return (
                  <div key={item.q} className="border-b">
                    <button
                      type="button"
                      onClick={() => setFaqOpen(open ? null : i)}
                      className="flex w-full items-center justify-between gap-4 py-5 text-left text-base font-semibold"
                      aria-expanded={open}
                    >
                      {item.q}
                      <ChevronDown
                        className={`h-5 w-5 flex-none text-muted-foreground transition-transform ${open ? 'rotate-180' : ''}`}
                      />
                    </button>
                    {open ? (
                      <p className="max-w-[700px] pb-[22px] text-[15px] leading-relaxed text-muted-foreground">
                        {item.a}
                      </p>
                    ) : null}
                  </div>
                )
              })}
            </div>
          </div>
        </section>

        {/* ================= CTA ================= */}
        <section className="pb-[88px] pt-0">
          <div className="mx-auto max-w-[1240px] px-6">
            <div className="rounded-3xl bg-gradient-to-br from-navy-2 to-navy px-8 py-14 text-center text-white">
              <h2 className="text-[clamp(28px,4vw,40px)] font-extrabold tracking-[-0.02em]">{c.ctaH}</h2>
              <p className="mx-auto mb-6 mt-3 max-w-[560px] leading-relaxed text-[#c9dae8]">{c.ctaP}</p>
              <Link
                to="/register"
                className="inline-flex items-center gap-2 rounded-[10px] bg-white px-6 py-3.5 text-sm font-bold text-[#0a1c33] hover:bg-[#e8f2ee]"
              >
                {c.ctaTrial} <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </div>
        </section>
      </main>

      {/* ================= FOOTER ================= */}
      <footer className="pb-10 pt-14 text-sm text-muted-foreground">
        <div className="mx-auto max-w-[1240px] px-6">
          <div className="grid gap-8 md:grid-cols-[2fr_1fr_1fr]">
            <div>
              <Link to="/" className="flex items-center gap-2.5 text-xl font-extrabold tracking-tight text-foreground">
                <LogoMark />
                TrustCheckout
              </Link>
              <p className="mt-3 max-w-[340px] leading-relaxed">{c.footDesc}</p>
              <button
                type="button"
                onClick={toggle}
                aria-label="Theme"
                className="mt-5 grid h-[38px] w-[38px] place-items-center rounded-full border bg-card text-foreground hover:border-muted-foreground"
              >
                {theme === 'dark' ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
              </button>
            </div>
            <div>
              <h5 className="mb-3 text-sm font-bold text-foreground">{c.footProd}</h5>
              <ul className="grid gap-2.5">
                <li><a href="#features" className="inline-block py-1 hover:text-foreground">Website Audit</a></li>
                <li><a href="#features" className="inline-block py-1 hover:text-foreground">Dark Pattern Detection</a></li>
                <li><a href="#features" className="inline-block py-1 hover:text-foreground">Customer Journey</a></li>
                <li><a href="#features" className="inline-block py-1 hover:text-foreground">Process Mining</a></li>
                <li><a href="#pricing" className="inline-block py-1 hover:text-foreground">{c.navPricing}</a></li>
              </ul>
            </div>
            <div>
              <h5 className="mb-3 text-sm font-bold text-foreground">{c.footRes}</h5>
              <ul className="grid gap-2.5">
                <li><a href="#how" className="inline-block py-1 hover:text-foreground">{c.navHow}</a></li>
                <li><a href="#faq" className="inline-block py-1 hover:text-foreground">FAQ</a></li>
                <li><a href="#faq" className="inline-block py-1 hover:text-foreground">TRS / BPS</a></li>
                <li><a href="#features" className="inline-block py-1 hover:text-foreground">{c.footTax}</a></li>
              </ul>
            </div>
          </div>
          <div className="mt-9 flex flex-wrap justify-between gap-3.5 border-t pt-5">
            <span>© 2026 TrustCheckout</span>
            <span>{c.footMade}</span>
          </div>
          <p className="mt-3 text-xs leading-relaxed">{t.formulaNote} {t.tagline}</p>
        </div>
      </footer>
      <PublicChatWidget />
    </div>
  )
}
