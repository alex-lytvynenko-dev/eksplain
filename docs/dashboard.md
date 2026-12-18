# kdiag dashboard (frontend/)

React + TypeScript + Vite SPA, TanStack Query for data fetching/caching, Tailwind
for styling, react-router for the three routes. See README.md for the stack
and DECISIONS D10/D12/D13.

## Health score color bands

`GET /api/cluster` returns `health_score` (0-100, formula in DECISIONS D13,
duplicated as a comment in `backend/src/kdiag/api/routes.py`). The dashboard maps
it to a color band in `frontend/src/components/severity.ts` (`healthScoreBand`):

| Score range | Band       | Color (light / dark)                  |
|-------------|------------|----------------------------------------|
| `< 40`      | Critical   | red (`text-red-600` / `text-red-400`)   |
| `40–75`     | Degraded   | amber (`text-amber-600` / `text-amber-400`) |
| `> 75`      | Healthy    | emerald (`text-emerald-600` / `text-emerald-400`) |

Severity badge/tile/table colors (critical/high/medium/low/info) live in the same
file (`SEVERITY_CLASSES`) and are reused everywhere a severity is shown, so the
color-coding is consistent dashboard-wide.

## Adding a page or component

1. Pages live in `frontend/src/pages/`, one file per route; register the route in
   `frontend/src/App.tsx`'s `<Routes>`.
2. Shared, reusable pieces (badges, tiles, the evidence renderer) live in
   `frontend/src/components/`.
3. All data fetching goes through `frontend/src/api/client.ts` (typed wrappers over
   `fetch`) + TanStack Query (`useQuery`/`useMutation`), keyed via
   `frontend/src/api/queryKeys.ts` so `frontend/src/api/useSSE.ts` can invalidate
   the right caches on `scan_started`/`scan_finished`/`finding_update` SSE events
   without the page needing to poll.
4. Add `data-testid` attributes to anything a Playwright spec (`frontend/e2e/`)
   needs to assert on — existing specs are a good reference for the convention
   used (e.g. `finding-row`, `severity-tile-<severity>`, `scan-now-button`).
5. Run `cd frontend && npm run build` and `npx playwright test` (with a backend
   running, see `deploy/verify_phase_4.sh`) before considering a change done.
