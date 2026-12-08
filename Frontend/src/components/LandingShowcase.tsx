import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  Lightbulb,
  Network,
  Search,
  ShieldAlert,
  Waypoints,
} from 'lucide-react'
import { landingCopy } from '@/lib/landingCopy'

type Copy = (typeof landingCopy)['vi']

/**
 * Landing motion (batch #15, OpenReplay-style). Pure CSS keyframes
 * (index.css: tc-marquee / tc-progress-fill / tc-showcase-panel) +
 * React state — no animation library. The hero strip runs on a 5s cycle,
 * pauses on hover, and stops entirely under prefers-reduced-motion.
 *
 * Batch #23, Task 7: the feature showcase no longer swaps panels on
 * a 5s setInterval (the interval and the CSS progress bar were two
 * independent timers that drifted, so the bar and the swap visibly
 * disagreed and the remount jumped). The progress bar IS the timer
 * now — its animationend advances the slide — and panels cross-fade
 * in a stacked grid cell instead of remounting. The logo marquee is
 * deliberately NOT built: TrustCheckout has no customer logos, and
 * inventing any would break the no-AI-slop rule.
 *
 * Batch #16: the hero is a split layout (text left, strip right on
 * desktop — landing.tsx), so the carousel fills its column instead of
 * centering itself. Overflow fix: the strip viewport is inset (px-5)
 * and its mask fades BOTH edges (index.css: tc-hero-strip), so a card
 * is never hard-sliced at the window's rounded corners — any edge cut
 * is a gradient fade, never content escaping the box.
 *
 * Every number on the mini cards comes from the Phase 13 demo scenario
 * (docs/phase13/DEMO.md): demo site shop.example.com (Acme Shop),
 * audit 4 pages / 10 findings (scarcity 3, sneaking 2, hidden costs 2,
 * preselection 3; SC-01 + PR-01 confirmed), funnel [10,7,5,3,2]
 * (conversion 0.2), PM4Py fitness 0.7133 (2/10 conforming, slowest
 * Product Viewed -> Order Completed median 1200s, 8 variants),
 * TRS 69.4583 High (S 64.1667, V 82.5, U 54.3333, E 80.0),
 * 7 recommendations (6 open, top BPS 71.8375). Each card carries the
 * "Demo" badge — these are illustrative demo-scenario values, not live
 * data. NOTE: the brief's "20 pages / 0 findings" line described Alan's
 * real Profreehost audit, not the demo scenario — the demo numbers
 * above (from DEMO.md) are the correct ones to show here.
 */

const CYCLE_MS = 5000

const DEMO = {
  site: 'shop.example.com',
  auditPages: 4,
  findingsTotal: 10,
  findingsConfirmed: 2,
  categoryCounts: [3, 2, 2, 3],
  funnel: [10, 7, 5, 3, 2],
  fitness: '0.7133',
  conforming: '2/10',
  variants: 8,
  slowestWait: '1200s',
  trs: '69.46',
  trsComponents: [64.17, 82.5, 54.33, 80.0],
  recsTotal: 7,
  recsOpen: 6,
  topBps: '71.84',
} as const

const STEP_CODES = ['PV', 'AC', 'CS', 'PI', 'OC'] as const

function usePrefersReducedMotion() {
  // Read the media query during render (lazy initializer), so the effect
  // below only subscribes to changes and never calls setState itself.
  const [reduced, setReduced] = useState(
    () => window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  )
  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
    const onChange = (e: MediaQueryListEvent) => setReduced(e.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])
  return reduced
}

function DemoBadge({ label }: { label: string }) {
  return (
    <span className="rounded-full border border-border bg-amber-soft px-2.5 py-0.5 text-[11px] font-bold text-amber-700 dark:text-amber-300">
      {label}
    </span>
  )
}

function MiniCard({
  title,
  badge,
  children,
}: {
  title: string
  badge?: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <div className="w-full rounded-[16px] border bg-card p-5 text-left text-foreground shadow-[0_14px_34px_rgba(8,20,38,0.12)]">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h5 className="text-base font-bold">{title}</h5>
        {badge}
      </div>
      {children}
    </div>
  )
}

function StatRow({ label, value, accent }: { label: string; value: string; accent?: boolean }) {
  return (
    <div className="flex justify-between border-t py-2 text-sm first:border-t-0">
      <span>{label}</span>
      <b className={accent ? 'text-green-600' : undefined}>{value}</b>
    </div>
  )
}

function AuditVisual({ c }: { c: Copy }) {
  const s = c.demoStats
  return (
    <MiniCard title={c.showcase[0].tab} badge={<DemoBadge label={c.demoBadge} />}>
      <StatRow label={s.pages} value={String(DEMO.auditPages)} />
      <StatRow label={s.findings} value={String(DEMO.findingsTotal)} />
      <StatRow label={s.confirmed} value={String(DEMO.findingsConfirmed)} />
      <StatRow label={s.status} value={s.completed} accent />
      <p className="mt-2 truncate text-xs text-muted-foreground">{DEMO.site}</p>
    </MiniCard>
  )
}

