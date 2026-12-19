# Phase 1: Local verification

**Status:** Local prototype built; smoke verification passed.  
**Data:** Simulated only.  
**AWS deployment:** Not done; AWS CLI/SAM/credentials are not configured in this environment.

## Start it

From the repository root:

```bash
python3 backend/local_server.py
```

Then open:

```
http://127.0.0.1:8000
```

The screen shows a **SIMULATED DATA** label, three collection points, five shelter requests, 230 blankets in stock, and 240 blankets requested. Those numbers describe only the sample fixture.

You can add a collection point or request, edit a request quantity, and reset the local demo data. Local edits are stored in `backend/.local/store.json`.

## Run the smoke flow

In a second terminal:

```bash
./backend/test-local.sh
```

The script checks the UI, local health route, sample counts, validation, create/update/readback operations, and reset behavior. It does not deploy or call AWS. **Observed result:** all 15 smoke assertions passed on 2026-12-19.

## AWS status

The SAM template is present, but it has not been built or deployed here. The old scaffold's AWS deployment instructions are not proof of a working cloud API. AWS verification is a later phase after the AWS CLI, SAM CLI, and a configured profile are available.

