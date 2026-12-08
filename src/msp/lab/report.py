"""README and charts, generated from results/ and contracts/. Prose lives in docs/README.template.md."""

from __future__ import annotations

import json
from pathlib import Path
from string import Template
from typing import Any

import yaml

from msp import config
from msp.platform.contracts import load_all

NAMES = {
    "team_owned": "Team-owned ML (status quo)",
    "platform": "**Shared ML platform**",
    "minus_pit": "Platform without point-in-time features",
    "minus_freshness_slo": "Platform without the freshness SLO",
    "minus_skew_check": "Platform without the skew check",
    "minus_canary": "Platform without the parity canary",
    "minus_drift_retrain": "Platform without drift-triggered retrains",
    "minus_eval_gate": "Platform without the assistant eval gate",
    "minus_spot": "Platform on on-demand compute",
    "monthly_retrain": "Platform retraining monthly",
    "minus_pit_and_canary": "Platform without point-in-time and canary",
}
INK, SOFT, GRID, MUTED = "#1d1d1f", "#6b6b6b", "#e6e6e6", "#a9b4c2"
NAVY, ORANGE, TEAL = "#1f3a5f", "#d9622b", "#1b8a7a"
FONT = 'font-family="Inter, -apple-system, Segoe UI, Helvetica, Arial, sans-serif"'


def eur(x: float) -> str:
    return f"€{x:,.0f}"


def signed_eur(x: float) -> str:
    v = round(x)
    return "€0" if v == 0 else f"{'+' if v > 0 else '−'}€{abs(v):,}"


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def _plain(name: str) -> str:
    return NAMES.get(name, name).replace("**", "")


def _svg(w: int, h: int, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" {FONT}>'
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>{body}</svg>\n'
    )


def _head(title: str, sub: str) -> list[str]:
    return [
        f'<text x="16" y="24" font-size="15" font-weight="600" fill="{INK}">{title}</text>',
        f'<text x="16" y="43" font-size="12" fill="{SOFT}">{sub}</text>',
    ]


def regret_chart(summary: dict[str, Any], split: str) -> str:
    order = sorted(summary, key=lambda k: summary[k]["regret_per_1k"])
    left, top, width, row = 300.0, 64.0, 330.0, 26.0
    mx = max(v["regret_per_1k"] for v in summary.values()) * 1.18
    h = int(top + row * len(order) + 20)
    b = _head(
        "Regret per 1,000 searches",
        f"What travellers paid above the better of 'buy now' and 'wait a week', EUR. "
        f"{split} worlds, same fares for every design.",
    )
    for i, n in enumerate(order):
        y = top + i * row
        v = summary[n]["regret_per_1k"]
        colour = NAVY if n == "platform" else ORANGE if n == "team_owned" else MUTED
        weight = ' font-weight="600"' if n in ("platform", "team_owned") else ""
        b.append(
            f'<text x="{left - 10}" y="{y + 14}" font-size="12" fill="{INK}" text-anchor="end"{weight}>{_plain(n)}</text>'
        )
        b.append(f'<rect x="{left}" y="{y + 4}" width="{v / mx * width:.1f}" height="14" rx="3" fill="{colour}"/>')
        b.append(f'<text x="{left + v / mx * width + 6:.1f}" y="{y + 15}" font-size="12" fill="{INK}">{eur(v)}</text>')
    return _svg(720, h, "".join(b))


def ablation_chart(comp: dict[str, Any], split: str) -> str:
    items = [("platform_vs_team_owned", "Team-owned ML instead of the platform")]
    items += [(k, _plain(k.removesuffix("_vs_platform"))) for k in comp if k != "platform_vs_team_owned"]
    items.sort(key=lambda kv: -comp[kv[0]]["diff_per_1k"])
    left, top, width, row = 300.0, 64.0, 360.0, 26.0
    lo = min(0.0, min(comp[k]["ci95"][0] for k, _ in items))
    hi = max(comp[k]["ci95"][1] for k, _ in items) * 1.1
    sx = lambda v: left + (v - lo) / (hi - lo) * width  # noqa: E731
    h = int(top + row * len(items) + 30)
    b = _head(
        "What each piece is worth",
        f"Extra regret per 1,000 searches when it is missing, EUR, with 95% interval (days resampled). {split} worlds.",
    )
    b.append(f'<line x1="{sx(0):.1f}" y1="{top - 4}" x2="{sx(0):.1f}" y2="{h - 22}" stroke="{SOFT}"/>')
    b.append(f'<text x="{sx(0):.1f}" y="{h - 8}" font-size="11" fill="{SOFT}" text-anchor="middle">0</text>')
    for i, (k, label) in enumerate(items):
        y = top + i * row + 11
        c = comp[k]
        colour = ORANGE if c["ci95"][0] > 0 else TEAL if c["ci95"][1] < 0 else MUTED
        b.append(f'<text x="{left - 10}" y="{y + 4}" font-size="12" fill="{INK}" text-anchor="end">{label}</text>')
        b.append(
            f'<line x1="{sx(c["ci95"][0]):.1f}" y1="{y}" x2="{sx(c["ci95"][1]):.1f}" y2="{y}" stroke="{colour}" stroke-width="2"/>'
        )
        b.append(
            f'<circle cx="{sx(c["diff_per_1k"]):.1f}" cy="{y}" r="4.5" fill="{colour}" stroke="#fff" stroke-width="2"/>'
        )
        b.append(
            f'<text x="{sx(c["ci95"][1]) + 8:.1f}" y="{y + 4}" font-size="11" fill="{SOFT}">{round(c["diff_per_1k"]) or 0:+,}</text>'
        )
    return _svg(720, h, "".join(b))


