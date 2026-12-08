# metasearch-ml-platform

A self-service ML platform for a travel metasearch engine. Each product team writes **one contract per model**;
the platform renders everything else from it: the Airflow DAG that trains on Kubernetes, point-in-time feature
SQL for Trino, the Kafka-fed online store, the release checks, the alert rules and the budget line. The repo
runs that platform against 26 simulated weeks of fares, searches and incidents, next to the status quo where
each team owns its own ML, and measures what each piece of the platform is worth.

$heldout_status

## Dashboard ($split worlds)

| | Shared ML platform | Team-owned ML |
|---|---|---|
| Regret per 1,000 searches (lower is better) | **$regret_platform** | $regret_team |
| Regret cut | **$regret_cut** (95% interval of the saving: $regret_ci per 1k searches) | – |
| Silent data incidents (schema rename, unit change) found after | **$detect_platform day** | $detect_manual days |
| Searches answered from broken inputs | **$broken_cut fewer** | – |
| Days a leaky model served traffic | **0** | $leak_days |
| Wrong prices per 10,000 assistant answers | **$gate_wrong** | $nogate_wrong |
| Training compute, 26 weeks | $train_cost on spot | $train_cost_od on demand for the same retrains |

Regret is what a traveller who followed the advice paid above the better of "buy now" and "wait a week", in EUR.
Every number is a mean over three simulated worlds; designs are compared on the same fares, searches and luck.

![Regret per design](docs/charts/regret.svg)

![What each piece is worth](docs/charts/ablations.svg)

![Week by week](docs/charts/weekly.svg)

## The problem

Several product teams at a metasearch engine ship models: fare advice ("buy now or wait"), price-alert emails,
hotel ranking, and now an LLM trip-planning assistant. Each team built its own training job, its own feature
SQL and its own deployment. That works until it doesn't, in ways that are the same in every team:

- a hand-written feature join reads a fare observed *after* the search, the model looks perfect offline and is
  a coin flip in production;
- an upstream producer renames a field or starts sending cents, and nobody notices for a week and a half;
- airlines change how fares move, and a model retrained once a month keeps advising on last season's curve;
- a new assistant prompt quotes prices that do not exist;
- every team pays on-demand prices for its training.

A platform team fixes these once. The question this repo answers is how much each fix is worth, and which ones
are not worth what they cost.

## What the platform does

| Piece | What it does | Where |
|---|---|---|
| Contract | One YAML per model: features (from the registry only), label and delay, schedule, compute, SLOs, release checks, budget | `contracts/`, `src/msp/platform/contracts.py` |
| Point-in-time features | Feature SQL written once in the platform, every join as of the search; DuckDB here, transpiled to Trino | `src/msp/features/offline.py`, `sql/trino/` |
| Training on Kubernetes | Airflow DAG per contract, KubernetesPodOperator tasks, spot nodes with checkpoints | `dags/`, `src/msp/platform/render.py` |
| Online store | Kafka consumer keeps the latest fares per route and departure, with their age | `src/msp/features/kafka.py`, `online.py` |
| Freshness SLO | Features older than the contract's SLO are masked, and the platform is paged | `src/msp/lab/ops.py` |
| Skew check | Online values against an offline recompute of the same searches; a mismatching field is masked and paged | `src/msp/features/skew.py` |
| Parity canary | Before release, the candidate's own feature definitions are recomputed for 10% of tomorrow's searches and must match serving | `src/msp/lab/ops.py` |
| Drift retrain | Once labels mature, the "waiting paid off" rate per days-out band is compared with the training window; a shift queues a retrain on post-shift data | `src/msp/lab/ops.py` |
| LLM eval gate | Each assistant candidate answers a sample; a checker compares quoted prices with inventory; the 95% upper bound on wrong prices must be under the contract's limit | `src/msp/llm/evals.py` |
| Alerts and budget | Prometheus rules rendered per contract: staleness, skew, rate shift, p99 latency, monthly spend | `alerts/` |
| Serving | FastAPI service: advice with model version, feature age and any fallback; `/metrics` for Prometheus | `src/msp/serving/` |

## Results ($split worlds)

$results_table

## Findings

1. **The platform cuts regret by $regret_cut** against team-owned ML ($regret_platform against $regret_team
   per 1,000 searches). Most of it comes from two things a single team rarely builds: weekly retraining (monthly
   costs $monthly_cost per 1k) and drift-triggered retrains (without them, $drift_cost per 1k).
