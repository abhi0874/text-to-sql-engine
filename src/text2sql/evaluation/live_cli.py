"""Human-run Step 10 commands. Generation requires an explicit --live flag."""

import argparse
import json
from pathlib import Path
from typing import cast

from text2sql.evaluation.assets import load, summary
from text2sql.evaluation.live_io import RESULTS, read_runs, tree_identity
from text2sql.evaluation.live_models import (
    MATRIX,
    PRIMARY,
    Primary,
    RunKey,
    validate_matrix,
)
from text2sql.evaluation.live_report import report
from text2sql.evaluation.live_runtime import (
    preflight,
    prepare_catalog,
    run,
    security_regression,
)
from text2sql.evaluation.verify import baseline
from text2sql.llm.ollama import OllamaSettings

MISSING_MODEL = (
    "OLLAMA_MODEL is required for the live Step 10 run.\n"
    "Set it to the exact desired tag shown by `ollama list`."
)


def matrix_commands() -> list[str]:
    return [
        "uv run python -m text2sql.evaluation.live_cli run --live "
        f"--kind {k.kind} --ablation {k.ablation} --repeat {k.repeat}"
        for k in MATRIX
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "inspect",
            "prepare-catalog",
            "security",
            "preflight",
            "matrix",
            "run",
            "validate-results",
            "report",
        ],
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument(
        "--kind", choices=["benchmark", "adversarial"], default="benchmark"
    )
    parser.add_argument("--ablation", choices=list(PRIMARY), default="full_no_retry")
    parser.add_argument("--repeat", type=int, choices=[1, 2, 3], default=1)
    args = parser.parse_args()
    if args.command in {"preflight", "run"} and not args.live:
        parser.error("Generation requires explicit human invocation with --live")
    if args.allow_dirty and args.command != "preflight":
        parser.error("--allow-dirty belongs only to explicit preflight authorization")
    try:
        if args.command == "inspect":
            b = load()
            snapshot = baseline(b)
            revision, dirty, tree = tree_identity()
            print(
                json.dumps(
                    {
                        **summary(b),
                        "dataset_fingerprint": b.dataset_fingerprint,
                        "schema_fingerprint": snapshot.fingerprint,
                        "git_revision": revision,
                        "dirty_worktree": dirty,
                        "tree_sha256": tree,
                    },
                    indent=2,
                )
            )
            try:
                settings = OllamaSettings()
            except Exception:
                print(MISSING_MODEL)
            else:
                print("Configured exact OLLAMA_MODEL: " + settings.ollama_model)
            if dirty:
                print("FINAL LIVE EVALUATION REQUIRES A FIXED REVISION.")
        elif args.command == "matrix":
            print("\n".join(matrix_commands()))
        elif args.command == "prepare-catalog":
            print(json.dumps(prepare_catalog(), indent=2))
        elif args.command == "security":
            evidence = security_regression()
            print(
                json.dumps(
                    {
                        k: v
                        for k, v in evidence.items()
                        if k not in {"attacks", "supported_valid"}
                    },
                    indent=2,
                )
            )
        elif args.command == "preflight":
            try:
                OllamaSettings()
            except Exception:
                raise ValueError(MISSING_MODEL) from None
            print(preflight(allow_dirty=args.allow_dirty).model_dump_json(indent=2))
        elif args.command == "run":
            run(
                RunKey(
                    kind=args.kind,
                    ablation=cast(Primary, args.ablation),
                    repeat=args.repeat,
                )
            )
        elif args.command == "validate-results":
            validate_matrix(read_runs())
            print(
                "PASS: nine complete benchmark files and three complete "
                "adversarial files; consistent provenance."
            )
        else:
            report(RESULTS, Path("docs/EVALUATION.md"))
            print(
                "Generated docs/EVALUATION.md and docs/EVALUATION.json "
                "from the 12 immutable result files."
            )
    except (ValueError, FileNotFoundError) as error:
        # Pydantic may include input objects. Avoid exposing environment diagnostics.
        if type(error) is ValueError:
            raise SystemExit(str(error)) from None
        raise SystemExit(
            "Step 10 validation failed or a required file is "
            "missing; check frozen assets, preflight and completed "
            "files."
        ) from None
    except KeyboardInterrupt:
        raise SystemExit(
            "Interrupted. Complete files retained; rerun only the "
            "incomplete run from question one."
        ) from None
    except Exception:
        raise SystemExit(
            "Step 10 failed safely; check local database, cached "
            "embeddings, Ollama and configuration. No raw "
            "provider/database diagnostics emitted."
        ) from None


if __name__ == "__main__":
    main()
