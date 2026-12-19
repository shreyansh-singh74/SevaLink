# Blanket Run

**Demand-aware winter blanket distribution.** A volunteer coordinator sees simulated usable stock beside shelter requests, proposes where it should go, and later confirms dispatches safely.

Phase 1 is a local dashboard and API. All starter names, quantities, priorities, and map points are simulated; there is no NGO or government integration yet.

## Run

```bash
python3 backend/local_server.py
```

Open http://127.0.0.1:8000.

To run the local verification flow:

```bash
./backend/test-local.sh
```

## Project plan

The active phased plan is in `.planning/2026-12-19-blanket-run-phase-1/`. Phase 1 is the visible local preview. Later phases add a deterministic allocation engine, safe AWS reservation, deployment, and the short demo.

AWS deployment is not yet verified. See [backend/README.md](backend/README.md) for the current status and next steps.
