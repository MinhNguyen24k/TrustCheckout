import { ShieldCheck } from 'lucide-react'

/**
 * The single TrustCheckout brand mark: a teal rounded square with a white
 * shield-check. Used by the landing header/footer, the auth page nav and
 * the app sidebar wordmark, so the brand renders identically everywhere.
 *
 * Before this, the app sidebar rendered a bare ShieldAlert (an outline
 * shield with an exclamation mark) while the landing page used this mark —
 * same brand, two different shields. The nav/feature icons are NOT this
 * component: ShieldAlert stays as the icon for the Findings and Risk
 * sidebar items, and the landing page's feature bullets keep their own
 * icons.
 */
export function LogoMark() {
  return (
    <span className="grid h-9 w-9 flex-none place-items-center rounded-[9px] bg-teal text-white">
      <ShieldCheck className="h-5 w-5" />
    </span>
  )
}
