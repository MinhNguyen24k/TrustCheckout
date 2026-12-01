import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "../locales/en.json";
import vi from "../locales/vi.json";

/**
 * i18n setup (Phase 2).
 *
 * Default language is Vietnamese (`vi`). The choice is persisted in
 * localStorage under `trustcheckout-lang` and switching calls
 * `i18n.changeLanguage` — no page reload. Every user-facing string
 * in the Phase 2 UI lives in `src/locales/{vi,en}.json` and is
 * reached through `t()`; see docs/phase2-frontend-notes.md for the
 * (short) list of strings that intentionally stay hardcoded.
 */

export const LANGUAGE_STORAGE_KEY = "trustcheckout-lang";

export type SupportedLanguage = "vi" | "en";

function detectLanguage(): SupportedLanguage {
  try {
    const stored = localStorage.getItem(LANGUAGE_STORAGE_KEY);
    if (stored === "vi" || stored === "en") return stored;
  } catch {
    // Storage unavailable: fall through to the default.
  }
  return "vi";
}

/** Persist the choice and switch language without reloading. */
export function setLanguage(language: SupportedLanguage): void {
  try {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, language);
  } catch {
    // Storage unavailable: the switch still applies for this session.
  }
  if (typeof document !== "undefined") {
    document.documentElement.lang = language;
  }
  void i18n.changeLanguage(language);
}

void i18n.use(initReactI18next).init({
  resources: {
    vi: { translation: vi },
    en: { translation: en },
  },
  lng: detectLanguage(),
  fallbackLng: "vi",
  interpolation: {
    escapeValue: false,
  },
});

if (typeof document !== "undefined") {
  document.documentElement.lang = i18n.language;
}

export default i18n;
