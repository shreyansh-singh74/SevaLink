# Blanket Run implementation verification

## Local React app

- `npm install` in `backend/frontend`: completed; 0 reported vulnerabilities.
- `npm run build`: passed; Vite produced the React bundle under `backend/frontend/dist/`.
- `./backend/test-local.sh`: passed all 38 smoke assertions.
- `python3 -m py_compile backend/local_server.py backend/src/*.py`: passed.
- `git diff --check`: passed.
- Coverage includes the served React shell, local API, coordinate validation, allocation totals and priority order, stale proposal rejection, approval and reservation, idempotent retry, remaining-demand accounting, assignment reload, and ten concurrent attempts with one winner and nine conflicts.
- The confirmed change from 90 to 80 protects the claimed pickup, releases 10 once, and enables separate approval for West. A stale review and a reduction to 79 both fail without a stock change.
- The standalone demo command verified the persisted winner in an isolated local session.

The local backend uses a lock-protected JSON file. These checks do not prove DynamoDB transaction behavior.

## AWS build

- `sam validate --lint`: passed; `backend/template.yaml` is a valid SAM template.
- `sam build`: passed for all six Lambda functions.
- December 19, 2026 — deployed blanket-run-dev to ap-south-1. All 20 cloud checks passed on simulated data.
- Ten concurrent claims gave one success and nine conflicts. A consistent DynamoDB read confirmed the sole claimed assignment of 80.
- North A reduced demand from 90 to 80. Releasing the open 10 once and separately approving the revised allocation covered West while preserving 230 total reservations.
- Confirmed CloudWatch invocation logs, reseeded and verified the initial proposal in Chromium against API Gateway. No field deliveries were tested.
