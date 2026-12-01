import { useState } from "react";
import { Moon, Sun } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  applyTheme,
  getEffectiveTheme,
  getStoredTheme,
  setThemePreference,
  type EffectiveTheme,
} from "../lib/theme";
import { Button } from "./ui/Button";

/**
 * Light/dark theme toggle (Phase 2).
 *
 * Switches between the explicit "light" and "dark" preferences and
 * persists the choice in localStorage (`trustcheckout-theme`). On
 * first visit the preference is "system" and the OS setting decides;
 * the first toggle stores an explicit choice. Accessible label is
 * translated via i18n.
 */
export function ThemeToggle() {
  const { t } = useTranslation();
  const [effective, setEffective] = useState<EffectiveTheme>(() =>
    applyTheme(getStoredTheme()),
  );

  const toggle = () => {
    const next: EffectiveTheme = effective === "dark" ? "light" : "dark";
    setThemePreference(next);
    setEffective(getEffectiveTheme(next));
  };

  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      onClick={toggle}
      aria-label={
        effective === "dark"
          ? t("layout.themeToggleLight")
          : t("layout.themeToggleDark")
      }
      title={
        effective === "dark"
          ? t("layout.themeToggleLight")
          : t("layout.themeToggleDark")
      }
    >
      {effective === "dark" ? (
        <Sun className="h-4 w-4" aria-hidden="true" />
      ) : (
        <Moon className="h-4 w-4" aria-hidden="true" />
      )}
    </Button>
  );
}
