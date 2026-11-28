# Gate policy

Load `gate.yaml` explicitly with `text2sql.gate.policy.load_policy(Path(...))`,
or pass its path to `text2sql.gate.validate`. A load failure is a typed rejection.
The gate has no fallback policy. `gate.schema.json` is generated from `GatePolicy`;
a test checks that it remains synchronized. Runtime validation adds reserved-schema
and normalization checks to the machine-readable schema.

All fields are required. Limits are positive strict integers: `max_limit` is at
most 100, `max_joins` at most 32, and `max_query_depth` at most 16. Committed defaults
are 100/8/8. Schema and function lists must be nonempty, normalized, and unique.
`pg_*`, `information_schema`, and the internal `catalog` schema are prohibited.
Only `business` is allowed by the committed policy.

Function blocks use lowercase exact names or one trailing `*` for a prefix family,
for example `set_config` and `lo_*`. There is no regex execution. Blocks apply to
unqualified function identity even when SQL qualifies the call. Reviewed parser
synonyms and PostgreSQL names are matched together. The code's reviewed built-in
surface is an independent restriction: removing a block does not grant permission
to call arbitrary functions or application-schema functions. Extending that
surface requires code review and regression tests, not just YAML changes.

Unknown fields, duplicate YAML keys, aliases/merges, nested structures, numeric
coercion, invalid patterns, and missing/malformed files reject. Keep this policy
free of credentials. See `docs/DESIGN.md` for scope, function, and limit semantics.
