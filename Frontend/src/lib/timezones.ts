/** IANA timezone list for the Settings dropdown (batch #19).
 *
 * The full list comes from `Intl.supportedValuesOf('timeZone')` — the
 * runtime's own IANA database — instead of a hardcoded copy, so it
 * never drifts from what the browser can actually render dates in.
 * The backend validates the saved value against its own tzdata
 * (`ZoneInfo` in settings_service.py), so a zone the browser knows
 * but the server does not is still rejected on save with the same
 * 422 the old text input produced; nothing about validation changes.
 *
 * One verified quirk: this runtime's `supportedValuesOf` omits a
 * few zones the backend's tzdata accepts — it lists the ICU alias
 * instead of the tzdb name (`Asia/Saigon` for `Asia/Ho_Chi_Minh`,
 * `Asia/Calcutta` for `Asia/Kolkata`, `Pacific/Enderbury` for
 * `Pacific/Kanton`) and omits `UTC` entirely. `EXTRA_ZONES` adds
 * those back, so the backend's default (`Asia/Ho_Chi_Minh`) is
 * always pickable. Verified by executing this module in Node 24.
 *
 * This module is pure (no React, no imports) so its list-building
 * can be executed and checked directly. */

/** Zones the backend's tzdata accepts but `supportedValuesOf`
 * omits (see the module note). Always merged into the list. */
const EXTRA_ZONES: string[] = [
  'Asia/Ho_Chi_Minh',
  'Asia/Kolkata',
  'UTC',
  'Pacific/Kanton',
  'America/Buenos_Aires',
]

export const COMMON_TIMEZONES: string[] = [
  'Asia/Ho_Chi_Minh',
  'Asia/Bangkok',
  'Asia/Singapore',
  'Asia/Kuala_Lumpur',
  'Asia/Jakarta',
  'Asia/Manila',
  'Asia/Tokyo',
  'Asia/Seoul',
  'Asia/Shanghai',
  'Asia/Hong_Kong',
  'Asia/Taipei',
  'Asia/Kolkata',
  'Asia/Dubai',
  'Europe/London',
  'Europe/Paris',
  'Europe/Berlin',
  'Europe/Amsterdam',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'America/Toronto',
  'America/Sao_Paulo',
  'Australia/Sydney',
  'Australia/Melbourne',
  'Pacific/Auckland',
  'UTC',
]

/** Every IANA zone the runtime knows, plus EXTRA_ZONES, sorted
 * alphabetically and deduplicated. Falls back to the common list on
 * a runtime without `Intl.supportedValuesOf`. */
export function getAllTimezones(): string[] {
  let supported: string[] = []
  try {
    supported = Intl.supportedValuesOf('timeZone')
  } catch {
    // Very old runtime: fall through to the curated list.
  }
  const merged = new Set([...EXTRA_ZONES, ...supported])
  if (merged.size === 0) return [...COMMON_TIMEZONES]
  return [...merged].sort()
}

export type ZoneGroup = { heading: 'common' | 'all'; zones: string[] }

/** Groups for the dropdown: common zones first, then everything
 * else. The org's stored value is always present and selectable,
 * even when the runtime's list does not contain it — it is prepended
 * to the common group, so the dropdown can never silently reset a
 * saved zone to something else. */
export function buildZoneGroups(stored?: string | null): ZoneGroup[] {
  const all = getAllTimezones()
  const common = [...COMMON_TIMEZONES]
  if (stored && !all.includes(stored) && !common.includes(stored)) {
    common.unshift(stored)
  }
  const rest = all.filter((z) => !common.includes(z))
  return [
    { heading: 'common', zones: common },
    { heading: 'all', zones: rest },
  ]
}

/** Case-insensitive substring filter over the groups. An empty query
 * returns the groups unchanged. */
export function filterZoneGroups(groups: ZoneGroup[], query: string): ZoneGroup[] {
  const q = query.trim().toLowerCase()
  if (!q) return groups
  return groups
    .map((g) => ({ ...g, zones: g.zones.filter((z) => z.toLowerCase().includes(q)) }))
    .filter((g) => g.zones.length > 0)
}

/** Current GMT offset of a zone, e.g. "GMT+7" for Asia/Ho_Chi_Minh
 * (null when the runtime cannot format it). Offsets are computed
 * live, so daylight-saving zones show today's offset. */
export function formatZoneOffset(zone: string): string | null {
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: zone,
      timeZoneName: 'shortOffset',
    }).formatToParts(new Date())
    return parts.find((p) => p.type === 'timeZoneName')?.value ?? null
  } catch {
    return null
  }
}
