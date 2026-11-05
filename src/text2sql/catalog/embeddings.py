"""Offline fake vectors and lazy CPU sentence-transformers inference."""

import hashlib
import importlib
import math
from collections.abc import Callable
from importlib.metadata import version
from typing import Literal, Protocol, Self, cast

from pydantic import Field, TypeAdapter, ValidationError, model_validator

from text2sql.catalog.descriptions import CatalogError
from text2sql.catalog.models import canonical
from text2sql.config import Settings


class CatalogSettings(Settings):
    embedding_provider: Literal["fake", "sentence-transformers"] = "fake"
    embedding_dimension: int = Field(default=16, ge=1, le=16000)
    embedding_model: str | None = None
    embedding_revision: str | None = None
    embedding_local_files_only: bool = True
    catalog_schemas: tuple[str, ...] = ("business",)

    @model_validator(mode="after")
    def valid_provider(self) -> Self:
        if self.embedding_provider == "sentence-transformers" and (
            not self.embedding_model
            or not self.embedding_model.strip()
            or not self.embedding_revision
            or not self.embedding_revision.strip()
        ):
            raise ValueError("Real embeddings require a model and explicit revision")
        if not self.catalog_schemas or any(
            s.startswith("pg_") or s in {"catalog", "information_schema", "public", ""}
            for s in self.catalog_schemas
        ):
            raise ValueError("Explicit business schemas required")
        return self


def validate_vectors(value: object, count: int, dimension: int) -> list[list[float]]:
    try:
        vectors = TypeAdapter(list[list[float]]).validate_python(value)
    except ValidationError:
        raise CatalogError("Malformed embedding output.") from None
    if len(vectors) != count or any(len(v) != dimension for v in vectors):
        raise CatalogError("Embedding dimension or batch size mismatch.")
    if any(not math.isfinite(x) or abs(x) > 3.4e38 for v in vectors for x in v):
        raise CatalogError("Embedding values must be finite float32 values.")
    return vectors


class Embedder(Protocol):
    dimension: int
    provenance: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class FakeEmbedder:
    def __init__(self, dimension: int = 16) -> None:
        if not 1 <= dimension <= 16000:
            raise CatalogError("Invalid embedding dimension.")
        self.dimension = dimension
        self.provenance = canonical(
            {"provider": "fake", "version": "sha256-v1", "dimension": dimension}
        )
        self.calls = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += len(texts)
        vectors = []
        for text in texts:
            vectors.append(
                [
                    int.from_bytes(
                        hashlib.sha256(
                            i.to_bytes(4, "big") + text.encode("utf-8")
                        ).digest()[:4],
                        "big",
                    )
                    / 2147483648
                    - 1
                    for i in range(self.dimension)
                ]
            )
        return validate_vectors(vectors, len(texts), self.dimension)


class Encoder(Protocol):
    def encode(
        self,
        texts: list[str],
        *,
        normalize_embeddings: bool,
        show_progress_bar: bool,
        convert_to_numpy: bool,
    ) -> object: ...


def load_encoder(settings: CatalogSettings) -> Encoder:
    # Imports and model construction occur only on first actual real-provider use.
    module = importlib.import_module("sentence_transformers")
    model = module.SentenceTransformer(
        settings.embedding_model,
        device="cpu",
        revision=settings.embedding_revision,
        local_files_only=settings.embedding_local_files_only,
        trust_remote_code=False,
    )
    model.eval()
    return cast(Encoder, model)


class SentenceEmbedder:
    def __init__(
        self,
        settings: CatalogSettings,
        loader: Callable[[CatalogSettings], Encoder] = load_encoder,
    ) -> None:
        self.settings = settings
        self.dimension = settings.embedding_dimension
        self.provenance = canonical(
            {
                "provider": "sentence-transformers",
                "package": version("sentence-transformers"),
                "model": settings.embedding_model,
                "revision": settings.embedding_revision,
                "dimension": self.dimension,
                "normalization": True,
                "device": "cpu",
            }
        )
        self.loader = loader
        self.model: Encoder | None = None

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            if self.model is None:
                self.model = self.loader(self.settings)
            output = self.model.encode(
                texts,
                normalize_embeddings=True,
                show_progress_bar=False,
                convert_to_numpy=True,
            )
            return validate_vectors(output, len(texts), self.dimension)
        except CatalogError:
            raise
        except Exception:
            raise CatalogError("Local embedding inference failed.") from None


def make_embedder(settings: CatalogSettings) -> Embedder:
    if settings.embedding_provider == "fake":
        return FakeEmbedder(settings.embedding_dimension)
    return SentenceEmbedder(settings)
