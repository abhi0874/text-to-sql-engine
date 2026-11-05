import json
import math
import subprocess
import sys
from types import ModuleType
from unittest.mock import Mock

import numpy as np
import pytest
from pydantic import ValidationError

from text2sql.catalog.descriptions import CatalogError, Describer, FixtureClient
from text2sql.catalog.embeddings import (
    CatalogSettings,
    FakeEmbedder,
    SentenceEmbedder,
    load_encoder,
    make_embedder,
    validate_vectors,
)
from text2sql.catalog.models import (
    Column,
    ForeignKey,
    PrimaryKey,
    Snapshot,
    Table,
    diff,
    objects,
)


def sample() -> Snapshot:
    cols = (
        Column(name="id", type="integer", nullable=False, position=1),
        Column(
            name="parent",
            type="integer",
            nullable=True,
            position=2,
            default="1",
            comment="Parent identifier",
        ),
    )
    fk = ForeignKey(
        name="parent_fk",
        source_schema="business",
        source_table="example",
        columns=("parent", "id"),
        target_schema="business",
        target_table="parent",
        target_columns=("id", "other"),
    )
    table = Table(
        schema_name="business",
        name="example",
        columns=cols,
        primary_key=PrimaryKey(name="example_pk", columns=("id", "parent")),
        foreign_keys=(fk,),
    )
    return Snapshot(database="fixture", tables=(table,))


def test_canonical_metadata_and_drift() -> None:
    original = sample()
    table = original.tables[0]
    reverse = original.model_copy(
        update={
            "tables": (
                table.model_copy(
                    update={
                        "columns": tuple(reversed(table.columns)),
                        "foreign_keys": tuple(reversed(table.foreign_keys)),
                    }
                ),
            )
        }
    )
    assert original.fingerprint == reverse.fingerprint
    before = {k: o.fingerprint for k, o in objects(original).items()}
    after = {k: o.fingerprint for k, o in objects(reverse).items()}
    assert before == after
    assert len(diff(before, after).unchanged) == 3
    assert not diff(before, after).changed
    changed = dict(after)
    changed.pop(next(iter(changed)))
    changed["added"] = "new"
    changed[next(iter(changed))] = "changed"
    plan = diff(before, changed)
    assert len(plan.added) == len(plan.removed) == len(plan.changed) == 1
    assert len(plan.unchanged) == 1
    # Composite key order is meaningful, unlike row return order.
    altered = table.model_copy(
        update={"primary_key": PrimaryKey(name="example_pk", columns=("parent", "id"))}
    )
    assert altered.canonical() != table.canonical()


@pytest.mark.parametrize(
    "field,value",
    [
        ("type", "bigint"),
        ("nullable", True),
        ("comment", "new"),
        ("default", "2"),
    ],
)
def test_column_changes_affect_table_and_column(field: str, value: object) -> None:
    snapshot = sample()
    table = snapshot.tables[0]
    col = table.columns[0].model_copy(update={field: value})
    changed = snapshot.model_copy(
        update={
            "tables": (table.model_copy(update={"columns": (col, table.columns[1])}),)
        }
    )
    plan = diff(
        {k: o.fingerprint for k, o in objects(snapshot).items()},
        {k: o.fingerprint for k, o in objects(changed).items()},
    )
    assert len(plan.changed) == 2


def test_descriptions_and_missing_fixture() -> None:
    client = FixtureClient({"business.example": "Example records with a parent link."})
    describer = Describer(client, "test-v1")
    descriptions = [describer.describe(o) for o in objects(sample()).values()]
    assert len(descriptions) == 3
    assert any(
        "Parent identifier" in d and "Default expression" in d for d in descriptions
    )
    assert any("Foreign key" in d and "primary key" in d for d in descriptions)
    assert client.calls == 1
    with pytest.raises(CatalogError, match="missing"):
        FixtureClient({}).complete("business.absent")


def test_fake_determinism_across_processes() -> None:
    embedder = FakeEmbedder(8)
    vectors = embedder.embed(["orders", "customers"])
    assert vectors == FakeEmbedder(8).embed(["orders", "customers"])
    assert vectors[0] != vectors[1]
    assert all(math.isfinite(x) for row in vectors for x in row)
    output = subprocess.check_output(
        [
            sys.executable,
            "-c",
            "import json; from text2sql.catalog.embeddings import FakeEmbedder; "
            'print(json.dumps(FakeEmbedder(8).embed(["orders","customers"])))',
        ],
        text=True,
    )
    assert json.loads(output) == vectors
    with pytest.raises(CatalogError):
        FakeEmbedder(0)


