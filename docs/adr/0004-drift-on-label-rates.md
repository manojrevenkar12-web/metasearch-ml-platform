# 4. Drift is watched on matured label rates per days-out band

Status: accepted

Feature-distribution PSI (6 to 11 alarms per dev world) and Brier score against validation (ratio 1.07 to 1.33
before the drift, 1.0 to 1.45 after) did not separate the real change from seasonality and weekly retrains. The share of searches where waiting paid off, per
days-out band, is stationary unless fares start moving differently; it moved by more than 0.10 only after the
drift, two days after its labels matured. A shift queues a retrain on post-shift data once seven more days of
labels exist.
