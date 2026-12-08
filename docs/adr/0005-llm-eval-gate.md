# 5. Assistant releases are gated on an upper bound, not a point estimate

Status: accepted

Each assistant candidate answers a sample of 1,500 questions; a checker compares every quoted price with
inventory. The release passes if the one-sided 95% Wilson upper bound on the wrong-price rate is below 1.8%.
At n=500 the base-rate candidate failed too often; at 1,500 it passes about 98% of the time while candidates at
2.5% or worse never pass. The sample size is the cost; it is set per contract.
