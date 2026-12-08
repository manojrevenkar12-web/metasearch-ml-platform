# AGENTS.md

How to work in this repository, for people and coding agents.

## What this is

A self-service ML platform for a travel metasearch engine, and a 26-week simulation that measures it. Product
teams own **contracts** (`contracts/*.yml`); the platform renders the DAGs, alert rules and feature SQL from
them, serves the models, and runs the release checks. `src/msp/lab/` runs the platform and its ablations against
the status quo (each team owns its own ML) on simulated fares, searches and incidents.

## Invariants

1. **Held-out runs once.** `msp heldout` writes `results/heldout.lock` before it runs and refuses a second run.
   The claims in `configs/claims.yml` are written from dev results and committed and pushed first. Nobody
   edits `results/heldout*` or the claims afterwards. Failed claims stay in the README.
2. **Every feature join is as of the search.** The offline SQL in `src/msp/features/offline.py` keeps
   `f.obs_day <= s.t`. A contract may only name features in the registry (`contracts.REGISTRY`); a team's own
   join is the failure the platform exists to prevent.
3. **Serving never reads the outcome.** Code under `src/msp/serving/` and the serving path in `ops.run` see only
   online features, their age and the model. The truth (`wait_better`, `later`) is used for labels after the
   label delay and for scoring, nowhere else.
4. **Same luck for every design.** All randomness comes from `msp.rng.stream(seed, purpose)`. A design must not
   change what another design sees; add a new purpose string instead of reusing one.
5. **Settings live in config.** Thresholds, incident dates, costs and SLOs are in `configs/` or the contracts,
   not in code.
6. **Generated files are generated.** `README.md`, `docs/charts/`, `dags/`, `alerts/` and `sql/trino/` come from
   `msp readme` and `msp render`. CI fails if they are stale.
7. **Numbers are reproducible.** `msp dev` prints a result hash; CI reruns it and compares with the committed
   `results/dev.json`. Single-threaded BLAS (`threadpool_limits(1)`).

## Commands

```bash
uv sync --extra kafka
uv run pytest -q                       # everything but the Kafka integration test
KAFKA_BOOTSTRAP=localhost:9092 uv run pytest -q -m integration
uv run ruff check src tests tools && uv run ruff format --check src tests tools && uv run pyright
uv run msp validate && uv run msp render
uv run msp dev                         # ~90 s; prints the hash
uv run msp claims
uv run msp readme
uv run msp serve --port 8080
```

## Conventions

- Python 3.12, uv, ruff (line length 120), pyright basic.
- Commit generated files together with the change that caused them.
- ADRs in `docs/adr/` for decisions that change what the platform guarantees.
- Plain English in docs and errors: say what happened and what to do.
