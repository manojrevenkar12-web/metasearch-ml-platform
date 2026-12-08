# 2. Point-in-time features and a parity canary, both

Status: accepted

Leakage through a hand-written join is the costliest failure in the simulation: a model with offline AUC near 1
and online AUC near 0.5 served traffic for nine days in the status quo. Two independent guards each stop it:
the as-of join in the registry's SQL, and a release check that recomputes a candidate's own feature definitions
for a slice of the next day's searches and compares them with what serving will hand it.

Each guard alone is enough in the simulation. We keep both because they fail differently: the registry can be
bypassed by a team that computes a feature upstream, and the canary only reads 10% of a day.
