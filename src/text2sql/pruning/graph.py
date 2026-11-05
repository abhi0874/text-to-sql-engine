"""Bounded incremental BFS connection forest with stable edge tie-breaking."""

from collections import deque

from text2sql.catalog.models import ForeignKey, Snapshot, canonical
from text2sql.pruning.models import Expansion, JoinPath, PruningError, PruningSettings


def endpoints(edge: ForeignKey) -> tuple[str, str]:
    return (
        canonical([edge.source_schema, edge.source_table]),
        canonical([edge.target_schema, edge.target_table]),
    )


def edge_key(edge: ForeignKey) -> str:
    return canonical(edge.model_dump(mode="json"))


def graph(snapshot: Snapshot) -> dict[str, list[tuple[str, ForeignKey]]]:
    adjacency: dict[str, list[tuple[str, ForeignKey]]] = {
        canonical([t.schema_name, t.name]): [] for t in snapshot.tables
    }
    for table in snapshot.tables:
        for edge in table.foreign_keys:
            source, target = endpoints(edge)
            if source in adjacency and target in adjacency:
                adjacency[source].append((target, edge))
                adjacency[target].append((source, edge))
    return {
        key: sorted(neighbors, key=lambda item: (item[0], edge_key(item[1])))
        for key, neighbors in adjacency.items()
    }


def shortest_path(
    adjacency: dict[str, list[tuple[str, ForeignKey]]],
    start: str,
    targets: set[str],
    max_hops: int,
) -> JoinPath | None:
    queue = deque([JoinPath(tables=(start,), edges=())])
    visited = {start}
    while queue:
        path = queue.popleft()
        node = path.tables[-1]
        if node in targets:
            return path
        if len(path.edges) == max_hops:
            continue
        for neighbor, edge in adjacency[node]:
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(
                    JoinPath(tables=(*path.tables, neighbor), edges=(*path.edges, edge))
                )
    return None


def expand(
    snapshot: Snapshot, semantic_ids: tuple[str, ...], settings: PruningSettings
) -> Expansion:
    adjacency = graph(snapshot)
    if not semantic_ids or len(set(semantic_ids)) != len(semantic_ids):
        raise PruningError("Semantic candidates must be nonempty and unique.")
    if len(semantic_ids) > settings.max_expanded_tables or any(
        k not in adjacency for k in semantic_ids
    ):
        raise PruningError("Semantic candidates exceed the schema or table budget.")
    reserved = set(semantic_ids)
    selected = {semantic_ids[0]}
    paths = []
    edges: dict[str, ForeignKey] = {}
    failures = []
    for target in semantic_ids[1:]:
        if target in selected:
            continue
        path = shortest_path(adjacency, target, selected, settings.max_join_hops)
        if (
            path is None
            or len(reserved | selected | set(path.tables))
            > settings.max_expanded_tables
        ):
            failures.append(target)
            selected.add(target)
            continue
        selected.update(path.tables)
        paths.append(path)
        edges.update({edge_key(e): e for e in path.edges})
    # Components describe only selected edges, never an invented relationship.
    neighbors: dict[str, set[str]] = {node: set() for node in selected}
    for edge in edges.values():
        a, b = endpoints(edge)
        neighbors[a].add(b)
        neighbors[b].add(a)
    remaining = set(selected)
    components = []
    while remaining:
        pending = [min(remaining)]
        component: set[str] = set()
        while pending:
            node = pending.pop()
            if node not in component:
                component.add(node)
                pending.extend(sorted(neighbors[node] - component))
        remaining -= component
        components.append(tuple(sorted(component)))
    return Expansion(
        table_ids=tuple(sorted(selected)),
        bridge_ids=tuple(sorted(selected - reserved)),
        paths=tuple(paths),
        edges=tuple(edges[k] for k in sorted(edges)),
        components=tuple(components),
        unconnected_semantic_ids=tuple(failures),
    )
