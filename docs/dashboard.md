# Dashboard

The dashboard (`frontend/`) is a React app that the backend serves. It reads the [REST API](api.md) and refreshes when a scan finishes.

| Page | Shows |
|---|---|
| Overview (`/`) | The health score, a map of nodes and pods, and the five worst problems |
| Problems (`/findings`) | Every problem, worst first, with its cause and how to fix it. Filters are kept in the address, so a filtered list can be shared. |
| Checks (`/checks`) | What ran in the last scan, what passed, and what was skipped and why |
| History (`/history`) | The health score over time, and which problems are new or fixed |

On the map each ship is a node and each container is a pod. A lit container has a problem. A red hull means that the node itself is in trouble. Pods on the quay are waiting for a node.

## Problems and findings

The API returns one finding per object. The dashboard joins findings of one check and one workload into a problem, so three crashing pods of one Deployment are one entry. Missing resource settings and a missing EBS driver are one entry for the whole cluster.

## Health score

The score says how much there is to fix. It counts problems, as the list does, not objects: five crashing pods of one Deployment are one problem. Each problem that is not muted adds 25 points of penalty if critical, 10 if high, 3 if medium and 1 if low, and the score is `100 * 75 / (75 + penalty)`. One critical problem gives 75 and one high problem 88. The score never reaches 0, so each fix raises it, however large the cluster is. Below 40 the dashboard says "Needs attention now", up to 75 "Needs work", and above that "Healthy". There is no score when the cluster cannot be read.

## Muting

Open a problem and choose "Mute this problem". A muted problem leaves the lists and the score until the time is over or you unmute it under Problems, "Muted". A replaced pod gets a new name, so to keep a pod's problem muted, mute the check in its namespace.

## Alerts

Eksplain can send new problems to Slack or any webhook, so nobody has to keep the page open. Set `EKSPLAIN_ALERT_WEBHOOK_URL`, for example with `docker run -e EKSPLAIN_ALERT_WEBHOOK_URL=https://hooks.slack.com/services/...`. The History page shows whether alerts are on, and has a button to send a test. The other settings and the message are in the [API reference](api.md#alerts).

## Keeping the history

History and mutes are stored in a file. With Docker, mount a volume at `/data` (`-v eksplain-data:/data`). With Helm, set `persistence.enabled=true`. On EKS this needs the EBS CSI driver and a default StorageClass.

## Working on the dashboard

`python -m tests.sim.serve` serves it with a made-up cluster (see [the simulator](../backend/tests/sim/README.md)), so no cluster is needed.

- `src/pages/` has one file per page. Routes are in `src/App.tsx`.
- `src/api/queries.ts` has one hook per thing the pages read. `useSSE.ts` refreshes all of them after a scan.
- `src/lib/problems.ts` groups findings and holds the title, cause and steps for each check. A new check works without an entry there, but reads better with one. Add its short name and what it looks for to `src/lib/areas.ts`.
- `src/index.css` holds all styles. Colours are variables at the top, one set per theme.
- Each severity has its own shape (`src/lib/severity.ts`) besides its colour. Always show it next to a word.
- Fonts are bundled. Load nothing from other servers, because clusters often have no internet access.
- `npm run readme-images` takes the README's screenshots and clip again from the made-up cluster. Run it when the screens change.
- `make test-ui` runs the browser tests in `frontend/e2e/`. The tests in `e2e/lab/` need the mock lab and run with `make verify-ui`.
