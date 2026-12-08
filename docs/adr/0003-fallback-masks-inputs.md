# 3. Known-bad inputs are masked, not replaced by a default answer

Status: accepted

When the freshness SLO or the skew check says an input cannot be trusted, serving masks it (sets it missing) and
lets the model route the missing value, instead of answering "buy now" for everyone. In dev, "buy now" cost more
regret than masking. Masking stale features still cost a little against serving them stale (a pre-registered
negative finding), so the fallback is a per-contract setting: `mask` or `buy_now`.
