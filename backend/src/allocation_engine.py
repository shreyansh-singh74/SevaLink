"""Deterministic priority-aware allocation for the Blanket Run demo.

The engine first maximizes quantities for CRITICAL requests, then HIGH, then
MEDIUM. Within each tier it minimizes approximate blanket-kilometres: allocated
blankets multiplied by the straight-line distance from a collection point to a
shelter request. It uses a small, dependency-free min-cost max-flow solver.

All distances and fixture records are estimates/simulated. This is an
allocation proposal only; it does not reserve stock or dispatch volunteers.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation


PRIORITY_ORDER = ("CRITICAL", "HIGH", "MEDIUM")
_PRIORITY_RANK = {priority: rank for rank, priority in enumerate(PRIORITY_ORDER)}
_EARTH_RADIUS_KM = 6371.0088
_COST_SCALE = 1_000_000


class _Edge:
    __slots__ = ("to", "reverse_index", "capacity", "cost", "initial_capacity")

    def __init__(self, to, reverse_index, capacity, cost):
        self.to = to
        self.reverse_index = reverse_index
        self.capacity = capacity
        self.cost = cost
        self.initial_capacity = capacity


def _add_edge(graph, start, end, capacity, cost):
    forward = _Edge(end, len(graph[end]), capacity, cost)
    reverse = _Edge(start, len(graph[start]), 0, -cost)
    graph[start].append(forward)
    graph[end].append(reverse)
    return forward


def _min_cost_max_flow(graph, source, sink):
    """Return a maximum flow with minimum cost using residual Bellman-Ford.

    Successive shortest augmenting paths are suitable here: the demo graph is
    small, capacities are integer blanket counts, and reverse edges allow an
    earlier allocation to be rearranged when a cheaper global plan is found.
    """
    vertex_count = len(graph)
    total_flow = 0
    total_cost = 0

    while True:
        distances = [None] * vertex_count
        previous = [None] * vertex_count
        distances[source] = 0

        # Bellman-Ford handles negative-cost reverse edges in the residual graph.
        for _ in range(vertex_count - 1):
            changed = False
            for node in range(vertex_count):
                base_cost = distances[node]
                if base_cost is None:
                    continue
                for edge_index, edge in enumerate(graph[node]):
                    if edge.capacity <= 0:
                        continue
                    candidate = base_cost + edge.cost
                    current = distances[edge.to]
                    if current is None or candidate < current:
                        distances[edge.to] = candidate
                        previous[edge.to] = (node, edge_index)
                        changed = True
            if not changed:
                break

        if previous[sink] is None:
            break

        amount = None
        node = sink
        while node != source:
            parent, edge_index = previous[node]
            edge = graph[parent][edge_index]
            amount = edge.capacity if amount is None else min(amount, edge.capacity)
            node = parent

        node = sink
        path_cost = 0
        while node != source:
            parent, edge_index = previous[node]
            edge = graph[parent][edge_index]
            path_cost += edge.cost
            edge.capacity -= amount
            graph[node][edge.reverse_index].capacity += amount
            node = parent

        total_flow += amount
        total_cost += amount * path_cost

    return total_flow, total_cost


def _integer(value, field, minimum=0):
    if isinstance(value, bool):
        raise ValueError(f"'{field}' must be a whole number")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"'{field}' must be a whole number") from error
    if not number.is_finite() or number != number.to_integral_value() or number < minimum:
        raise ValueError(f"'{field}' must be a whole number of at least {minimum}")
    return int(number)


def _coordinate(record, key, low, high):
    value = record.get(key, 0)
    if isinstance(value, bool):
        raise ValueError(f"'{key}' must be a valid coordinate")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"'{key}' must be a valid coordinate") from error
    if not math.isfinite(number) or number < low or number > high:
        raise ValueError(f"'{key}' must be between {low} and {high}")
    return number


def _coordinates(record):
    return (
        _coordinate(record, "latitude", -90, 90),
        _coordinate(record, "longitude", -180, 180),
    )


def _haversine_km(left, right):
    lat1, lon1 = map(math.radians, left)
    lat2, lon2 = map(math.radians, right)
    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1
    hav = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * _EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(hav)))


def _record_id(record, prefix):
    value = record.get("id")
    return str(value) if value not in (None, "") else f"{prefix}-unknown"


def _version_map(records, prefix):
    versions = {}
    for record in records:
        record_id = _record_id(record, prefix)
        versions[record_id] = _integer(record.get("version", 1), "version", minimum=1)
    return versions


def _relax(points, requests, remaining_stock, excluded):
    """Maximize flow and minimize distance for one priority tier."""
    if not points or not requests:
        return {}

    points = sorted(points, key=lambda item: item["id"])
    requests = sorted(requests, key=lambda item: item["id"])
    source = 0
    first_point = 1
    first_request = first_point + len(points)
    sink = first_request + len(requests)
    graph = [[] for _ in range(sink + 1)]

    for index, point in enumerate(points):
        _add_edge(graph, source, first_point + index, remaining_stock[point["id"]], 0)
    for index, request in enumerate(requests):
        _add_edge(graph, first_request + index, sink, request["remaining"], 0)

    pair_edges = {}
    for point_index, point in enumerate(points):
        for request_index, request in enumerate(requests):
            if (point["id"], request["id"]) in excluded:
                continue
            distance_km = _haversine_km(point["coordinates"], request["coordinates"])
            distance_cost = int(round(distance_km * _COST_SCALE))
            edge = _add_edge(
                graph,
                first_point + point_index,
                first_request + request_index,
                min(remaining_stock[point["id"]], request["remaining"]),
                distance_cost,
            )
            pair_edges[(point["id"], request["id"])] = (edge, distance_km)

    _min_cost_max_flow(graph, source, sink)
    return {
        pair: (edge.initial_capacity - edge.capacity, distance_km)
        for pair, (edge, distance_km) in pair_edges.items()
        if edge.initial_capacity > edge.capacity
    }


def _window_open(value, now):
    if not value:
        return True
    try:
        deadline = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return deadline.tzinfo is not None and deadline > now
    except (AttributeError, TypeError, ValueError):
        return False


def _score(flow):
    return (sum(q for q, _ in flow.values()),
            -sum(q * round(km * _COST_SCALE) for q, km in flow.values()))


def _solve_tier(points, requests, remaining_stock):
    """Branch on invalid flows: a trip carries zero or at least its minimum.

    The unrestricted flow bounds any solution in the branch. Enforcing a
    trip means reserving its minimum on both ends before solving again.
    Cap the number of solves deterministically to keep approval reproducible
    and bounded on highly constrained drives. Retain only feasible trips.
    """
    requests = [row for row in requests if row["windowOpen"] and row["remaining"] > 0]
    minimum = {r["id"]: r["minimumLoad"] for r in requests}
    excluded = {(p["id"], r["id"]) for p in points for r in requests
                if min(remaining_stock[p["id"]], r["remaining"]) < r["minimumLoad"]}
    pending = [(remaining_stock, requests, excluded, {})]
    best, best_score = {}, (0, 0)
    budget = min(128, max(4, 20000 // max(1, len(points) * len(requests))))
    for _ in range(budget):
        if not pending:
            break
        stock, targets, forbidden, fixed = pending.pop()
        flow = _relax(points, targets, stock, forbidden)
        for pair, (amount, km) in fixed.items():
            flow[pair] = (amount + flow.get(pair, (0, km))[0], km)
        if _score(flow) <= best_score:
            continue
        feasible = {pair: trip for pair, trip in flow.items() if trip[0] >= minimum[pair[1]]}
        score = _score(feasible)
        if score > best_score:
            best, best_score = feasible, score
        invalid = next((pair for pair in flow if pair not in feasible), None)
        if invalid is None:
            continue
        point_id, request_id = invalid
        amount = minimum[request_id]
        if stock[point_id] >= amount and any(
            r["id"] == request_id and r["remaining"] >= amount for r in targets
        ):
            reduced = [dict(r, remaining=r["remaining"] - amount) if r["id"] == request_id
                       else r for r in targets]
            pending.append(({**stock, point_id: stock[point_id] - amount}, reduced,
                            forbidden, {**fixed, invalid: (amount, flow[invalid][1])}))
        pending.append((stock, targets, forbidden | {invalid}, fixed))
    return best


def propose_allocation(points, requests):
    """Build a deterministic, auditable proposal from point and request rows.

    Collection points may use `usableInventory`; if that field is absent, the
    legacy `inventory` field is treated as already inspected usable stock.
    Requests without a status are treated as pending for the Phase 1 schema.
    Existing approved quantities reduce the need for the new proposal.
    """
    point_rows = []
    for source in points:
        row = dict(source)
        row["id"] = _record_id(row, "cp")
        row["usable"] = _integer(
            row.get("usableInventory", row.get("inventory", 0)),
            "usableInventory",
        )
        row["coordinates"] = _coordinates(row)
        point_rows.append(row)

    now = datetime.now(timezone.utc)
    request_rows = []
    for source in requests:
        row = dict(source)
        status = str(row.get("status", "PENDING")).upper()
        if status not in {"PENDING", "PARTIALLY_FULFILLED"}:
            continue
        row["id"] = _record_id(row, "sh")
        row["quantity"] = _integer(row.get("quantity", 0), "quantity")
        row["allocatedQuantity"] = _integer(
            row.get("allocatedQuantity", 0), "allocatedQuantity"
        )
        if row["allocatedQuantity"] > row["quantity"]:
            raise ValueError("'allocatedQuantity' cannot exceed 'quantity'")
        priority = str(row.get("priority", "MEDIUM")).upper()
        if priority not in _PRIORITY_RANK:
            raise ValueError("'priority' must be CRITICAL, HIGH, or MEDIUM")
        row["priority"] = priority
        row["proposalNeed"] = row["quantity"] - row["allocatedQuantity"]
        row["remaining"] = row["proposalNeed"]
        row["minimumLoad"] = _integer(row.get("minimumLoad", 1), "minimumLoad", minimum=1)
        row["windowOpen"] = _window_open(row.get("receivingUntil"), now)
        row["coordinates"] = _coordinates(row)
        request_rows.append(row)

    # Stable ordering makes identical input snapshots produce identical output.
    point_rows.sort(key=lambda item: item["id"])
    request_rows.sort(key=lambda item: (_PRIORITY_RANK[item["priority"]], item["id"]))
    remaining_stock = {point["id"]: point["usable"] for point in point_rows}
    initial_stock = sum(remaining_stock.values())
    total_requested = sum(request["proposalNeed"] for request in request_rows)
    per_pair = {}

    for priority in PRIORITY_ORDER:
        tier_requests = [request for request in request_rows if request["priority"] == priority]
        flow = _solve_tier(point_rows, tier_requests, remaining_stock)
        request_by_id = {request["id"]: request for request in tier_requests}
        for (point_id, request_id), (quantity, distance_km) in flow.items():
            per_pair[(point_id, request_id)] = (quantity, distance_km)
            remaining_stock[point_id] -= quantity
            request_by_id[request_id]["remaining"] -= quantity

    assignments = []
    by_priority = {
        priority: {"requested": 0, "allocated": 0, "unfilled": 0}
        for priority in PRIORITY_ORDER
    }
    allocated_total = 0
    blanket_km = 0.0
    point_by_id = {point["id"]: point for point in point_rows}
    request_by_id = {request["id"]: request for request in request_rows}

    for request in request_rows:
        totals = by_priority[request["priority"]]
        totals["requested"] += request["proposalNeed"]
        totals["unfilled"] += request["remaining"]
        totals["allocated"] += request["proposalNeed"] - request["remaining"]

    for (point_id, request_id), (quantity, distance_km) in per_pair.items():
        point = point_by_id[point_id]
        request = request_by_id[request_id]
        distance_display = round(distance_km, 2)
        assignments.append({
            "id": f"assignment-{point_id}-{request_id}",
            "collectionPointId": point_id,
            "collectionPointName": str(point.get("name") or point_id),
            "shelterRequestId": request_id,
            "shelterName": str(request.get("name") or request_id),
            "quantity": quantity,
            "priority": request["priority"],
            "distanceKm": distance_display,
            "reason": (
                f"{request['priority'].title()} request; selected in the distance-aware "
                f"plan for this priority tier, about {distance_display:.2f} km straight-line."
            ),
            "status": "PROPOSED",
        })
        blanket_km += quantity * distance_km
        allocated_total += quantity

    assignments.sort(key=lambda item: (
        _PRIORITY_RANK[item["priority"]],
        item["shelterName"].casefold(),
        item["collectionPointName"].casefold(),
        item["id"],
    ))

    unfilled_requests = []
    for request in request_rows:
        if request["remaining"] <= 0:
            continue
        unfilled_requests.append({
            "shelterRequestId": request["id"],
            "shelterName": str(request.get("name") or request["id"]),
            "priority": request["priority"],
            "quantity": request["remaining"],
            **({"reason": "Receiving window closed or invalid"} if not request["windowOpen"]
               else {"reason": "Check stock and minimum load"} if request["minimumLoad"] > 1
               else {}),
        })

    unfilled_requests.sort(key=lambda item: (
        _PRIORITY_RANK[item["priority"]], item["shelterName"].casefold(), item["shelterRequestId"]
    ))

    return {
        "algorithm": "priority-tier min-cost max-flow; cost = blanket quantity × straight-line km",
        "dataOrigin": "SIMULATED",
        "inputs": {
            "usableStock": initial_stock,
            "requested": total_requested,
            "allocated": allocated_total,
            "unfilled": total_requested - allocated_total,
        },
        "summary": {
            # This is a quantity-weighted estimate, not a vehicle route length.
            "approxDistanceKm": round(blanket_km, 2),
            "byPriority": by_priority,
        },
        "assignments": assignments,
        "unfilledRequests": unfilled_requests,
        "inputVersions": {
            "collectionPoints": _version_map(point_rows, "cp"),
            "shelterRequests": _version_map(request_rows, "sh"),
        },
    }
