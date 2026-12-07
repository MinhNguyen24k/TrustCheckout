import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown } from 'lucide-react'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import {
  buildZoneGroups,
  filterZoneGroups,
  formatZoneOffset,
  type ZoneGroup,
} from '@/lib/timezones'

/** Searchable IANA timezone dropdown (batch #19).
 *
 * A plain Radix Select cannot filter ~400 zones, so this is a small
 * combobox built from the shared Input: type to filter, arrows + Enter
 * to pick, Escape to close. The list comes from
 * `Intl.supportedValuesOf('timeZone')` (see lib/timezones.ts):
 * common zones first, then the rest. The org's stored value is
 * always in the list (buildZoneGroups guarantees it), so opening the
 * dropdown can never silently reset a saved zone.
 *
 * The input shows the selected zone when closed; typing filters the
 * list. Blurring without picking reverts the text to the selected
 * zone — a half-typed query is never mistaken for the setting. */

const MAX_ROWS = 100

type Labels = {
  common: string
  all: string
  searchPlaceholder: string
  noResults: string
  more: string // contains "{n}" for the remaining count
}

export function TimezoneSelect({
  value,
  onChange,
  labels,
  disabled,
}: {
  value: string
  onChange: (value: string) => void
  labels: Labels
  disabled?: boolean
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState(value)
  const [prevValue, setPrevValue] = useState(value)
  // Whether the user has typed in this open session. The input shows
  // the saved zone when closed, but that text must NOT filter the
  // list on open — otherwise opening the dropdown while
  // "Asia/Ho_Chi_Minh" is shown filters ~400 zones down to exactly
  // that one zone, which looks like only one timezone exists.
  // Filtering only starts once the user actually types.
  const [typed, setTyped] = useState(false)
  const [active, setActive] = useState<number | null>(null)
  const listRef = useRef<HTMLDivElement>(null)

  // The settings load after first render; keep the text in sync with
  // the saved value whenever the panel is closed (render-time
  // adjustment, per the React docs — not an effect).
  if (!open && prevValue !== value) {
    setPrevValue(value)
    setQuery(value)
  }

  const groups = useMemo(() => buildZoneGroups(value), [value])
  const filtered = useMemo(
    () => (typed ? filterZoneGroups(groups, query) : groups),
    [groups, query, typed],
  )
  const flat = useMemo(() => filtered.flatMap((g) => g.zones), [filtered])
  const truncated = flat.length > MAX_ROWS

  const select = (zone: string) => {
    onChange(zone)
    setQuery(zone)
    setOpen(false)
    setTyped(false)
    setActive(null)
  }

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!open) {
        setOpen(true)
        return
      }
      if (flat.length === 0) return
      setActive((prev) => {
        if (prev === null) return e.key === 'ArrowDown' ? 0 : flat.length - 1
        const next = prev + (e.key === 'ArrowDown' ? 1 : -1)
        return Math.max(0, Math.min(flat.length - 1, next))
      })
      return
    }
    if (e.key === 'Enter') {
      e.preventDefault()
      if (open && active !== null && flat[active]) {
        select(flat[active])
      } else if (open && flat.length === 1) {
        select(flat[0])
      }
      return
    }
    if (e.key === 'Escape') {
      e.preventDefault()
      setOpen(false)
      setQuery(value)
      setTyped(false)
      setActive(null)
    }
  }

  // Keep the active row visible while arrowing through the list.
  useEffect(() => {
    if (active === null) return
    const el = listRef.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)
    el?.scrollIntoView({ block: 'nearest' })
  }, [active])

  // Flat render rows with their global index (for keyboard navigation
  // and aria-activedescendant), grouped by heading, capped at
  // MAX_ROWS. Computed in a memo — never mutated during render.
  const groupedRows = useMemo(() => {
    const flatRows: { heading: ZoneGroup['heading']; zone: string; index: number }[] = []
    let idx = -1
    for (const g of filtered) {
      for (const zone of g.zones) {
        idx += 1
        if (idx >= MAX_ROWS) break
        flatRows.push({ heading: g.heading, zone, index: idx })
      }
      if (idx >= MAX_ROWS) break
    }
    const grouped: { heading: ZoneGroup['heading']; rows: typeof flatRows }[] = []
    for (const row of flatRows) {
      const last = grouped[grouped.length - 1]
      if (last && last.heading === row.heading) last.rows.push(row)
      else grouped.push({ heading: row.heading, rows: [row] })
    }
    return grouped
  }, [filtered])

  return (
    <div className="relative">
      <div className="relative">
        <Input
          role="combobox"
          aria-expanded={open}
          aria-autocomplete="list"
          aria-controls="timezone-listbox"
          aria-activedescendant={active !== null ? `timezone-option-${active}` : undefined}
          value={query}
          disabled={disabled}
          placeholder={labels.searchPlaceholder}
          onFocus={() => {
            setOpen(true)
            setTyped(false)
          }}
          onChange={(e) => {
            setQuery(e.target.value)
            setOpen(true)
            setTyped(true)
            setActive(null)
          }}
          onKeyDown={onKeyDown}
          onBlur={() => {
            setOpen(false)
            setQuery(value)
            setTyped(false)
            setActive(null)
          }}
          className="pr-8"
        />
        <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 h-4 w-4 -translate-y-1/2 opacity-50" />
      </div>
      {open ? (
        <>
          {/* Click-outside catcher; the input keeps focus because
              item clicks are handled on mousedown. */}
          <div
            className="fixed inset-0 z-40"
            onMouseDown={() => {
              setOpen(false)
              setQuery(value)
              setTyped(false)
              setActive(null)
            }}
          />
          <div
            id="timezone-listbox"
            role="listbox"
            ref={listRef}
            className="absolute z-50 mt-1 max-h-72 w-full overflow-auto rounded-md border bg-popover text-popover-foreground shadow-md"
          >
            {flat.length === 0 ? (
              <div className="px-3 py-2 text-sm text-muted-foreground">{labels.noResults}</div>
            ) : (
              groupedRows.map((group) => (
                <div key={group.heading}>
                  <div className="px-3 pb-0.5 pt-2 text-xs font-medium text-muted-foreground">
                    {group.heading === 'common' ? labels.common : labels.all}
                  </div>
                  {group.rows.map((row) => {
                    const offset = formatZoneOffset(row.zone)
                    return (
                      <button
                        key={row.zone}
                        type="button"
                        role="option"
                        id={`timezone-option-${row.index}`}
                        aria-selected={row.zone === value}
                        data-index={row.index}
                        // mousedown fires before blur: picking never
                        // loses to the input's blur handler reverting
                        // the text.
                        onMouseDown={(e) => {
                          e.preventDefault()
                          select(row.zone)
                        }}
                        onMouseEnter={() => setActive(row.index)}
                        className={cn(
                          'flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-sm hover:bg-accent',
                          active === row.index && 'bg-accent',
                        )}
                      >
                        <span className="truncate">
                          {row.zone}
                          {offset ? (
                            <span className="ml-2 text-xs text-muted-foreground">{offset}</span>
                          ) : null}
                        </span>
                        {row.zone === value ? (
                          <Check className="h-4 w-4 shrink-0" />
                        ) : null}
                      </button>
                    )
                  })}
                </div>
              ))
            )}
            {truncated ? (
              <div className="border-t px-3 py-2 text-xs text-muted-foreground">
                {labels.more.replace('{n}', String(flat.length - MAX_ROWS))}
              </div>
            ) : null}
          </div>
        </>
      ) : null}
    </div>
  )
}
