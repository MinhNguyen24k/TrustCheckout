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

/**
 * What Premium actually does (batch 26.68) — the sub-lines shown
 * under the premium line on the pricing cards, only when the
 * switch is on. Free shows only "Chưa kích hoạt" / "Not activated"
 * and none of these lines. Every line is a feature that really
 * shipped: automatic collection from the tracking code (26.53),
 * standard-vs-actual comparison with flowcharts (26.59–26.62),
 * anomaly alerts (26.55), dark-pattern impact on drop-off steps
 * (26.57), the "Thực trạng hiện tại" / "Giải pháp" tabs (26.60),
 * and Premium sections in manager/staff reports (26.63).
 * Premium is ONE on/off switch per plan — there are no Premium
 * tiers, so every plan with the switch on shows the same lines.
 */
export function premiumFeatureLines(lang: Lang): string[] {
  if (lang === 'vi') {
    return [
      'Thu thập tự động từ mã theo dõi',
      'So sánh quy trình chuẩn/thực tế bằng flowchart',
      'Cảnh báo bất thường',
      'Tác động dark pattern tới bước khách không tiếp tục',
      'Thực trạng hiện tại và Giải pháp',
      'Báo cáo Cao cấp trong báo cáo quản lý/nhân viên',
    ]
  }
  return [
    'Automatic collection from the tracking code',
    'Standard vs actual process comparison with flowcharts',
    'Anomaly alerts',
    'Dark-pattern impact on steps where customers drop off',
    'Current state and Solutions',
    'Premium sections in manager/staff reports',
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