def weekly_chart(weekly: dict[str, list[float]], marks: list[tuple[int, str]], split: str) -> str:
    series = [("team_owned", ORANGE), ("minus_pit_and_canary", MUTED), ("platform", NAVY)]
    left, top, width, height = 56.0, 70.0, 620.0, 220.0
    n = len(weekly["platform"])
    raw = max(max(weekly[k]) for k, _ in series) * 1.05
    step = next(x for x in (1000, 2000, 2500, 5000, 6000, 7500, 10000, 20000) if x * 4 >= raw)
    mx = step * 4
    sx = lambda i: left + i / (n - 1) * width  # noqa: E731
    sy = lambda v: top + height - v / mx * height  # noqa: E731
    b = _head(
        "Regret per 1,000 searches, week by week",
        f"{split} worlds, mean of seeds. Weeks 3 to 26 (the first model serves from week 3).",
    )
    for k in range(5):
        v = mx * k / 4
        b.append(f'<line x1="{left}" y1="{sy(v):.1f}" x2="{left + width}" y2="{sy(v):.1f}" stroke="{GRID}"/>')
        b.append(
            f'<text x="{left - 8}" y="{sy(v) + 4:.1f}" font-size="11" fill="{SOFT}" text-anchor="end">€{v / 1000:.0f}k</text>'
        )
    for wk, label in marks:
        i = wk - 2  # series start at week index 2
        if 0 <= i < n:
            b.append(
                f'<line x1="{sx(i):.1f}" y1="{top}" x2="{sx(i):.1f}" y2="{top + height}" stroke="{SOFT}" stroke-dasharray="3 3"/>'
            )
            b.append(f'<text x="{sx(i) + 4:.1f}" y="{top + 12}" font-size="11" fill="{SOFT}">{label}</text>')
    for k, colour in series:
        pts = " ".join(f"{sx(i):.1f},{sy(v):.1f}" for i, v in enumerate(weekly[k]))
        b.append(f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="2" stroke-linejoin="round"/>')
    for i in range(0, n, 4):
        b.append(
            f'<text x="{sx(i):.1f}" y="{top + height + 18}" font-size="11" fill="{SOFT}" text-anchor="middle">wk {i + 3}</text>'
        )
    lx = left
    for k, colour in series:
        b.append(f'<rect x="{lx}" y="{top + height + 32}" width="12" height="3" fill="{colour}"/>')
        b.append(f'<text x="{lx + 18}" y="{top + height + 37}" font-size="12" fill="{INK}">{_plain(k)}</text>')
        lx += 18 + 6.3 * len(_plain(k)) + 22
    return _svg(720, int(top + height + 50), "".join(b))


def _claims_table(checked: list[dict[str, Any]]) -> str:
    rows = ["| # | Claim | Pre-registered | Dev | Observed | Held |", "|---|---|---|---|---|---|"]
    for i, c in enumerate(checked, 1):
        obs = "–" if c["observed"] is None else f"{c['observed']:,.4g}"
        rows.append(
            f"| {i} | {c['text']} | {c['op']} {c['value']} | {c['dev']} | {obs} | {'yes' if c['held'] else '**no**'} |"
        )
    return "\n".join(rows)


def _results_table(s: dict[str, Any]) -> str:
    rows = [
        "| Design | Regret / 1k searches | After the drift | Searches on broken inputs | Leaky model in production "
        "| Wrong prices / 10k answers | Training compute |",
        "|---|---|---|---|---|---|---|",
    ]
    for n in sorted(s, key=lambda k: s[k]["regret_per_1k"]):
        v = s[n]
        rows.append(
            f"| {NAMES.get(n, n)} | {eur(v['regret_per_1k'])} | {eur(v['regret_after_drift_per_1k'])} | "
            f"{v['searches_served_broken']:,.0f} | {v['leaky_model_served_days']:.0f} days | "
            f"{v['assistant_wrong_per_10k']:.0f} | {eur(v['training_cost'])} |"
        )
    return "\n".join(rows)


def _contracts_table(root: Path, s: dict[str, Any]) -> str:
    rows = [
        "| Contract | Owner | Kind | Features | Retrains | Release checks | Freshness SLO | Budget / month |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for c in load_all(root):
        if c.kind == "tabular":
            assert c.training and c.serving and c.release
            rows.append(
                f"| `{c.name}` | {c.owner} | tabular | {len(c.features)} | `{c.training.schedule}` "
                f"({c.training.compute}) | parity canary {pct(c.release.canary_share)} | "
                f"{c.serving.freshness_slo_hours:g} h | {eur(c.budget_eur_month)} |"
            )
        else:
            assert c.eval
            rows.append(
                f"| `{c.name}` | {c.owner} | LLM | – | per candidate | eval gate: wrong prices "
                f"≤ {c.eval.max_wrong_price_rate:.1%} at {c.eval.confidence:.0%}, n={c.eval.sample} | – | "
                f"{eur(c.budget_eur_month)} |"
            )
    return "\n".join(rows)


def write(root: Path | str) -> None:
    root = Path(root)
    cfg = config.load(root)
    dev = json.loads((root / "results" / "dev.json").read_text())
    held_p = root / "results" / "heldout.json"
    held = json.loads(held_p.read_text()) if held_p.exists() else None
    head = held or dev
    split = "held-out" if held else "dev"
    s, comp, der = head["summary"], head["comparisons"], head["derived"]
    claims = yaml.safe_load((root / "configs" / "claims.yml").read_text())["claims"]
    from msp.lab.claims import check

    checked = check(head, claims)
    inc = cfg.world["incidents"]["heldout" if held else "dev"]
    marks = [(inc["leaky_feature"][0]["week"], "leak"), (inc["drift"][0]["start"] // 7, "drift")]
    charts = root / "docs" / "charts"
    charts.mkdir(parents=True, exist_ok=True)
    (charts / "regret.svg").write_text(regret_chart(s, split))
    (charts / "ablations.svg").write_text(ablation_chart(comp, split))
    (charts / "weekly.svg").write_text(weekly_chart(head["weekly_regret_per_1k"], marks, split))
    p, t = s["platform"], s["team_owned"]
    leak = s["minus_pit_and_canary"]
    held_line = (
        f"Held-out run once on {json.loads((root / 'results' / 'heldout.lock').read_text())['date']}: "
        f"**{sum(c['held'] for c in checked)} of {len(checked)} pre-registered claims held** "
        f"(result hash `{head['result_hash']}`)."
        if held
        else "The held-out worlds have not run yet; the numbers below are from the dev worlds."
    )
    vals = {
        "split": split,
        "heldout_status": held_line,
        "dev_hash": dev["result_hash"],
        "regret_cut": pct(der["regret_reduction_vs_team_owned"]),
        "regret_platform": eur(p["regret_per_1k"]),
        "regret_team": eur(t["regret_per_1k"]),
        "regret_ci": f"€{comp['platform_vs_team_owned']['ci95'][0]:,.0f} to €{comp['platform_vs_team_owned']['ci95'][1]:,.0f}",
        "broken_cut": pct(der["broken_searches_reduction_by_skew_check"]),
        "detect_platform": f"{p['silent_detect_days_max']:.0f}",
        "detect_manual": f"{s['minus_skew_check']['silent_detect_days_max']:.0f}",
        "leak_days": f"{leak['leaky_model_served_days']:.0f}",
        "leak_auc_off": f"{leak['leak_offline_auc']:.3f}" if leak["leak_offline_auc"] is not None else "–",
        "leak_auc_on": f"{leak['leak_online_auc']:.3f}" if leak["leak_online_auc"] is not None else "–",
        "leak_cost": f"€{comp['minus_pit_and_canary_vs_platform']['diff_per_1k']:,.0f}",
        "drift_cost": f"€{comp['minus_drift_retrain_vs_platform']['diff_per_1k']:,.0f}",
        "monthly_cost": f"€{comp['monthly_retrain_vs_platform']['diff_per_1k']:,.0f}",
        "fresh_diff": signed_eur(comp["minus_freshness_slo_vs_platform"]["diff_per_1k"]),
        "skew_diff_dev": signed_eur(dev["comparisons"]["minus_skew_check_vs_platform"]["diff_per_1k"]),
        "skew_diff_held": (
            signed_eur(held["comparisons"]["minus_skew_check_vs_platform"]["diff_per_1k"]) if held else "(not run yet)"
        ),
        "gate_wrong": f"{p['assistant_wrong_per_10k']:.0f}",
        "nogate_wrong": f"{s['minus_eval_gate']['assistant_wrong_per_10k']:.0f}",
        "bad_shipped_nogate": f"{s['minus_eval_gate']['assistant_bad_shipped']:.0f}",
        "good_blocked": f"{p['assistant_good_blocked']:.2f}",
        "spot_cut": pct(der["training_cost_reduction_by_spot"]),
        "train_cost": eur(p["training_cost"]),
        "train_cost_od": eur(s["minus_spot"]["training_cost"]),
        "claims_table": _claims_table(checked),
        "results_table": _results_table(s),
        "contracts_table": _contracts_table(root, s),
        "n_claims": str(len(checked)),
        "held_count": str(sum(c["held"] for c in checked)),
    }
    text = Template((root / "docs" / "README.template.md").read_text()).substitute(vals)
    (root / "README.md").write_text(text)
