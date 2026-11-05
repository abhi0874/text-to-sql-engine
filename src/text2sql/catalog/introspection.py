"""PostgreSQL 17 catalogs; no business-row access is needed."""

from typing import Any

import psycopg

from text2sql.catalog.models import Column, ForeignKey, PrimaryKey, Snapshot, Table


def introspect(
    conn: psycopg.Connection[Any], schemas: tuple[str, ...] = ("business",)
) -> Snapshot:
    if not schemas or any(
        s.startswith("pg_") or s in {"information_schema", "catalog", "public"}
        for s in schemas
    ):
        raise ValueError("Only explicit business schemas may be introspected")
    existing = {
        row[0]
        for row in conn.execute(
            "SELECT nspname FROM pg_namespace WHERE nspname=ANY(%s)", (list(schemas),)
        )
    }
    if existing != set(schemas):
        raise ValueError("An allowed business schema is missing")
    database_row = conn.execute("SELECT current_database()").fetchone()
    assert database_row is not None
    database = str(database_row[0])
    result = []
    rows = conn.execute(
        """
        SELECT c.oid, n.nspname, c.relname, obj_description(c.oid, 'pg_class')
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname = ANY(%s) AND c.relkind='r'
          AND NOT EXISTS (SELECT 1 FROM pg_depend d
            WHERE d.classid='pg_class'::regclass AND d.objid=c.oid AND d.deptype='e')
        ORDER BY n.nspname, c.relname
    """,
        (list(schemas),),
    ).fetchall()
    for oid, schema, name, comment in rows:
        columns = tuple(
            Column(
                name=r[0],
                type=r[1],
                nullable=r[2],
                default=r[3],
                position=r[4],
                comment=r[5],
            )
            for r in conn.execute(
                """
            SELECT a.attname, format_type(a.atttypid,a.atttypmod), NOT a.attnotnull,
                   pg_get_expr(d.adbin,d.adrelid), a.attnum,
                   col_description(a.attrelid,a.attnum)
            FROM pg_attribute a LEFT JOIN pg_attrdef d
              ON d.adrelid=a.attrelid AND d.adnum=a.attnum
            WHERE a.attrelid=%s AND a.attnum>0 AND NOT a.attisdropped
            ORDER BY a.attnum
        """,
                (oid,),
            )
        )
        pk = None
        fks = []
        for key in conn.execute(
            """
            SELECT con.conname, con.contype,
              ARRAY(SELECT a.attname FROM unnest(con.conkey) WITH ORDINALITY k(num,pos)
                JOIN pg_attribute a ON a.attrelid=con.conrelid AND a.attnum=k.num
                ORDER BY k.pos),
              rn.nspname, rc.relname,
              ARRAY(SELECT a.attname FROM unnest(con.confkey) WITH ORDINALITY k(num,pos)
                JOIN pg_attribute a ON a.attrelid=con.confrelid AND a.attnum=k.num
                ORDER BY k.pos)
            FROM pg_constraint con LEFT JOIN pg_class rc ON rc.oid=con.confrelid
            LEFT JOIN pg_namespace rn ON rn.oid=rc.relnamespace
            WHERE con.conrelid=%s AND con.contype IN ('p','f') ORDER BY con.conname
        """,
            (oid,),
        ):
            if key[1] == "p":
                pk = PrimaryKey(name=key[0], columns=tuple(key[2]))
            else:
                fks.append(
                    ForeignKey(
                        name=key[0],
                        source_schema=schema,
                        source_table=name,
                        columns=tuple(key[2]),
                        target_schema=key[3],
                        target_table=key[4],
                        target_columns=tuple(key[5]),
                    )
                )
        result.append(
            Table(
                schema_name=schema,
                name=name,
                comment=comment,
                columns=columns,
                primary_key=pk,
                foreign_keys=tuple(fks),
            )
        )
    return Snapshot(database=database, tables=tuple(result))
