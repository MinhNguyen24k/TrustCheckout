import { create } from "zustand";
import type { Organization } from "../types";

/**
 * Current organisation / website selection, persisted in
 * localStorage (ids only — no tokens, no user data).
 *
 * Persistence is done manually in the setters rather than with the
 * zustand `persist` middleware, to keep the stored shape explicit
 * and versioned.
 */

const STORAGE_KEY = "trustcheckout:selection:v1";

interface PersistedSelection {
  currentOrgId: string | null;
  currentWebsiteId: string | null;
}

const EMPTY_SELECTION: PersistedSelection = {
  currentOrgId: null,
  currentWebsiteId: null,
};

function loadSelection(): PersistedSelection {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return EMPTY_SELECTION;
    const parsed = JSON.parse(raw) as Partial<PersistedSelection>;
    return {
      currentOrgId:
        typeof parsed.currentOrgId === "string" ? parsed.currentOrgId : null,
      currentWebsiteId:
        typeof parsed.currentWebsiteId === "string"
          ? parsed.currentWebsiteId
          : null,
    };
  } catch {
    return EMPTY_SELECTION;
  }
}

function saveSelection(selection: PersistedSelection): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(selection));
  } catch {
    // Storage unavailable (private mode, quota): selection just
    // won't survive a reload. Not fatal.
  }
}

interface OrgState extends PersistedSelection {
  setCurrentOrgId: (id: string | null) => void;
  setCurrentWebsiteId: (id: string | null) => void;
  /**
   * If nothing is selected (or the stored org no longer exists),
   * select the first organisation from a freshly loaded list.
   * No-op when the list is empty.
   */
  ensureOrgSelected: (orgs: Organization[]) => void;
  clearSelection: () => void;
}

export const useOrgStore = create<OrgState>()((set, get) => ({
  ...loadSelection(),

  setCurrentOrgId: (id) => {
    // A website belongs to one org; switching org clears the website.
    const next: PersistedSelection = {
      currentOrgId: id,
      currentWebsiteId: null,
    };
    saveSelection(next);
    set(next);
  },

  setCurrentWebsiteId: (id) => {
    const next: PersistedSelection = {
      currentOrgId: get().currentOrgId,
      currentWebsiteId: id,
    };
    saveSelection(next);
    set(next);
  },

  ensureOrgSelected: (orgs) => {
    const { currentOrgId } = get();
    if (orgs.length === 0) {
      if (currentOrgId !== null) get().setCurrentOrgId(null);
      return;
    }
    if (currentOrgId === null || !orgs.some((org) => org.id === currentOrgId)) {
      get().setCurrentOrgId(orgs[0].id);
    }
  },

  clearSelection: () => {
    saveSelection(EMPTY_SELECTION);
    set(EMPTY_SELECTION);
  },
}));
