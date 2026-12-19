# Blanket Run — Phase 1

A local, inspectable prototype for coordinating winter blanket stock and shelter requests. Every record in the starter scenario is simulated; this is not connected to DUSIB, an NGO, or a live shelter.

## Run the working preview

From the repository root:

```bash
python3 backend/local_server.py
```

Open **http://127.0.0.1:8000**. The local API and dashboard share the same server. No Python packages, AWS credentials, or Docker are needed.

The dashboard lets you:

- See blanket stock across three collection points and five shelter requests.
- Add simulated collection points and requests.
- Change a request quantity and see totals refresh.
- Reset the scenario to its starting values.

Local edits persist in `backend/.local/store.json`. The reset button restores the starter scenario.

## Verify the Phase 1 API

From the repository root, run:

```bash
./backend/test-local.sh
```

This starts an isolated local server, checks the dashboard, seed totals, input validation, create/update routes, and reset behavior, then shuts it down. It does not contact AWS.

## API routes

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | Local service status |
| GET | `/collection-points` | List stock locations |
| GET | `/collection-points/{id}` | Read one location |
| POST | `/collection-points` | Add a simulated stock location |
| PUT | `/collection-points/{id}` | Update a location |
| GET | `/shelter-requests` | List requests |
| GET | `/shelter-requests/{id}` | Read one request |
| POST | `/shelter-requests` | Add a simulated request |
| PUT | `/shelter-requests/{id}` | Update a request |
| POST | `/seed-data` | Reset simulated demo data |

The routes and response field names match the AWS API Gateway scaffold in `template.yaml`. The local JSON store is a development adapter; it is not DynamoDB.

## AWS deployment (not yet run)

This checkout currently has no AWS CLI, SAM CLI, boto3 package, or AWS credentials configured. The AWS stack has **not** been deployed or verified.

When ready, install AWS CLI and SAM CLI, configure a profile, then run:

```bash
cd backend
./deploy.sh
```

The template provisions API Gateway, Python Lambda handlers, and DynamoDB tables. Review the CloudFormation change set and expected charges before approving deployment. Do not use real shelter or personal data in this demo.

## Planned next phases

1. Allocation engine: priority tiers first, then minimize estimated straight-line transport cost within a tier.
2. Safe approval: reserve stock only after coordinator approval, using DynamoDB conditions/transactions and stale-version checks.
3. Volunteer claim flow: conditional claim and explicit review if a shelter request changes.
4. Deploy the working path and capture the AWS proof in the short demo.

