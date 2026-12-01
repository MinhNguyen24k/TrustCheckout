/**
 * Light / dark theme (Phase 2, Tailwind CSS 4 class strategy).
 *
 * The `dark` class on <html> selects the `.dark` tokens in
 * src/index.css (`@custom-variant dark`). The preference is
 * persisted in localStorage under `trustcheckout-theme`:
 * "light" | "dark" | "system". On first visit ("system") the OS
 * preference decides. The inline script in index.html applies the
 * class before the app loads so there is no flash of wrong theme;
 * `initTheme()` re-applies the same logic once the app boots.
 */

export type ThemePreference = "light" | "dark" | "system";
export type EffectiveTheme = "light" | "dark";

export const THEME_STORAGE_KEY = "trustcheckout-theme";

export function getStoredTheme(): ThemePreference {
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY);
    if (stored === "light" || stored === "dark" || stored === "system") {
      return stored;
    }
  } catch {
    // Storage unavailable: fall through to the default.
  }
  return "system";
}

export function getEffectiveTheme(preference: ThemePreference): EffectiveTheme {
  if (preference !== "system") return preference;
  if (
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches
  ) {
    return "dark";
  }
  return "light";
}

/** Apply the preference to <html>. Returns the effective theme. */
export function applyTheme(preference: ThemePreference): EffectiveTheme {
  const effective = getEffectiveTheme(preference);
  if (typeof document !== "undefined") {
    document.documentElement.classList.toggle("dark", effective === "dark");
  }
  return effective;
}

/** Persist the preference and apply it. Returns the effective theme. */
export function setThemePreference(
  preference: ThemePreference,
): EffectiveTheme {
  try {
    localStorage.setItem(THEME_STORAGE_KEY, preference);
  } catch {
    // Storage unavailable: the switch still applies for this session.
  }
  return applyTheme(preference);
}

/** Apply the stored (or system) theme. Called once in main.tsx. */
export function initTheme(): EffectiveTheme {
  return applyTheme(getStoredTheme());
}
