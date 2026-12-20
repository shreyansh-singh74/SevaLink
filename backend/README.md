# Blanket Run: local app and AWS backend

Blanket Run supports independent drives and a shared simulation. The Delhi directory contains public records. The shared demo uses simulated supply and demand. The app is not connected to a shelter or relief organization.

## Independent drives

Open `/#drives` for a fresh workspace, a saved coordinator key or an independent 20-blanket rehearsal. See the [end-to-end recording guide](../docs/recording-run.md). The existing demo remains separate. The new `POST /drives` coordinator API uses the same network restriction as the demo, plus a per-drive key for access to existing drives. A separate HTTPS `GET /trip` page and `POST /trip` command handler support expiring driver and receiving links. Only the local rehearsal backend uses the filesystem. AWS drives use conditional DynamoDB writes.

### Automatic Telegram dispatch

On AWS, use **My drives → Team → Create volunteer code**. Share the invitation once in a trusted group. Volunteers open the bot privately or paste the BR code and choose capacity. The code expires in 24 hours. Disable it after enrollment. Possession authorizes joining and does not verify real identity. The bot uses one current drive per Telegram account. Finish active trips and send /stop before switching.

**Assign → Publish to Telegram** enables current and future eligible loads. DynamoDB Streams triggers a Lambda that alerts enrolled volunteers. The signed webhook rechecks capacity, receiving hours and stock on claim. Conditional writes protect against competing claims. The bot sends directions after a successful claim. Volunteers can use /offers and /mine, record collection, flag problems and report delivery. The coordinator still confirms shelter receipt and handouts separately. Trips refresh every four seconds while visible. Pausing stops new self-claims. Use the separate shared demo only for the older individual invitations.

Run `python3 test_drive_chat.py` and, for each of `test_telegram_drive.py` and `test_drive_alerts.py`, run `uv run --with 'moto[dynamodb,ssm]' python FILE` from this folder. These tests simulate messaging without contacting volunteers.

Run `python3 test_drives.py`, `python3 test_drive_plan.py`, `python3 test_map_links.py` and `node --test test_trip.mjs frontend/src/*.test.js` from the backend folder for the new functionality. Keep private keys, links, contacts and runtime files out of Git.

## Run the React app locally

From the repository root:

```bash
cd backend/frontend
npm ci
npm run build
cd ../..
python3 backend/local_server.py
```

Open **http://127.0.0.1:8000**. The Python server serves the Vite-built React files and a standard-library local API. Local records live in `backend/.local/store.json`; Reset demo data restores the fixture and clears assignments.

For frontend development, start `python3 backend/local_server.py` in one terminal, then run `cd backend/frontend && npm run dev` in another. Vite proxies API calls to the local server.

## What works in the local preview

- View and edit simulated collection points and shelter requests.
- Generate an allocation proposal: maximize CRITICAL demand first, then HIGH, then MEDIUM; within a tier, minimize quantity-weighted straight-line distance.
- Review each proposed source, destination, quantity, priority, distance estimate, and any unfilled need.
- Approve a current proposal. The local API rechecks versions, reserves stock, records allocated shelter quantities, and creates open pickup assignments.
- In local rehearsal, claim a pickup with a demo volunteer name. A second claim is rejected.
- Reset the fixture.

This preview uses a process lock and JSON file. It demonstrates the workflow, not DynamoDB concurrency behavior. The AWS Lambda implementation uses DynamoDB transactions and conditional updates, verified on AWS in Mumbai.

The `blanket-km` summary is quantity × approximate straight-line kilometres. It is not a vehicle route length, travel time, or measured transportation cost. Coordinates and all sample data are simulated. The first version relies on coordinators entering counts they have already checked as usable; it does not yet manage inspection of uncounted or damaged donations.

## Local verification

From the repository root:

```bash
./backend/test-local.sh
```

The smoke flow covers the local UI/API, coordinates validation, proposal totals, stale-plan rejection, approval/idempotency, remaining demand, assignment reload, and duplicate claim rejection. It does not call AWS.

## API routes

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | Local service status or AWS Lambda health response |
| GET | `/collection-points` | List simulated stock locations |
| GET | `/collection-points/{id}` | Read one location |
| POST | `/collection-points` | Add a location with usable inventory and approximate coordinates |
| PUT | `/collection-points/{id}` | Update location and stock |
| GET | `/shelter-requests` | List shelter demand |
| GET | `/shelter-requests/{id}` | Read one request |
| POST | `/shelter-requests` | Add a request with priority and approximate coordinates |
| PUT | `/shelter-requests/{id}` | Change request details without reducing below already allocated quantity |
| POST | `/allocation-proposals` | Generate a deterministic proposal; does not reserve stock |
| POST | `/allocation-approvals` | Recompute and atomically reserve a current proposal on AWS |
| GET | `/assignments` | List generated pickup assignments |
| POST | `/assignments/{id}/claim` | Local rehearsal only. AWS requires Telegram |
| POST | `/shelter-requests/{id}/replan` | Confirm reduced demand using quantity, expectedVersion and openAssignmentIds. Release only this request’s open pickups. |
| POST | `/seed-data` | Local reset only. Cloud seeding requires direct Lambda invocation with AWS credentials. |

