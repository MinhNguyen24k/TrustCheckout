import type { Lang } from '@/lib/i18n'

/**
 * Process Mining premium on/off switch (batch 26.45).
 *
 * The switch lives on the plan (`process_mining_premium_enabled`,
 * admin-editable) and the backend enforces it; these labels are
 * display only. IMPORTANT semantics: every existing Process Mining
 * analysis (overview, diagram, bottlenecks, staff, conformance,
 * before/after comparison) is available on EVERY plan. The switch
 * only gates the NEW premium features (automatic data collection,
 * alerts, journey segments / dropped-session replay, standard
 * process config, simulation, remediation assignment and
 * dark-pattern impact): on unlocks all of them, off locks them all.
 */
export function processMiningPremiumLabel(enabled: boolean, lang: Lang): string {
  if (lang === 'vi') {
    return enabled
      ? 'Khai phá quy trình cao cấp: Đã kích hoạt'
      : 'Khai phá quy trình cao cấp: Chưa kích hoạt'
  }
  return enabled
    ? 'Premium process mining: Activated'
    : 'Premium process mining: Not activated'
}

/** Premium feature keys, mirroring the backend `features` object. */
export type ProcessPremiumFeature =
  | 'tracking'
  | 'alerts'
  | 'journey_segments'
  | 'step_config'
  | 'simulation'
  | 'remediation'
  | 'dark_pattern_impact'
