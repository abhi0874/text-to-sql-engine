"""Explicit PostgreSQL namespaces over an immutable Step 2 snapshot.

No optimizer rewrites, database lookup, search_path inference, or embedding access.
"""

from dataclasses import dataclass, field, replace

from sqlglot import exp

from text2sql.catalog.models import Snapshot, Table
from text2sql.gate.joins import constrained
from text2sql.gate.models import Code, Rejected
from text2sql.gate.parser import QUERY
from text2sql.gate.policy import GatePolicy


@dataclass(frozen=True)
class Output:
    name: str | None
    lineage: frozenset[str] = frozenset()
    owners: frozenset[str] = frozenset()


@dataclass
class Relation:
    columns: list[Output]
    schema: str | None = None


@dataclass
class Namespace:
    relations: dict[str, Relation] = field(default_factory=dict)
    columns: list[Output] = field(default_factory=list)
    outer: "Namespace | None" = None

    def column(self, node: exp.Column) -> Output:
        if node.args.get("catalog"):
            raise Rejected(Code.SCOPE)
        if node.table:
            if node.table in self.relations:
                relation = self.relations[node.table]
                if node.db and node.db != relation.schema:
                    raise Rejected(Code.SCOPE)
                matches = [c for c in relation.columns if c.name == node.name]
                return unique(matches)
        else:
            matches = [c for c in self.columns if c.name == node.name]
            if matches:
                return unique(matches)
        if self.outer:
            return self.outer.column(node)
        raise Rejected(Code.SCOPE if node.table else Code.COLUMN)


def unique(matches: list[Output]) -> Output:
    if len(matches) > 1:
        raise Rejected(Code.AMBIGUOUS)
    if not matches:
        raise Rejected(Code.COLUMN)
    return matches[0]


def rename(outputs: list[Output], alias: exp.Expr | None) -> list[Output]:
    names = (alias.args.get("columns") or []) if alias else []
    if len(names) > len(outputs) or len({n.name for n in names}) != len(names):
        raise Rejected(Code.SCOPE)
    return [
        replace(c, name=names[i].name) if i < len(names) else c
        for i, c in enumerate(outputs)
    ]


