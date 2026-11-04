# Repository rules

- Use Python 3.11+ and uv; keep uv.lock current and version controlled.
- Preserve strict typing; ruff lint, formatting, and mypy must remain clean.
- Never commit secrets or log credentials. Use validated environment configuration.
- Do not hardcode LLM model tags.
- Default tests must never contact network LLMs or download model weights.
- Use fake or recorded providers for future deterministic tests; live tests are opt-in.
- Future safety-critical components must fail closed.
- Never execute generated SQL without the future validation gate.
- Do not invent metrics or imply planned functionality is implemented.
- Do not weaken, skip, or remove tests to hide failures.
- Keep changes within the requested project step.
