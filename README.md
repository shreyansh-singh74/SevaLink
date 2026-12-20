<div align="center">
  <img src="backend/frontend/public/favicon.svg" alt="SevaLink logo" width="64" height="64" />
  <h1>SevaLink</h1>
  <p>Coordinate winter blanket drives, allocate by priority and distance, and prevent double-claimed pickups over Telegram and AWS.</p>
  <p>
    <a href="https://main.d1qij4zbiauvby.amplifyapp.com/"><strong>Live App</strong></a> ·
    <a href="https://main.d1qij4zbiauvby.amplifyapp.com/architecture/"><strong>Interactive Architecture</strong></a> ·
    <a href="docs/architecture/README.md"><strong>System Design</strong></a> ·
    <a href="backend/README.md"><strong>Backend Docs</strong></a>
  </p>
</div>

---

SevaLink solves one core problem: if a shelter needs **20 blankets** and two volunteers tap **Claim** at the same time, only one gets the load. Versioned DynamoDB records with conditional writes prevent double promises, and delivery, shelter receipt, and handout are tracked as separate steps so shortages stay visible.

> Uses a public DUSIB Delhi shelter directory with **simulated** supply and demand. Not connected to DUSIB or any relief organization.

## Architecture

<p align="center">
  <a href="docs/architecture/SevaLink-System-Architecture.png">
    <img src="docs/architecture/SevaLink-System-Architecture.png" alt="SevaLink AWS architecture diagram" width="100%" />
  </a>
</p>

<p align="center">
  <a href="docs/architecture/SevaLink-System-Architecture.svg">SVG</a> ·
  <a href="docs/architecture/SevaLink-System-Architecture.drawio">draw.io</a> ·
  <a href="docs/architecture/SevaLink-AWS.pdf">PDF</a>
</p>

- **Frontend:** React 19, Vite, Tailwind CSS v4, Radix UI, MapLibre GL (OpenFreeMap) & Leaflet fallback, hosted on **AWS Amplify**.
- **Backend:** Python 3.11 on **AWS Lambda**, **API Gateway** (REST + HTTP APIs), **DynamoDB** + **Streams**, **SSM Parameter Store**, and **CloudWatch Logs** (`ap-south-1`), defined in [backend/template.yaml](backend/template.yaml).
- **Dispatch:** Telegram Bot API webhook (`/telegram`) and expiring, role-scoped driver/shelter links (`/trip`).

## What It Does

- **Independent drives (`/#drives`)** — Manage `Overview`, `Stock & needs`, `City map`, `Team`, `Assign`, `Trips`, and `Report` with a per-drive coordinator key.
- **Priority-aware allocation** — Deterministic min-cost max-flow (`CRITICAL` → `HIGH` → `MEDIUM`), minimizing straight-line `blanket-km` while enforcing minimum loads and receiving windows.
- **Automatic Telegram dispatch** — Publishing a plan triggers DynamoDB Streams → Alerts Lambda to message eligible volunteers; competing claims are guarded by conditional writes.
- **Separate verification** — Volunteers report delivery, shelter contacts confirm counts via `/trip` or receipt links, and coordinators record handouts separately.
- **Delhi shelter map** — Bundled DUSIB snapshot (383 records across 11 districts, 183 mapped sites, 70 landmark hints) with address search and Google Maps handoff links.

## Run Locally

```bash
cd backend/frontend && npm ci && npm run build && cd ../..
python3 backend/local_server.py
```

Open **http://127.0.0.1:8000**. For hot-reload during frontend work, run `npm run dev` in `backend/frontend` while the Python server runs.

## Tests

```bash
./backend/test-local.sh
(cd backend && python3 test_drives.py && python3 test_drive_plan.py && python3 test_map_links.py && python3 test_drive_chat.py)
(cd backend && node --test test_trip.mjs frontend/src/*.test.js)
```

For simulated AWS/Telegram tests (`moto`), deploy steps, and Amplify packaging, see [backend/README.md](backend/README.md) and [docs/architecture/README.md](docs/architecture/README.md).
