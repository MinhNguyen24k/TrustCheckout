# Migration plan: Shadcn Admin (repo root) → `Frontend/`

**Status: plan only. The move has NOT happened. Alan's actual Shadcn Admin
repository is not in this folder, so nothing here claims to have migrated
it. Do not run this plan against a repository you have not audited first.**

Source of truth: Phase 0, Section A (audit assumptions + target structure).
The Phase 0 document explicitly marks every assumption below as
"to be verified, not assumed true" — if the audit contradicts an
assumption, the audit wins and this plan is re-issued from the verified
inventory.

## 0. Preconditions (do not skip)

- You are on branch `feature/trustcheckout-foundation` (or a fresh branch
  cut from it), with a clean working tree (`git status` clean).
- The Shadcn Admin app currently installs cleanly from its lockfile and
  runs locally (record the command and the successful run in the migration
  log, e.g. `docs/phase1/migration-log.md` — create it in Step 1).
- A full backup exists: push the branch to the remote before any move.

## 1. Audit (read-only, ~1 hour)

Inventory the repo root and record, per file/folder:

| Item | Record |
| --- | --- |
| Component, layout and route folders | Full file listing |
| `package.json` / lockfile | Dependency list, Node version |
| Config files (`vite.config.*`, `tsconfig.*`, Tailwind, shadcn `components.json`) | Which exist, and what they reference |
| Template demo pages / demo data | Classify each: **Keep** (maps to a TrustCheckout feature), **Adapt** (useful shell, content changes), **Remove-with-justification** (template-only, no TrustCheckout equivalent) |
| Git history | `git log --oneline | head -20`, confirm history is worth preserving |

Commit the inventory as `docs/phase1/migration-log.md`. Nothing moves yet.

## 2. Create the target skeleton (no code moved)

```bash
git checkout -b feature/trustcheckout-frontend-migration
mkdir -p Frontend
# Copy ONLY the repo-root .gitignore additions needed for Frontend/
# (node_modules, dist, .env) — do not touch Backend/ or Infra/.
git add Frontend docs/phase1/migration-log.md
git commit -m "chore: create Frontend/ skeleton (no code moved yet)"
```

## 3. Move in small, reversible steps (one commit per step)

Use `git mv` — never plain `mv` + `git add` — so Git preserves history.

```bash
# Step 3a — package manifest and lockfile first (so install can be tested)
git mv package.json Frontend/package.json
git mv pnpm-lock.yaml Frontend/pnpm-lock.yaml   # or package-lock.json / yarn.lock, whichever exists
git mv vite.config.ts Frontend/vite.config.ts   # adjust only paths that point at the old root
git commit -m "chore: move package manifest and Vite config to Frontend/"

# Step 3b — source tree
git mv src Frontend/src
git mv public Frontend/public
git mv components.json Frontend/components.json
git commit -m "chore: move Shadcn Admin source tree to Frontend/"

# Step 3c — config files (tsconfig, tailwind, postcss, eslint) one at a time,
# running the app after each one. Fix only import paths that broke.
```

**Checkpoint after every step:** `cd Frontend && npm install && npm run dev`
must start the app, and `npm run build` must succeed. If a step breaks
the app, `git reset --hard` to the previous commit and re-do that step
smaller. Never accumulate broken steps.

## 4. Re-point the API base URL (do not hardcode the backend)

- Add `Frontend/.env.example` with `VITE_API_URL=http://localhost:8000`
  (the Phase 1 backend). No real backend URL in Git.
- All API calls must go through one central client module
  (`Frontend/src/lib/api.ts` or the existing equivalent) — do not let
  components call `fetch("/api/...")` directly. This is a Phase 2
  requirement; the migration must not create new direct calls.

## 5. Remove template-only content — with justification, per file

For every file classified **Remove-with-justification** in Step 1, delete
it in its own commit with the reason in the commit message, e.g.
`chore: remove template demo dashboard (no TrustCheckout equivalent)`.
Never bulk-delete template files in one commit: the reviewer must be able
to see what was removed and why.

## 6. Final verification (before merging)

- [ ] `cd Frontend && npm install` from a clean checkout works.
- [ ] `npm run dev` serves the app; all kept routes render.
- [ ] `npm run build` succeeds.
- [ ] No file at the repo root still imports from the old locations
      (`grep -r "from ['\"]\./src" Frontend/src` returns nothing stale).
- [ ] `git log --follow Frontend/src/App.tsx` (or the root component)
      still shows the original history.
- [ ] The Phase 1 backend (`Backend/`) is untouched by this migration.
- [ ] Migration log updated with what was kept / adapted / removed.

Merge only when every box is checked. The frontend is **not** connected
to the backend by this migration — that is Phase 2/3 work (auth, then
real API integration), not a migration acceptance criterion.

## What this plan deliberately does NOT do

- It does not redesign the UI, change the design system, or add features.
- It does not connect the frontend to the backend.
- It does not delete Git history or squash the template's commits.
