"""Shared validation for a confirmed reduction of an allocated request."""


class ChangeConflict(ValueError):
    """The coordinator must review the current commitments before proceeding."""


def prepare_change(request, assignments, body):
    """Return the revised request and the exact open pickups to release."""
    if not isinstance(body, dict) or set(body) != {"quantity", "expectedVersion", "openAssignmentIds"}:
        raise ValueError("Provide quantity, expectedVersion and openAssignmentIds")
    quantity = body["quantity"]
    version = body["expectedVersion"]
    if any(type(value) is not int or value < 1 for value in (quantity, version)):
        raise ValueError("Quantity and expectedVersion must be positive integers")
    ids = body["openAssignmentIds"]
    if (
        not isinstance(ids, list)
        or any(not isinstance(i, str) or not i for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("Provide a list of unique open assignment IDs")
    if version != request["version"]:
        raise ChangeConflict("Request changed. Refresh and review the pickups again.")

    allocated = int(request.get("allocatedQuantity", 0))
    if quantity >= allocated:
        raise ValueError("Use the regular request edit when no release is needed")
    active = [
        row for row in assignments
        if row.get("shelterRequestId") == request["id"] and row["status"] != "CANCELLED"
    ]
    opened = [dict(row) for row in active if row["status"] == "OPEN"]
    if set(ids) != {row["id"] for row in opened} or sum(row["quantity"] for row in active) != allocated:
        raise ChangeConflict("Pickups changed. Refresh and review the pickups again.")
    protected = allocated - sum(int(row["quantity"]) for row in opened)
    if quantity < protected:
        raise ChangeConflict(f"{protected} blankets are already committed. Contact volunteers before reducing further.")
    status = "PENDING" if protected == 0 else "PARTIALLY_FULFILLED"
    return {
        **request,
        "quantity": quantity,
        "allocatedQuantity": protected,
        "version": version + 1,
        "status": "FULFILLED" if protected == quantity else status,
    }, opened
