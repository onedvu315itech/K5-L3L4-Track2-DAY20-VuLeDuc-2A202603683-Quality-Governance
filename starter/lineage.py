from collections import defaultdict, deque

from lib.clock import parse_utc
from lib.runevent import column_lineage_facet, dataset, to_wire
from lib.types import ColumnEdge, ColumnRef, DatasetRef, ImpactResult, RunContext


def reachable(origin: ColumnRef, edges: set[ColumnEdge]) -> dict[ColumnRef, list[ColumnRef]]:
    """Cấp sẵn: duyệt theo chiều rộng, trả {cột tới được: đường đi từ origin}, kể cả origin."""
    neighbors = defaultdict(list)
    for edge in sorted(edges):
        neighbors[edge.source].append(edge.target)
    visited = {origin: [origin]}
    queue = deque([origin])
    while queue:
        node = queue.popleft()
        for child in neighbors[node]:
            if child not in visited:
                visited[child] = visited[node] + [child]
                queue.append(child)
    return visited


def build_run_event(context: RunContext, event_type: str, inputs: list[DatasetRef],
                    outputs: list[DatasetRef], column_edges: list[ColumnEdge]) -> dict:
    """Nhận ngữ cảnh run, loại sự kiện, danh sách dataset vào, ra và cạnh cấp cột.
    Trả đối tượng RunEvent hợp lệ theo schema OpenLineage kèm facet thích hợp.
    FAIL và START không công bố output thành công. Dataset thiếu version bỏ qua facet version.
    Một job thành công có 2 sự kiện chung runId, START và COMPLETE, với input có thể mang delta:14.
    Helper: dataset(ref) hoặc dataset(ref, column_lineage_facet(ref, column_edges)) và
    to_wire(context, event_type, inputs, outputs). dataset tự thêm facet version khi ref.version có giá trị.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    if event_type not in {"START", "COMPLETE", "FAIL"}:
        raise ValueError("Loại sự kiện lineage chưa được hỗ trợ")
    sources = [dataset(ref, column_lineage_facet(ref, column_edges)) for ref in sorted(inputs)]
    if event_type == "COMPLETE":
        targets = [dataset(ref, column_lineage_facet(ref, column_edges)) for ref in sorted(outputs)]
    else:
        targets = []

    return to_wire(context, event_type, sources, targets)


def trace_impact(events: list[dict], origin: ColumnRef, run_ids: set[str],
                 expected_edges: set[ColumnEdge]) -> ImpactResult:
    """Nhận RunEvent, cột gốc, tập runId của lô và tập cạnh kỳ vọng.
    Trả ImpactResult(coverage, observed_edges, impacts, paths):
    coverage là chuỗi "n/m"; observed_edges là danh sách ColumnEdge không trùng, đã sắp xếp;
    impacts là {"serving.orders_agent/order_status": "CONFIRMED_IMPACT" hoặc "POSSIBLE_IMPACT"},
    khóa dạng "<dataset>/<field>", không gồm origin; paths cùng khóa, giá trị là list[ColumnRef].
    Hàm reachable ở trên đã cấp phần duyệt đồ thị.
    Bỏ run thiếu terminal thành công. Đồ thị có thể lặp cạnh hoặc có chu trình.
    Quan sát 2 trong 3 cạnh kỳ vọng cho độ phủ 2/3. Đường phụ thuộc cạnh thiếu chỉ có thể là POSSIBLE_IMPACT.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    by_run = defaultdict(list)
    for ev in events:
        rid = ev["run"]["runId"]
        if rid in run_ids:
            by_run[rid].append(ev)

    seen_edges = set()
    for rid, ev_list in by_run.items():
        ordered = sorted(ev_list, key=lambda x: parse_utc(x["eventTime"]))
        if len(ordered) != 2:
            continue
        first, second = ordered
        same_job = (first["job"]["namespace"], first["job"]["name"]) == (
            second["job"]["namespace"], second["job"]["name"]
        )
        if [first["eventType"], second["eventType"]] != ["START", "COMPLETE"] or not same_job:
            continue

        for out_ds in second.get("outputs", []):
            fields_map = out_ds.get("facets", {}).get("columnLineage", {}).get("fields", {})
            for out_field, spec in fields_map.items():
                dst = ColumnRef(out_ds["namespace"], out_ds["name"], out_field)
                for src_info in spec.get("inputFields", []):
                    src = ColumnRef(src_info["namespace"], src_info["name"], src_info["field"])
                    seen_edges.add(ColumnEdge(src, dst))

    cov_str = f"{len(seen_edges & expected_edges)}/{len(expected_edges)}"
    obs_paths = reachable(origin, seen_edges)
    all_paths = reachable(origin, seen_edges | expected_edges)

    impact_map = {}
    path_map = {}
    for node in sorted(all_paths):
        if node == origin:
            continue
        label = f"{node.name}/{node.field}"
        if node in obs_paths:
            impact_map[label] = "CONFIRMED_IMPACT"
            path_map[label] = obs_paths[node]
        else:
            impact_map[label] = "POSSIBLE_IMPACT"
            path_map[label] = all_paths[node]

    return ImpactResult(
        coverage=cov_str,
        observed_edges=sorted(seen_edges),
        impacts=impact_map,
        paths=path_map,
    )
