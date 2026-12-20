# SevaLink architecture

[Current deployed system, recording script and architecture diagram](docs/architecture/README.md) · [Interactive walkthrough](https://main.d1qij4zbiauvby.amplifyapp.com/architecture/)

The sections below preserve the earlier Blanket Run prototype design. The deployed independent-drive workflow uses Telegram.

## Product boundary

Blanket Run helps a volunteer coordinator move usable winter blankets from collection points to current shelter or outreach requests. The coordinator proposes and approves allocations. Volunteers claim pickup assignments. The system tracks supplies and tasks, not individual people.

All Phase 1 records are simulated. The project has no NGO, shelter, DUSIB, or government integration and has not been validated by an operations partner.

## Original local React preview

```mermaid
flowchart LR
    Browser[React dashboard built with Vite]
    Server[Python standard-library HTTP server]
    Store[(Local JSON file)]
    Fixture[Simulated data fixture]

    Browser -->|HTTP and JSON| Server
    Server -->|Static React build| Browser
    Server -->|Read and write| Store
    Server -->|Initial seed and reset| Fixture
```

The React app is built in `backend/frontend/`; `backend/local_server.py` serves its build and a local JSON API. The API reads and writes `backend/.local/store.json`; when no store exists, it copies the fixture from `backend/src/demo_data.py`. The local workflow supports records, allocation proposals, approval, volunteer claims and reviewed request reductions. Its lock-protected JSON updates are only a local simulation; they are not DynamoDB transactions and do not call AWS.

## Hackathon target: AWS-backed coordinator flow

```mermaid
flowchart LR
    UI[Local coordinator dashboard]
    API[Amazon API Gateway]
    CP[Collection point Lambda]
    SR[Shelter request Lambda]
    DR[Allocation and assignment Lambdas<br/>propose, approve, claim, release]
    CPT[(DynamoDB<br/>collection points)]
    SRT[(DynamoDB<br/>shelter requests)]
    AT[(DynamoDB<br/>plans and assignments)]
    CW[Amazon CloudWatch logs]

    UI -->|HTTPS JSON| API
    API --> CP
    API --> SR
    API --> DR
    CP <--> CPT
    SR <--> SRT
    DR <--> CPT
    DR <--> SRT
    DR <--> AT
    CP -. logs .-> CW
    SR -. logs .-> CW
    DR -. logs .-> CW
```

The React dashboard can remain local and call the deployed API. The coordinator reviews a priority-first, minimum-distance proposal before approval. A DynamoDB transaction checks the proposal snapshot, reserves stock, updates remaining demand, and creates pickup assignments. A conditional assignment update allows only one volunteer to claim a pickup. Verified in Mumbai on December 19, 2026.

The hackathon version uses simulated records and has no real user accounts. Volunteer claims use a demo-entered name only. Do not enter real volunteer phone numbers, recipient names, or private shelter information in it. The first version treats coordinator-entered inventory as usable stock; a separate intake-inspection workflow is deferred.

## Later pilot: coordinator website plus volunteer WhatsApp

```mermaid
flowchart LR
    Coord[Coordinator website]
    Auth[Amazon Cognito]
    WA[WhatsApp Business Platform<br/>private volunteer chat]
    Webhook[API Gateway webhook]
    Lambda[Python Lambda application]
    DB[(DynamoDB source of truth)]
    Queue[Optional SQS notification queue]
    Secrets[AWS Secrets Manager<br/>WhatsApp credentials]
    Logs[Amazon CloudWatch]

    Coord --> Auth --> Lambda
    WA -->|Button reply or message| Webhook --> Lambda
    Lambda <--> DB
    Lambda -->|Task notification| Queue --> WA
    Lambda --> Secrets
    Lambda -. logs .-> Logs
```

In a later pilot, coordinator sign-in can use Cognito. Volunteers do not need a separate password-based app by default: the coordinator can invite a volunteer, the volunteer can start a private chat, and the system can link that WhatsApp sender to the invited volunteer record using a one-time code. A WhatsApp button response must still pass through the same conditional DynamoDB claim operation as a website action.

WhatsApp is a communication channel, not the source of truth. Use private one-to-one chats for task actions; do not assume a bot can read an existing volunteer group. Meta documents a separate Groups API, but access and setup must be checked for the actual business account before relying on it. Keep phone numbers and assignment details private, and collect only the information needed for the task.

## Core state transitions

The demo accepts already-inspected stock. Approval reserves usable stock. A claim changes ownership without deducting stock again.

```text
OPEN → CLAIMED
  └──→ CANCELLED (released)
```

When a reduction would put demand below reserved stock, the coordinator reviews the claimed quantity and all affected open pickups. Confirmation sends the current request version, new quantity and exact open pickup IDs. The server rechecks the snapshot. The AWS transaction updates the request, cancels those pickups only if still open, and credits their source hubs. A competing claim invalidates the review. If the new quantity is below the claimed total the coordinator must resolve it manually. A fresh allocation requires a separate approval. Inspection, rerouting and delivery tracking are deferred.

## AWS service choices

| Service | Job |
|---|---|
| API Gateway | Receives dashboard requests and, later, WhatsApp webhooks |
| AWS Lambda | Runs validation, allocation, reservation, claims, and message handling |
| Amazon DynamoDB | Stores stock, requests, plans, assignments, versions, and claim state |
| Amazon CloudWatch | Shows request logs and failures during the demo |
| Amazon Cognito | Later pilot only: coordinator sign-in |
| Amazon SQS | Later pilot only if outbound message retries are needed |
| AWS Secrets Manager | Later pilot only: protects WhatsApp API credentials |

Do not add services just to make the architecture look larger. The weekend proof is a working AWS-backed reservation and claim, not the future WhatsApp integration.

## Updated implementation phases

| Phase | Scope | Status |
|---|---|---|
| 1 | Local preview, simulated fixture, collection-point and shelter-request editing | Complete |
| 2 | AWS health/read path, SAM deployment, DynamoDB-backed records, React UI pointed at AWS | Verified in Mumbai |
| 3 | Deterministic priority-tier allocation, distance estimate, and shortfall explanation | Verified locally |
| 4 | Coordinator approval, transactional stock reservation, idempotency, and stale-plan checks | Verified locally and on AWS |
| 5 | Conditional volunteer claims, delivery status, and safe replanning after request changes | Claims and replanning verified locally and on AWS. Delivery states deferred |
| 6 | End-to-end demo, write-up, video, and submission | Pending |
| 7 | Real pilot: coordinator login, private WhatsApp volunteer flow, and field validation | Deferred until after the hackathon |