function DarkPatternVisual({ c }: { c: Copy }) {
  const sevLabel = { high: c.sevHigh, med: c.sevMed } as const
  const sevTone = {
    high: 'bg-red-soft text-red-600',
    med: 'bg-amber-soft text-amber-700',
  } as const
  return (
    <MiniCard title={c.showcase[1].tab} badge={<DemoBadge label={c.demoBadge} />}>
      {c.demoCategories.map((label, i) => (
        <div
          key={label}
          className="my-2 grid grid-cols-[104px_1fr_24px] items-center gap-2.5 text-xs font-semibold"
        >
          <span className="truncate">{label}</span>
          <div className="h-2 overflow-hidden rounded-full bg-secondary">
            <i
              className="block h-full rounded-full bg-teal"
              style={{ width: `${(DEMO.categoryCounts[i] / 3) * 100}%` }}
            />
          </div>
          <b className="text-right">{DEMO.categoryCounts[i]}</b>
        </div>
      ))}
      <div className="mt-3 border-t pt-2">
        {c.demoConfirmed.map((f) => (
          <div key={f.rule} className="flex items-center justify-between gap-2 py-1 text-[12.5px]">
            <span className="min-w-0 truncate">
              <b>{f.rule}</b> · {f.text}
            </span>
            <span
              className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-bold ${sevTone[f.sev]}`}
            >
              {sevLabel[f.sev]}
            </span>
          </div>
        ))}
      </div>
    </MiniCard>
  )
}

function FunnelVisual({ c }: { c: Copy }) {
  return (
    <MiniCard title={c.showcase[2].tab} badge={<DemoBadge label={c.demoBadge} />}>
      {DEMO.funnel.map((n, i) => (
        <div
          key={c.funnelSteps[i]}
          className="my-2 grid grid-cols-[118px_1fr_28px] items-center gap-2.5 text-xs font-semibold"
        >
          <span className="truncate">{c.funnelSteps[i]}</span>
          <div className="h-2 overflow-hidden rounded-full bg-secondary">
            <i className="block h-full rounded-full bg-teal" style={{ width: `${n * 10}%` }} />
          </div>
          <b className="text-right">{n}</b>
        </div>
      ))}
      <p className="mt-2.5 rounded-lg bg-red-soft px-2.5 py-2 text-xs font-semibold text-red-600">
        {c.funnelTopDrop}
      </p>
    </MiniCard>
  )
}

function PmVisual({ c }: { c: Copy }) {
  const s = c.demoStats
  return (
    <MiniCard title={c.showcase[3].tab} badge={<DemoBadge label={c.demoBadge} />}>
      <div className="flex flex-wrap items-center gap-1.5 text-[11.5px] font-bold">
        {DEMO.funnel.map((n, i) => (
          <span key={STEP_CODES[i]} className="flex items-center gap-1.5">
            {i > 0 ? <span className="text-muted-foreground">→</span> : null}
            <span
              className="rounded-md bg-teal-soft px-2 py-1 text-teal-2"
              title={c.funnelSteps[i]}
            >
              {STEP_CODES[i]} · {n}
            </span>
          </span>
        ))}
      </div>
      <div className="mt-3 grid grid-cols-2 gap-x-4">
        <StatRow label={s.fitness} value={DEMO.fitness} />
        <StatRow label={s.conforming} value={DEMO.conforming} />
        <StatRow label={s.variants} value={String(DEMO.variants)} />
        <StatRow label={s.slowest} value={DEMO.slowestWait} />
      </div>
    </MiniCard>
  )
}

function RiskVisual({ c }: { c: Copy }) {
  return (
    <MiniCard title={c.showcase[4].tab} badge={<DemoBadge label={c.demoBadge} />}>
      <div className="mb-1 flex items-end gap-2">
        <b className="text-[30px] font-extrabold leading-none">{DEMO.trs}</b>
        <span className="mb-0.5 rounded-full bg-red-soft px-2 py-0.5 text-[11px] font-bold text-red-600">
          {c.sevHigh}
        </span>
        <span className="mb-0.5 text-xs font-semibold text-muted-foreground">TRS</span>
      </div>
      {c.riskComponents.map((label, i) => (
        <div
          key={label}
          className="my-2 grid grid-cols-[104px_1fr_44px] items-center gap-2.5 text-xs font-semibold"
        >
          <span className="truncate">{label}</span>
          <div className="h-2 overflow-hidden rounded-full bg-secondary">
            <i
              className="block h-full rounded-full bg-teal"
              style={{ width: `${DEMO.trsComponents[i]}%` }}
            />
          </div>
          <b className="text-right">{DEMO.trsComponents[i]}</b>
        </div>
      ))}
    </MiniCard>
  )
}

function RecsVisual({ c }: { c: Copy }) {
  const s = c.demoStats
  return (
    <MiniCard title={c.showcase[5].tab} badge={<DemoBadge label={c.demoBadge} />}>
      <StatRow label={s.recommendations} value={String(DEMO.recsTotal)} />
      <StatRow label={s.open} value={String(DEMO.recsOpen)} />
      <div className="mt-2 rounded-lg bg-teal-soft px-2.5 py-2 text-xs font-semibold text-teal-2">
        {c.demoTopRec} · BPS {DEMO.topBps}
      </div>
    </MiniCard>
  )
}

const HERO_VISUALS = [
  AuditVisual,
  DarkPatternVisual,
  FunnelVisual,
  PmVisual,
  RiskVisual,
  RecsVisual,
]
const SHOWCASE_VISUALS = [
  AuditVisual,
  DarkPatternVisual,
  FunnelVisual,
  PmVisual,
  RiskVisual,
  RecsVisual,
]
const SHOWCASE_ICONS = [Search, ShieldAlert, Waypoints, Network, AlertTriangle, Lightbulb]

/** Thin teal progress line under the hero headline: fills over one 5s
 * cycle, in sync with the hero strip, and resets. Hidden when the user
 * prefers reduced motion (the strip is static then, so a fill would lie). */
export function HeroProgress({ paused }: { paused: boolean }) {
  const reduced = usePrefersReducedMotion()
  if (reduced) return null
  // Left-aligned under the headline (batch #16 split hero: the text
  // column is left-aligned, so no mx-auto here).
  return (
    <div
      className="mt-5 h-[3px] w-[200px] overflow-hidden rounded-full bg-white/20"
      aria-hidden="true"
    >
      <span
        className="tc-hero-progress block h-full rounded-full bg-teal-bright"
        style={{ animationPlayState: paused ? 'paused' : 'running' }}
      />
    </div>
  )
}

/** Hero product panel: two continuously sliding rows of demo dashboard
 * cards inside one large light panel. The panel bleeds past the hero
 * container to the viewport edge and dissolves into the navy hero on
 * its left (index.css: tc-hero-visual), OpenReplay style.
 *
 * Batch 26.16: Alan found the previous one-row strip too small and
 * its SVG mask had lost the gradient fade (opaque gradient = hard
 * cut). The panel is now 66vw wide and ~580px tall on desktop, with
 * 440px cards in two rows moving in opposite directions; the chrome
 * bar is padded past the fade zone so its title is never sliced.
 * Each strip viewport still clips its track (overflow-hidden) and
 * fades both edges (tc-hero-strip). */
export function HeroCarousel({ c, paused }: { c: Copy; paused: boolean }) {
  const reduced = usePrefersReducedMotion()
  const rows = [HERO_VISUALS.slice(0, 3), HERO_VISUALS.slice(3)]
  return (
    <div className="relative z-[2] w-full overflow-hidden rounded-l-[36px] border border-white/25 bg-[linear-gradient(135deg,rgba(255,255,255,0.98),rgba(224,237,247,0.94))] text-left text-[#0a1c33] shadow-[0_32px_90px_rgba(0,0,0,0.28)] lg:min-h-[580px]">
      <div className="relative flex flex-wrap items-center gap-2 px-5 py-4 lg:pl-[28%] lg:pr-[10%]">
        <span className="h-2.5 w-2.5 rounded-full bg-red-400" />
        <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
        <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
        <span className="ml-2 text-lg font-extrabold">
          {c.demoTitle} — {DEMO.site}
        </span>
        <DemoBadge label={c.demoBadge} />
        <span className="ml-auto flex items-center gap-2 text-[13px] font-semibold text-slate-600">
          <span className="h-2 w-2 rounded-full bg-green-500 shadow-[0_0_0_4px_rgba(34,197,94,0.18)]" />
          {c.demoLive} · {c.demoDays}
        </span>
      </div>
      <div className="space-y-4 pb-6 pt-1">
        {rows.map((row, rowIndex) => {
          const slides = row.map((Visual, i) => {
            const index = rowIndex * 3 + i
            return (
              <div
                key={c.showcase[index].tab}
                className="w-[340px] shrink-0 sm:w-[400px] lg:w-[440px]"
              >
                <Visual c={c} />
              </div>
            )
          })
          return (
            <div key={rowIndex} className="tc-hero-strip relative overflow-hidden px-5 py-1">
              {reduced ? (
                <div className="flex gap-4 px-5">{slides}</div>
              ) : (
                <div
                  className={`tc-marquee-track flex w-max ${
                    rowIndex === 1 ? 'tc-marquee-track-reverse' : ''
                  }`}
                  style={{ animationPlayState: paused ? 'paused' : 'running' }}
                >
                  <div className="flex gap-4 pr-4">{slides}</div>
                  <div className="flex gap-4 pr-4" aria-hidden="true">
                    {slides}
                  </div>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

/** Auto-playing feature showcase: six tabs, each with a progress bar
 * that fills over 5s before advancing to the next feature. Clicking a
 * tab jumps to it and restarts its timer; hovering pauses autoplay.
 *
 * Batch #23, Task 7 — smooth, CSS-driven autoplay (no more jerky
 * 5s React swap): the progress bar IS the timer — its
 * `animationend` event advances the slide, so the bar and the panel
 * can never drift apart. Panels are stacked in one grid cell and
 * cross-fade (opacity + slight rise, index.css: tc-showcase-panel)
 * instead of remounting on every swap, so there is no abrupt content
 * change and no layout jump (the stack keeps the tallest panel's
 * height). Hovering pauses the bar (animationPlayState), which also
 * delays the advance; prefers-reduced-motion shows a static panel
 * with no bar and no autoplay. */
export function FeatureShowcase({ c }: { c: Copy }) {
  const [active, setActive] = useState(0)
  const [paused, setPaused] = useState(false)
  const reduced = usePrefersReducedMotion()
  const count = c.showcase.length

  return (
    <div className="mx-auto w-full max-w-[1440px] px-4 sm:px-6 lg:px-10">
      <div className="mx-auto mb-10 max-w-[760px] text-center">
        <h2 className="text-[clamp(30px,4.4vw,44px)] font-extrabold leading-tight tracking-[-0.025em]">
          {c.sec1H}
        </h2>
        <p className="mt-3.5 text-[17px] leading-relaxed text-muted-foreground">{c.sec1P}</p>
      </div>
      <div
        role="tablist"
        aria-label={c.sec1H}
        className="mb-10 flex flex-wrap justify-center gap-2.5"
        onMouseEnter={() => setPaused(true)}
        onMouseLeave={() => setPaused(false)}
      >
        {c.showcase.map((f, i) => {
          const TabIcon = SHOWCASE_ICONS[i]
          const isActive = i === active
          return (
            <button
              key={f.tab}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => setActive(i)}
              className={`relative overflow-hidden rounded-full border px-4 py-2.5 text-sm font-bold transition-colors ${
                isActive
                  ? 'border-navy bg-navy text-white dark:border-white dark:bg-white dark:text-navy'
                  : 'border-border bg-card text-muted-foreground hover:text-foreground'
              }`}
            >
              <span className="relative z-[1] inline-flex items-center gap-2">
                <TabIcon className="h-4 w-4" />
                {f.tab}
              </span>
              {isActive && !reduced ? (
                <span
                  className="tc-tab-progress absolute bottom-0 left-0 h-[3px] bg-teal-bright"
                  style={{
                    animationDuration: `${CYCLE_MS}ms`,
                    animationPlayState: paused ? 'paused' : 'running',
                  }}
                  onAnimationEnd={() => setActive((prev) => (prev + 1) % count)}
                />
              ) : null}
            </button>
          )
        })}
      </div>
      {/* Stacked cross-fade panels: all six share one grid cell, so
          switching never remounts content or moves the page. */}
      <div className="grid">
        {c.showcase.map((feature, i) => {
          const Visual = SHOWCASE_VISUALS[i]
          const Icon = SHOWCASE_ICONS[i]
          const isActive = i === active
          return (
            <div
              key={feature.tab}
              role="tabpanel"
              aria-hidden={!isActive}
              className={`tc-showcase-panel col-start-1 row-start-1 grid items-center gap-10 lg:grid-cols-[1fr_1.5fr] lg:gap-16 ${
                isActive
                  ? 'opacity-100 translate-y-0'
                  : 'pointer-events-none translate-y-3 opacity-0'
              }`}
            >
              <div>
                <h3 className="flex items-center gap-2.5 text-[30px] font-extrabold tracking-[-0.02em]">
                  <Icon className="h-7 w-7 flex-none text-teal" />
                  {feature.h}
                </h3>
                <p className="mb-8 mt-2.5 text-base leading-relaxed text-muted-foreground">
                  {feature.lead}
                </p>
                <div className="grid gap-x-8 gap-y-6 sm:grid-cols-2">
                  {feature.feats.map((f) => (
                    <div key={f.h}>
                      <h4 className="mb-1.5 text-[15.5px] font-bold">{f.h}</h4>
                      <p className="text-sm leading-relaxed text-muted-foreground">{f.p}</p>
                    </div>
                  ))}
                </div>
              </div>
              <div className="flex justify-center">
                <div className="w-full max-w-[880px]">
                  <Visual c={c} />
                </div>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