2. **The leak is the expensive failure.** The team's sign-flipped feature reads the fare a week after the search.
   Offline AUC $leak_auc_off; on what serving sees, $leak_auc_on. It served for $leak_days days before someone
   noticed and cost $leak_cost per 1k searches over the period. Point-in-time features and the parity canary each
   stop it alone; both are cheap, so the platform keeps both.
3. **The skew check is insurance whose value depends on which field breaks.** It found silent incidents in
   $detect_platform day instead of $detect_manual and cut searches answered from broken inputs by $broken_cut.
   In dev, where the rename and the unit change hit lag features, removing it changed regret by
   $skew_diff_dev per 1k: the booster routes a missing or scaled lag without much harm. In held-out the unit
   change hit `price_now`, and removing it changed regret by $skew_diff_held per 1k. Dev showed no effect, so this was not
   pre-registered; it is reported as observed.
4. **Honest negative: the freshness fallback does not pay for itself in regret.** Masking stale fare features
   changes regret by $fresh_diff per 1k against serving them a day or two old. Stale fares are still good fares.
   The SLO stays for paging and for contracts where staleness matters more; `fallback: mask | buy_now` is
   per contract.
5. **The eval gate stops bad assistant versions** ($bad_shipped_nogate shipped per seed without it, none with it)
   and blocked $good_blocked good versions per seed on average, the price of a 95% bound at n=1,500.
6. **Spot training cuts training compute by $spot_cut** with checkpointed restarts. Small in this world because
   serving dominates; it is the first line any team sees on its budget.

## Pre-registered claims

Written from the dev worlds and committed before the held-out worlds ran
([configs/claims.yml](configs/claims.yml), [HELDOUT_LOG.md](HELDOUT_LOG.md)). $held_count of $n_claims held on
the $split worlds.

$claims_table

## Contracts on the platform

$contracts_table

`msp validate` rejects a contract that names a feature outside the registry, so a team cannot bring its own
join. `msp render` writes the DAG, the alert rules and the Trino SQL; CI fails if they are stale.

## Limits

- Fares, searches, incidents and assistant answers are simulated. The fare curve, the AR(1) noise, the incident
  dates and the detection times (6 hours with the skew check, 9 days without) are settings, not measurements.
- Regret is a stand-in for the business metric; it ignores whether advice changes bookings or clicks.
- "Team-owned ML" is one plausible status quo (monthly retrains, no checks), not a survey of real teams.
- Airflow, Trino, Kubernetes and AWS appear as rendered DAGs, transpiled SQL and Terraform that validate in CI;
  nothing here ran on a production cluster. Kafka is real in CI (Redpanda); DuckDB stands in for Trino.
- The LLM assistant is simulated: answers come from templates with a planted wrong-price rate, and the checker
  is a regex grounding check that agrees with the planted truth in this world.
- Three held-out worlds are not many. The intervals are over days, not over worlds.

## Run it

```bash
uv sync --extra kafka
uv run pytest -q                 # unit, property and service tests
uv run msp validate && uv run msp render
uv run msp dev                   # all designs on the dev worlds (~90 s); prints the result hash ($dev_hash)
uv run msp claims                # the pre-registered claims against the latest results
uv run msp readme                # regenerate this file and docs/charts
uv run msp serve --port 8080     # POST /v1/advice {"route": 3, "departure_day": 80}
```

`msp heldout` has run once and refuses a second run.

## Repo map

```
contracts/            one YAML per model, owned by the product team
src/msp/platform/     contract model and rendering (DAGs, alerts, SQL)
src/msp/features/     offline point-in-time SQL, online store, skew check, Kafka consumer
src/msp/training/     trainer (HistGradientBoosting)
src/msp/llm/          assistant answers, price grounding checker, eval gate
src/msp/serving/      FastAPI service
src/msp/world/        simulated fares and searches
src/msp/lab/          26-week operations simulation, study, claims, this report
dags/ alerts/ sql/    rendered from contracts (do not edit)
infra/terraform/      EKS, MSK, S3 for the platform
docs/adr/             decisions
```

_Generated by `msp readme` from results/ and docs/README.template.md. Do not edit by hand._
