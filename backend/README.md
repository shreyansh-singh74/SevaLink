# Blanket Run: local app and AWS backend

This build is a coordinator tool for one simulated winter blanket drive. All names, quantities, priorities, and coordinates are demo values. The app is not connected to a shelter or relief organization.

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
- Claim a pickup with a demo volunteer name. A second claim is rejected.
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
| POST | `/assignments/{id}/claim` | Claim one open pickup; a conditional write chooses one volunteer |
| POST | `/shelter-requests/{id}/replan` | Confirm reduced demand using quantity, expectedVersion and openAssignmentIds. Release only this request’s open pickups. |
| POST | `/seed-data` | Local reset only. Cloud seeding requires direct Lambda invocation with AWS credentials. |

The local API uses a JSON store. The deployed API is intended to use API Gateway, Lambda, and DynamoDB. The coordinator dashboard can call a deployed API by setting the `api` query parameter to its base URL.

## AWS deployment status

The Mumbai demo passed 20 live checks on December 19, 2026. Use AWS CLI and SAM CLI for deployment.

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

The template defines API Gateway, Lambda handlers, and three DynamoDB tables. Review the CloudFormation change set and any expected charges before approving the deployment. The transaction guards existing rows in the proposal snapshot; a new row created concurrently after the scan is not guarded by a shared dataset revision counter, and the transaction size is intended for the small demo dataset. Do not use real shelter or personal data.

## Demo verification

The deploy script offers to invoke the seed Lambda directly. Use a fresh demo stack. Cloud seeding overwrites fixture IDs and clears assignments but leaves any extra points and requests you added. The remaining demo routes are unauthenticated. Keep the endpoint private to your test session, use simulated records only and remove the stack after testing.

Open the local dashboard with `?api=<API endpoint>` and generate and approve the initial plan. After approval, run `python3 backend/demo_claims.py <API-endpoint>` from the repository root, substituting the deployed URL. This claims the open North A pickup. The script checks the final stored volunteer via a fresh API read. Confirm the matching assignment in DynamoDB before recording. Report only the result observed against that environment.

The SAM functions use the Lambda Python runtime's included boto3 SDK. The requirements file outside the function source directory is not bundled by SAM.

### Network access and checks

The regional REST API restricts requests to the deployment network's public IPv4 address (SAM parameter `DemoCidr`). Anyone sharing that address can use the demo. If the network changes, redeploy from the new network and decline the optional reseed to keep state.

From the repo root, use `python3 backend/test_cloud.py <API-endpoint>` on a freshly seeded stack. This deliberately reserves the demo stock, races ten claims and approves the revised plan. Invoke the seed function again before filming. For an offline handler check, run `uv run --with 'moto[dynamodb]' python backend/test_handlers.py`.

After the demo, `sam delete --stack-name blanket-run-dev --region ap-south-1` prompts to remove the application including its demo tables. Review remaining CloudWatch log groups and SAM-managed artifact storage separately. The SAM bootstrap stack can be shared with other projects.
