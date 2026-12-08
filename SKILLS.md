# SKILLS.md

Repeatable tasks in this repository.

## Onboard a team's model

1. Copy `contracts/fare_advice.yml` to `contracts/<name>.yml`; set owner, description, features (registry only),
   label and delay, schedule, compute, SLOs, release checks and budget.
2. `uv run msp validate`. A feature outside the registry is refused with the reason; add it to the registry
   (step below) rather than computing it in the team's job.
3. `uv run msp render`; commit the contract with `dags/<name>.py`, `alerts/<name>.rules.yml` and
   `sql/trino/<name>.sql`.
4. `uv run msp readme` so the contracts table shows the new team.

## Add a feature to the registry

1. Add its point-in-time definition to `feature_sql` in `src/msp/features/offline.py` (only `obs_day <= t`).
2. Add the same definition to `serving_view` in `src/msp/features/online.py`.
3. Add it to `BASE_FEATURES` and to `trainer.design_matrix` if the model should see it.
4. Add a test that offline and online values match on a day without incidents (`tests/test_features.py`).

## Investigate a skew alert

1. The alert names the feature and the contract. `POST /v1/skew {"feature": ..., "broken": true}` masks it in
   serving now (the model routes the missing value).
2. Compare a sample of online values with the offline recompute; a constant ratio is a unit change, all missing
   is a rename.
3. Fix the producer or the mapping; unmask with `"broken": false`; note the incident in the team's channel.

## Change a platform threshold

Only on dev results, before a held-out run: change `configs/designs.yml`, `uv run msp dev`, check the claims
still describe the dev numbers, `uv run msp readme`, commit all of it together.
