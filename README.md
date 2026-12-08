# metasearch-ml-platform

A self-service ML platform for a travel metasearch engine. Each product team writes **one contract per model**;
the platform renders everything else from it: the Airflow DAG that trains on Kubernetes, point-in-time feature
SQL for Trino, the Kafka-fed online store, the release checks, the alert rules and the budget line. The repo
runs that platform against 26 simulated weeks of fares, searches and incidents, next to the status quo where
each team owns its own ML, and measures what each piece of the platform is worth.

Held-out run once on 2026-12-08: **16 of 16 pre-registered claims held** (result hash `bff6a976be49bac2`).

## Dashboard (held-out worlds)

| | Shared ML platform | Team-owned ML |
|---|---|---|
| Regret per 1,000 searches (lower is better) | **€6,728** | €7,900 |
| Regret cut | **15%** (95% interval of the saving: €898 to €1,499 per 1k searches) | – |
| Silent data incidents (schema rename, unit change) found after | **1 day** | 9 days |
| Searches answered from broken inputs | **90% fewer** | – |
| Days a leaky model served traffic | **0** | 9 |
| Wrong prices per 10,000 assistant answers | **80** | 115 |
| Training compute, 26 weeks | €167 on spot | €465 on demand for the same retrains |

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

## Results (held-out worlds)

| Design | Regret / 1k searches | After the drift | Searches on broken inputs | Leaky model in production | Wrong prices / 10k answers | Training compute |
|---|---|---|---|---|---|---|
| Platform without the freshness SLO | €6,711 | €6,697 | 5,130 | 0 days | 80 | €167 |
| Platform without the parity canary | €6,727 | €6,712 | 1,731 | 0 days | 80 | €162 |
| Platform without the assistant eval gate | €6,728 | €6,714 | 1,731 | 0 days | 115 | €167 |
| Platform on on-demand compute | €6,728 | €6,714 | 1,731 | 0 days | 80 | €465 |
| **Shared ML platform** | €6,728 | €6,714 | 1,731 | 0 days | 80 | €167 |
| Platform without point-in-time features | €6,728 | €6,714 | 1,731 | 0 days | 80 | €167 |
| Platform without drift-triggered retrains | €6,835 | €6,987 | 1,731 | 0 days | 80 | €154 |
| Platform retraining monthly | €7,055 | €7,078 | 1,731 | 0 days | 80 | €53 |
| Platform without the skew check | €7,061 | €7,410 | 17,165 | 0 days | 80 | €167 |
| Platform without point-in-time and canary | €7,458 | €6,712 | 1,731 | 9 days | 80 | €162 |
| Team-owned ML (status quo) | €7,900 | €7,611 | 20,564 | 9 days | 115 | €112 |

## Findings

1. **The platform cuts regret by 15%** against team-owned ML (€6,728 against €7,900
   per 1,000 searches). Most of it comes from two things a single team rarely builds: weekly retraining (monthly
   costs €327 per 1k) and drift-triggered retrains (without them, €107 per 1k).
2. **The leak is the expensive failure.** The team's sign-flipped feature reads the fare a week after the search.
   Offline AUC 1.000; on what serving sees, 0.513. It served for 9 days before someone
   noticed and cost €731 per 1k searches over the period. Point-in-time features and the parity canary each
   stop it alone; both are cheap, so the platform keeps both.
3. **The skew check is insurance whose value depends on which field breaks.** It found silent incidents in
   1 day instead of 9 and cut searches answered from broken inputs by 90%.
   In dev, where the rename and the unit change hit lag features, removing it changed regret by
   €0 per 1k: the booster routes a missing or scaled lag without much harm. In held-out the unit
   change hit `price_now`, and removing it changed regret by +€333 per 1k. Dev showed no effect, so this was not
   pre-registered; it is reported as observed.
4. **Honest negative: the freshness fallback does not pay for itself in regret.** Masking stale fare features
   changes regret by −€16 per 1k against serving them a day or two old. Stale fares are still good fares.
   The SLO stays for paging and for contracts where staleness matters more; `fallback: mask | buy_now` is
   per contract.
5. **The eval gate stops bad assistant versions** (3 shipped per seed without it, none with it)
   and blocked 0.67 good versions per seed on average, the price of a 95% bound at n=1,500.
6. **Spot training cuts training compute by 64%** with checkpointed restarts. Small in this world because
   serving dominates; it is the first line any team sees on its budget.

## Pre-registered claims

Written from the dev worlds and committed before the held-out worlds ran
([configs/claims.yml](configs/claims.yml), [HELDOUT_LOG.md](HELDOUT_LOG.md)). 16 of 16 held on
the held-out worlds.

| # | Claim | Pre-registered | Dev | Observed | Held |
|---|---|---|---|---|---|
| 1 | The platform's fare advice costs travellers less regret than team-owned ML (95% interval above zero) | > 0 | 833.5 | 897.5 | yes |
| 2 | Regret per search falls by at least 5% against team-owned ML | >= 0.05 | 0.1515 | 0.1484 | yes |
| 3 | Without the drift-triggered retrain, regret rises (95% interval above zero) | > 0 | 114.7 | 71.4 | yes |
| 4 | Retraining monthly instead of weekly raises regret (95% interval above zero) | > 0 | 47.2 | 236.7 | yes |
| 5 | With neither point-in-time features nor the parity canary, the leaky model reaches production | >= 1 | 9 | 9 | yes |
| 6 | That leak raises regret (95% interval above zero) | > 0 | 570.7 | 495.2 | yes |
| 7 | Point-in-time features alone keep the leak out of production | == 0 | 0 | 0 | yes |
| 8 | The parity canary alone keeps the leak out of production | == 0 | 0 | 0 | yes |
| 9 | The leaky model's offline AUC is at least 0.95 | >= 0.95 | 0.999 | 1 | yes |
| 10 | Its AUC on what serving actually sees is at most 0.65 | <= 0.65 | 0.515 | 0.513 | yes |
| 11 | The skew check finds every silent data incident within a day | <= 1 | 1 | 1 | yes |
| 12 | Searches answered from broken inputs fall by at least 80% with the skew check | >= 0.8 | 0.8998 | 0.8991 | yes |
| 13 | Honest negative: masking stale fare features does not lower regret (serving them stale is no worse) | <= 0 | -12.1 | -16.3 | yes |
| 14 | The eval gate lets no bad assistant version into production | == 0 | 0 | 0 | yes |
| 15 | The gate blocks at most one good assistant version per 26 weeks | <= 1 | 0.333 | 0.667 | yes |
| 16 | Spot training with checkpoints cuts training compute cost by at least 50% | >= 0.5 | 0.641 | 0.641 | yes |

## Contracts on the platform

| Contract | Owner | Kind | Features | Retrains | Release checks | Freshness SLO | Budget / month |
|---|---|---|---|---|---|---|---|
| `fare_advice` | flights-pricing | tabular | 5 | `0 3 * * 1` (spot) | parity canary 10% | 12 h | €2,400 |
| `price_alerts` | alerts-crm | tabular | 3 | `0 4 * * 1` (spot) | parity canary 5% | 24 h | €900 |
| `trip_assistant` | assistant | LLM | – | per candidate | eval gate: wrong prices ≤ 1.8% at 95%, n=1500 | – | €6,000 |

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
uv run msp dev                   # all designs on the dev worlds (~90 s); prints the result hash (37e3f33defb602da)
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
