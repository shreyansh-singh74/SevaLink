"""Adapter for a coordinator's isolated drive. Never infer demand from capacity."""

from allocation_engine import propose_allocation


def plan(state):
    confirmed = [
        dict(row, status="PENDING")
        for row in state["requests"]
        if row.get("confirmed") is True
        and not row.get("cancelled")
        and str(row.get("status", "")).upper() not in {"CANCELLED", "CANCELED"}
        and row.get("quantity", 0) > row.get("allocatedQuantity", 0)
    ]
    proposal = propose_allocation(state["points"], confirmed)
    return [
        {field: job[field] for field in ("collectionPointId", "shelterRequestId", "quantity")}
        for job in proposal["assignments"]
    ]