The local API uses a JSON store. The deployed API is intended to use API Gateway, Lambda, and DynamoDB. The coordinator dashboard can call a deployed API by setting the `api` query parameter to its base URL.

## AWS deployment status

Use AWS CLI and SAM CLI for deployment.

Copy the example settings file and edit the profile/region/stack values:

```bash
cd backend
cp .env.example .env
```

Authenticate separately with `aws login` (or configure SSO with `aws configure sso --profile <profile>`). The `.env` file only selects the profile, AWS region, and stack name; it is not an AWS credentials file. Never add access keys or session tokens to it. It is ignored by Git.

After configuring a profile, run:

```bash
./deploy.sh
```

The template defines API Gateway, Lambda handlers, and five DynamoDB tables. Review the CloudFormation change set and any expected charges before approving the deployment. The transaction guards existing rows in the proposal snapshot; a new row created concurrently after the scan is not guarded by a shared dataset revision counter, and the transaction size is intended for the small demo dataset. Do not use real shelter or personal data.

## Demo verification

The deploy script offers to invoke the seed Lambda directly. Use a fresh demo stack. Cloud seeding overwrites fixture IDs and clears assignments but leaves any extra points and requests you added. The remaining demo routes are unauthenticated. Keep the endpoint private to your test session, use simulated records only and remove the stack after testing.

Open the AWS-backed dashboard at `#overview`. Use [the volunteer walkthrough](../docs/volunteer-delivery.md) to link a Telegram account and claim a load. The ten-name race script is for local rehearsal only.

The SAM functions use the Lambda Python runtime's included boto3 SDK. The requirements file outside the function source directory is not bundled by SAM.

### Network access and checks

The regional REST API restricts requests to the deployment network's public IPv4 address (SAM parameter `DemoCidr`). Anyone sharing that address can use the demo. If the network changes, redeploy from the new network and decline the optional reseed to keep state.

From the repo root, use `python3 backend/test_cloud.py <API-endpoint>` on a freshly seeded stack. This deliberately reserves the demo stock. Never run it against an active drive. For an offline handler check, run `uv run --with 'moto[dynamodb]' python backend/test_handlers.py`.

After the demo, `sam delete --stack-name blanket-run-dev --region ap-south-1` prompts to remove the application including its demo tables. Review remaining CloudWatch log groups and SAM-managed artifact storage separately. The SAM bootstrap stack can be shared with other projects.

## Delhi directory and volunteer handoff

The Shelters page reads a bundled [DUSIB snapshot](frontend/public/data/delhi-shelters.json). Run `python3 backend/scripts/import_delhi_shelters.py` from the repo root, review the diff and rebuild the frontend to refresh it. The importer joins the [district report](https://delhishelterboard.in/occupancy-report/index-ag2.php) and [map](https://delhishelterboard.in/night-shelter/map/) by NS code and checks normalized names for mapped entries. It excludes food centers, corrects coordinate order using Delhi bounds and leaves missing or zero coordinates empty. The December 19 snapshot has 383 shelter records across 11 districts, with 183 mapped at 173 distinct coordinates. Some are seasonal. Verify current operation and location before any trip. Listed capacity does not measure occupancy or blanket need.

MapLibre loads OpenFreeMap tiles online. Selecting a mapped shelter opens directions, prepares a WhatsApp location draft or fills a simulated request form. A coordinator supplies the quantity and priority and saves explicitly. Approved dispatch cards offer a separate WhatsApp draft containing both pickup and destination pins. The coordinator reviews and sends it manually and the volunteer claims through the linked Telegram account. There is no WhatsApp webhook, live GPS feed or automatic dispatch.

To default a checkout to AWS, set `VITE_API_BASE` to the API Gateway stage URL in ignored `backend/frontend/.env.local` before building. The header checks the actual health response. Use `/?mode=local#dispatch` for an isolated local rehearsal or `/#dispatch` for the configured backend. A local volunteer link only opens on the host machine.

The root opens the landing page. Use `#overview`, `#shelters`, `#dispatch`, `#plan`, `#pickups` and `#activity` to bookmark each task. A shared draft never claims a pickup. See the [judge review and build plan](../docs/product-review.md) and [WhatsApp and Telegram guide](../docs/messaging.md).


## Rehearse without touching AWS

Run these from the repository root after the frontend build.

```bash
python3 backend/test_local.py
for suite in handlers volunteers partial emergency receipts handoff
do
  uv run --with 'moto[dynamodb,ssm]' python "backend/test_${suite}.py" || exit 1
done
```

The handoff test exercises stale partial claims, a request reduction, protected quantities and a shelter count of 17 out of 20. Use `uv run --with 'boto3[crt]' python backend/setup_telegram.py --check` separately to check the deployed bot without changing registration or contacting users.
