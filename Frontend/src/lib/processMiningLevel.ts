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
/**
 * Batch 26.70: the pricing cards no longer show this on/off label —
 * they show only the Premium title plus the short feature lines
 * below. This function stays for the Admin plan table, where the
 * on/off state is operational information, not marketing copy.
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

/** Title shown above the Premium lines on the pricing cards (26.70). */
export function premiumTitle(lang: Lang): string {
  return lang === 'vi' ? 'Khai phá quy trình cao cấp' : 'Premium process mining'
}

/**
 * What Premium actually does — at most three short sub-lines shown
 * under the Premium title on the pricing cards (batch 26.71), only
 * on paid plans with the switch on. Free shows no Premium block at
 * all. Every line is a feature that really shipped: automatic
 * collection from the tracking code (26.53) and anomaly alerts
 * (26.55); standard-vs-actual comparison with flowcharts
 * (26.59–26.62); dark-pattern impact on drop-off steps (26.57)
 * and the "Thực trạng hiện tại" / "Giải pháp" tabs (26.60).
 * Premium is ONE on/off switch per plan — there are no Premium
 * tiers, so every plan with the switch on shows the same lines.
 */
export function premiumFeatureLines(lang: Lang): string[] {
  if (lang === 'vi') {
    return [
      'Thu thập tự động & cảnh báo bất thường',
      'So sánh chuẩn – thực tế',
      'Tác động dark pattern & giải pháp',
    ]
  }
  return [
    'Automatic collection & anomaly alerts',
    'Standard vs actual process',
    'Dark-pattern impact & solutions',
  ]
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