class Resolver:
    def __init__(self, snapshot: Snapshot, policy: GatePolicy) -> None:
        self.policy = policy
        self.tables: dict[tuple[str, str], Table] = {}
        for table in snapshot.tables:
            key = (table.schema_name, table.name)
            if key in self.tables or len({c.name for c in table.columns}) != len(
                table.columns
            ):
                raise Rejected(Code.SCOPE)
            self.tables[key] = table
        self.referenced_tables: set[str] = set()
        self.referenced_columns: set[str] = set()
        self.bindings: dict[int, frozenset[str]] = {}

    def base(self, node: exp.Table) -> list[Output]:
        if node.catalog or (node.db and node.db not in self.policy.allowed_schemas):
            raise Rejected(Code.SCHEMA)
        matches = [
            t
            for (schema, name), t in self.tables.items()
            if name == node.name
            and schema in self.policy.allowed_schemas
            and (not node.db or node.db == schema)
        ]
        if len(matches) > 1:
            raise Rejected(Code.SCOPE)
        if not matches:
            raise Rejected(Code.TABLE)
        table = matches[0]
        # Pin base relations in the returned AST, independent of execution search_path.
        node.set("db", exp.Identifier(this=table.schema_name, quoted=True))
        label = f"{table.schema_name}.{table.name}"
        self.referenced_tables.add(label)
        return [Output(c.name, frozenset({f"{label}.{c.name}"})) for c in table.columns]

    def source(
        self, node: exp.Expr, ctes: dict[str, list[Output]]
    ) -> tuple[str, Relation]:
        alias = node.args.get("alias")
        schema = None
        if isinstance(node, exp.Table) and isinstance(node.this, exp.Identifier):
            if not node.db and not node.catalog and node.name in ctes:
                outputs = ctes[node.name]
            else:
                outputs = self.base(node)
                if not alias:
                    schema = node.db
            name = node.alias_or_name
        elif isinstance(node, exp.Subquery) and isinstance(node.this, QUERY):
            if any(v for k, v in node.args.items() if k not in {"this", "alias"}):
                raise Rejected(Code.SOURCE)
            outputs = self.query(node.this, ctes, None)
            name = node.alias
        else:
            raise Rejected(Code.SOURCE)
        if not name:
            raise Rejected(Code.SCOPE)
        outputs = rename(outputs, alias)
        if any(c.name is None for c in outputs):
            raise Rejected(Code.SCOPE)
        return name, Relation(
            [replace(c, owners=frozenset({name})) for c in outputs], schema
        )

    def query(
        self,
        tree: exp.Expr,
        inherited: dict[str, list[Output]] | None = None,
        outer: Namespace | None = None,
    ) -> list[Output]:
        if not isinstance(tree, QUERY):
            raise Rejected(Code.UNSUPPORTED)
        ctes = dict(inherited or {})
        with_clause = tree.args.get("with_")
        names: set[str] = set()
        if with_clause:
            for cte in with_clause.expressions:
                name = cte.alias
                if not name or name in names:
                    raise Rejected(Code.SCOPE)
                names.add(name)
                # No recursive/forward lookup; each body sees only preceding CTEs.
                ctes[name] = rename(
                    self.query(cte.this, ctes, None), cte.args.get("alias")
                )
        if isinstance(tree, exp.SetOperation):
            left = self.query(tree.this, ctes, outer)
            right = self.query(tree.expression, ctes, outer)
            if len(left) != len(right):
                raise Rejected(Code.SCOPE)
            outputs = [
                replace(a, lineage=a.lineage | b.lineage)
                for a, b in zip(left, right, strict=True)
            ]
            order = tree.args.get("order")
            if order:
                for item in order.expressions:
                    self.output_reference(item.this, outputs, Namespace(), ctes, "set")
            return outputs
        env = Namespace(outer=outer)
        from_clause = tree.args.get("from_")
        if from_clause:
            name, relation = self.source(from_clause.this, ctes)
            env.relations[name] = relation
            env.columns.extend(relation.columns)
        for join in tree.args.get("joins", []):
            prior = frozenset(env.relations)
            name, relation = self.source(join.this, ctes)
            if name in env.relations:
                raise Rejected(Code.SCOPE)
            if join.args.get("method") or join.args.get("kind") not in (
                None,
                "",
                "INNER",
                "OUTER",
            ):
                raise Rejected(Code.CARTESIAN)
            if join.args.get("side") not in (None, "", "LEFT", "RIGHT", "FULL"):
                raise Rejected(Code.UNSUPPORTED)
            if any(
                v
                for k, v in join.args.items()
                if k not in {"this", "on", "using", "side", "kind", "method"}
            ):
                raise Rejected(Code.UNSUPPORTED)
            env.relations[name] = relation
            using = join.args.get("using")
            on = join.args.get("on")
            if using and not on and prior:
                merged = []
                used: set[str] = set()
                for identifier in using:
                    key = identifier.name
                    if key in used:
                        raise Rejected(Code.SCOPE)
                    used.add(key)
                    a = unique([c for c in env.columns if c.name == key])
                    b = unique([c for c in relation.columns if c.name == key])
                    if not a.lineage or not b.lineage:
                        raise Rejected(Code.CARTESIAN)
                    merged.append(
                        Output(key, a.lineage | b.lineage, a.owners | b.owners)
                    )
                    self.referenced_columns.update(a.lineage | b.lineage)
                env.columns = merged + [
                    c for c in env.columns + relation.columns if c.name not in used
                ]
            else:
                env.columns.extend(relation.columns)
                if not on or using or not prior:
                    raise Rejected(Code.CARTESIAN)
                self.expression(on, env, ctes)
                if not constrained(on, prior, name, self.bindings):
                    raise Rejected(Code.CARTESIAN)
        outputs = []
        for projection in tree.expressions:
            value = projection.this if isinstance(projection, exp.Alias) else projection
            if isinstance(value, exp.Star) or (
                isinstance(value, exp.Column) and value.is_star
            ):
                if isinstance(projection, exp.Alias):
                    raise Rejected(Code.UNSUPPORTED)
                columns = self.star(value, env)
                outputs.extend(columns)
                for c in columns:
                    self.referenced_columns.update(c.lineage)
            else:
                lineage = self.expression(value, env, ctes)
                name = projection.alias or (
                    value.name if isinstance(value, exp.Column) else None
                )
                outputs.append(Output(name, lineage))
        for key in ("where", "having"):
            node = tree.args.get(key)
            if node:
                self.expression(node, env, ctes)
        distinct = tree.args.get("distinct")
        if distinct and distinct.args.get("on"):
            # DISTINCT ON has PostgreSQL-specific ordering constraints: unsupported.
            raise Rejected(Code.UNSUPPORTED)
        for key in ("group", "order"):
            clause = tree.args.get(key)
            if clause:
                for item in clause.expressions:
                    value = item.this if isinstance(item, exp.Ordered) else item
                    self.output_reference(value, outputs, env, ctes, key)
        if tree.args.get("windows"):
            raise Rejected(Code.UNSUPPORTED)
        return outputs

    def star(self, node: exp.Expr, env: Namespace) -> list[Output]:
        if isinstance(node, exp.Column):
            if node.args.get("catalog") or node.table not in env.relations:
                raise Rejected(Code.SCOPE)
            relation = env.relations[node.table]
            if node.db and node.db != relation.schema:
                raise Rejected(Code.SCOPE)
            return relation.columns
        if not env.columns:
            raise Rejected(Code.SCOPE)
        return env.columns

    def output_reference(
        self,
        value: exp.Expr,
        outputs: list[Output],
        env: Namespace,
        ctes: dict[str, list[Output]],
        context: str,
    ) -> None:
        if isinstance(value, exp.Literal) and not value.is_string:
            if not value.this.isdecimal() or not 1 <= int(value.this) <= len(outputs):
                raise Rejected(Code.SCOPE)
            return
        if isinstance(value, exp.Column) and not value.table:
            matches = [c for c in outputs if c.name == value.name]
            inputs = [c for c in env.columns if c.name == value.name]
            # PG ORDER BY favors output names; GROUP BY favors input names.
            if context != "group" or not inputs:
                if matches:
                    unique(matches)
                    return
        if context == "set":
            raise Rejected(Code.SCOPE)
        self.expression(value, env, ctes)

    def expression(
        self,
        node: exp.Expr,
        env: Namespace,
        ctes: dict[str, list[Output]],
    ) -> frozenset[str]:
        if isinstance(node, exp.Column):
            if node.is_star:
                raise Rejected(Code.UNSUPPORTED)
            output = env.column(node)
            self.bindings[id(node)] = output.owners if output.lineage else frozenset()
            self.referenced_columns.update(output.lineage)
            return output.lineage
        if isinstance(node, exp.Subquery) or isinstance(node, QUERY):
            if isinstance(node, exp.Subquery) and any(
                v for k, v in node.args.items() if k != "this"
            ):
                raise Rejected(Code.UNSUPPORTED)
            query = node.this if isinstance(node, exp.Subquery) else node
            outputs = self.query(query, ctes, env)
            if not isinstance(node.parent, exp.Exists) and len(outputs) != 1:
                raise Rejected(Code.SCOPE)
            return frozenset().union(*(c.lineage for c in outputs))
        if isinstance(node, exp.Star):
            if not isinstance(node.parent, exp.Count):
                raise Rejected(Code.UNSUPPORTED)
            return frozenset()
        if isinstance(node, exp.Window) and (
            node.args.get("alias") or isinstance(node.this, exp.Identifier)
        ):
            raise Rejected(Code.UNSUPPORTED)
        return frozenset().union(
            *(self.expression(c, env, ctes) for c in node.iter_expressions())
        )
