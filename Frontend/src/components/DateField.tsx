import { useEffect, useRef, useState } from 'react'
import { Calendar, X } from 'lucide-react'
import type { Lang } from '@/lib/i18n'
import {
  datePlaceholder,
  displayToIso,
  isoToDisplay,
  maskDateInput,
} from '@/lib/dateInput'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

const STRINGS: Record<
  Lang,
  { invalid: string; pick: string; clear: string; hint: string }
> = {
  vi: {
    invalid: 'Ngày không hợp lệ. Nhập theo dạng dd/mm/yyyy.',
    pick: 'Chọn ngày từ lịch',
    clear: 'Xóa ngày',
    hint: 'Định dạng dd/mm/yyyy',
  },
  en: {
    invalid: 'Invalid date. Use mm/dd/yyyy.',
    pick: 'Pick a date from the calendar',
    clear: 'Clear date',
    hint: 'Format mm/dd/yyyy',
  },
}

/** Localized date (or date-time) field, batch 26.82.
 *
 * The native `<input type="date">` renders mm/dd/yyyy whenever the
 * browser/OS locale is US English, even in the Vietnamese UI, so the
 * visible field is a masked text input: VI dd/mm/yyyy, EN mm/dd/yyyy.
 * The value exchanged with the parent stays ISO (`yyyy-mm-dd`, or
 * `yyyy-mm-ddTHH:mm` with `withTime`) exactly as before — no API or
 * timezone change. A hidden native input provides the calendar
 * picker via showPicker(); its own rendering is never shown.
 * Empty text means no date. Invalid text shows a localized error and
 * reports validity so the parent can block saving. */
export function DateField({
  id,
  value,
  onChange,
  onValidityChange,
  lang,
  withTime = false,
  disabled = false,
}: {
  id?: string
  /** ISO value: yyyy-mm-dd (or yyyy-mm-ddTHH:mm with withTime), '' = none */
  value: string
  onChange: (iso: string) => void
  onValidityChange?: (valid: boolean) => void
  lang: Lang
  withTime?: boolean
  disabled?: boolean
}) {
  const s = STRINGS[lang]
  const [text, setText] = useState(() => isoToDisplay(value, lang, withTime))
  const [invalid, setInvalid] = useState(false)
  const nativeRef = useRef<HTMLInputElement>(null)
  // Last ISO we emitted, so external value changes (record switch,
  // language switch) resync the text without clobbering typing.
  const emittedRef = useRef(value)

  useEffect(() => {
    if (value !== emittedRef.current) {
      emittedRef.current = value
      setText(isoToDisplay(value, lang, withTime))
      setInvalid(false)
      onValidityChange?.(true)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value])

  // Language switch: re-render the same ISO value in the new order
  // (adjust-state-during-render pattern, no effect needed).
  const [prevLang, setPrevLang] = useState(lang)
  if (lang !== prevLang) {
    setPrevLang(lang)
    const iso = displayToIso(text, prevLang, withTime)
    if (iso) setText(isoToDisplay(iso, lang, withTime))
  }

  const applyText = (next: string) => {
    setText(next)
    const iso = displayToIso(next, lang, withTime)
    if (iso === null) {
      setInvalid(next.trim() !== '')
      onValidityChange?.(false)
      return
    }
    setInvalid(false)
    onValidityChange?.(true)
    emittedRef.current = iso
    onChange(iso)
  }

  const openPicker = () => {
    const el = nativeRef.current
    if (!el) return
    try {
      el.showPicker()
    } catch {
      el.focus()
      el.click()
    }
  }

  return (
    <div>
      <div className="relative">
        <Input
          id={id}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          placeholder={datePlaceholder(lang, withTime)}
          aria-label={s.hint}
          aria-invalid={invalid || undefined}
          className={cn('pr-16', invalid && 'border-destructive')}
          value={text}
          disabled={disabled}
          onChange={(e) => applyText(maskDateInput(e.target.value, withTime))}
          onBlur={() => {
            // Normalize a valid entry to zero-padded display.
            const iso = displayToIso(text, lang, withTime)
            if (iso) setText(isoToDisplay(iso, lang, withTime))
          }}
        />
        {text && !disabled ? (
          <button
            type="button"
            aria-label={s.clear}
            title={s.clear}
            className="absolute top-1/2 right-9 -translate-y-1/2 rounded p-1 text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            onClick={() => applyText('')}
          >
            <X className="h-4 w-4" />
          </button>
        ) : null}
        <button
          type="button"
          aria-label={s.pick}
          title={s.pick}
          disabled={disabled}
          className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
          onClick={openPicker}
        >
          <Calendar className="h-4 w-4" />
        </button>
        {/* Hidden native picker: value stays ISO, rendering never shown. */}
        <input
          ref={nativeRef}
          type={withTime ? 'datetime-local' : 'date'}
          aria-hidden="true"
          tabIndex={-1}
          className="pointer-events-none absolute right-0 bottom-0 h-px w-px opacity-0"
          value={value}
          onChange={(e) => {
            const iso = e.target.value
            emittedRef.current = iso
            setText(isoToDisplay(iso, lang, withTime))
            setInvalid(false)
            onValidityChange?.(true)
            onChange(iso)
          }}
        />
      </div>
      {invalid ? (
        <p className="mt-1 text-xs text-destructive" role="alert">
          {s.invalid}
        </p>
      ) : null}
    </div>
  )
}
