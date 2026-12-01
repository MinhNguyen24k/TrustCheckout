import { useTranslation } from "react-i18next";
import { setLanguage, type SupportedLanguage } from "../lib/i18n";

/**
 * Vietnamese / English language switcher (Phase 2).
 *
 * Persists the choice in localStorage (`trustcheckout-lang`) and
 * switches via `i18n.changeLanguage` — no page reload.
 */
export function LanguageSwitcher() {
  const { t, i18n } = useTranslation();

  return (
    <select
      value={i18n.language}
      onChange={(event) =>
        setLanguage(event.target.value as SupportedLanguage)
      }
      aria-label={t("layout.languageLabel")}
      title={t("layout.languageLabel")}
      className="h-9 rounded-md border border-input bg-background px-2 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-ring"
    >
      <option value="vi">Tiếng Việt</option>
      <option value="en">English</option>
    </select>
  );
}
