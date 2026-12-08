# 1. One contract per model, owned by the product team

Status: accepted

The platform's interface to a team is a YAML contract: features, label, schedule, compute, SLOs, release checks,
budget. Everything the platform runs is rendered from it, so a team never writes an Airflow DAG, alert rule or
feature join. A contract can only name features from the registry; the registry is where point-in-time SQL lives.

Consequence: a team that needs a new feature adds it to the registry (reviewed by the platform), not to its own job.