@pytest.mark.parametrize(
    "value,count,dim",
    [
        ([[1.0]], 1, 2),
        ([], 1, 2),
        ([[float("nan")]], 1, 1),
        ([[float("inf")]], 1, 1),
        ([[1e100]], 1, 1),
        ("bad", 1, 1),
    ],
)
def test_invalid_vectors(value: object, count: int, dim: int) -> None:
    with pytest.raises(CatalogError):
        validate_vectors(value, count, dim)


@pytest.mark.parametrize(
    "overrides",
    [
        {
            "embedding_provider": "sentence-transformers",
            "embedding_model": None,
            "embedding_revision": None,
        },
        {"embedding_dimension": 0},
        {"catalog_schemas": ("catalog",)},
        {"catalog_schemas": ()},
    ],
)
def test_invalid_catalog_config(overrides: dict[str, object]) -> None:
    valid = CatalogSettings().model_dump()
    valid.update(overrides)
    with pytest.raises(ValidationError):
        CatalogSettings.model_validate(valid)


def real_settings() -> CatalogSettings:
    return CatalogSettings(
        embedding_provider="sentence-transformers",
        embedding_model="local-fixture-path",
        embedding_revision="fixture-v1",
        embedding_dimension=2,
    )


def test_real_wrapper_lazy_offline_and_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = Mock()
    backend.encode.return_value = np.array([[0.25, 0.75]], dtype=np.float32)
    constructor = Mock(return_value=backend)
    module = ModuleType("sentence_transformers")
    monkeypatch.setattr(module, "SentenceTransformer", constructor, raising=False)
    monkeypatch.setitem(sys.modules, "sentence_transformers", module)
    wrapper = SentenceEmbedder(real_settings())
    constructor.assert_not_called()
    assert wrapper.embed([]) == []
    assert wrapper.embed(["one"]) == [[0.25, 0.75]]
    assert wrapper.embed(["two"]) == [[0.25, 0.75]]
    constructor.assert_called_once_with(
        "local-fixture-path",
        device="cpu",
        revision="fixture-v1",
        local_files_only=True,
        trust_remote_code=False,
    )
    backend.eval.assert_called_once()
    backend.encode.assert_called_with(
        ["two"],
        normalize_embeddings=True,
        show_progress_bar=False,
        convert_to_numpy=True,
    )
    backend.encode.return_value = [[1.0]]
    with pytest.raises(CatalogError, match="dimension"):
        wrapper.embed(["bad"])
    backend.encode.side_effect = RuntimeError("internal secret")
    with pytest.raises(CatalogError, match="inference failed") as error:
        wrapper.embed(["failure"])
    assert "internal secret" not in str(error.value)
    assert isinstance(make_embedder(real_settings()), SentenceEmbedder)
    assert isinstance(make_embedder(CatalogSettings()), FakeEmbedder)
    assert load_encoder(real_settings()) is backend


def test_cli_sanitizes_errors_and_prints_summary(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import importlib

    module = importlib.import_module("text2sql.catalog.refresh")
    summary = module.RefreshSummary(
        schema_fingerprint="fixture",
        added=0,
        changed=0,
        removed=0,
        unchanged=3,
        descriptions=0,
        embeddings=0,
        total=3,
    )
    monkeypatch.setattr(module, "refresh", Mock(return_value=summary))
    module.main()
    assert json.loads(capsys.readouterr().out)["total"] == 3
    monkeypatch.setattr(module, "refresh", Mock(side_effect=RuntimeError("secret")))
    with pytest.raises(SystemExit, match="not advanced") as error:
        module.main()
    assert "secret" not in str(error.value)


def test_default_embedding_path_does_not_import_model_stack() -> None:
    output = subprocess.check_output(
        [
            sys.executable,
            "-c",
            "import sys; "
            "from text2sql.catalog.embeddings import CatalogSettings, make_embedder; "
            'e=make_embedder(CatalogSettings()); e.embed(["offline"]); '
            'assert "sentence_transformers" not in sys.modules; '
            'assert "torch" not in sys.modules; '
            'print("fake path: no model stack imported")',
        ],
        text=True,
    )
    assert "no model stack imported" in output
