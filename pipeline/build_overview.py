"""Write site/overview.html: the short version of the register.

Nvidia at the center, six groups around it, deals listed newest first. Every figure is read from
data/published/ and the build stops if the grouped figures do not add up to the published totals.

    python3 -m pipeline.build_overview                 # site/overview.html (a full page)
    python3 -m pipeline.build_overview --fragment F    # also write the page without its outer shell
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from pipeline.fmt import date_long, money, money_short

ROOT = Path(__file__).resolve().parent.parent
PUBLISHED = ROOT / "data" / "published"
TEMPLATE = Path(__file__).with_name("overview_template.html")
FRESH = ROOT / "config" / "overview_fresh.json"

# Who receives the support. The keys are the register's clusters; the page sorts by exposure.
WHO = {
    "ai_lab": ("AI labs", "Model builders whose compute runs on Nvidia systems."),
    "neocloud": ("Neoclouds", "GPU clouds that run on Nvidia chips. Nvidia owns stakes, rents capacity back and stands behind leases."),
    "semis_supply": ("Semis and suppliers", "Chip, optics and network companies plus packaging, test and substrate suppliers. Stakes and capacity prepayments."),
    "vehicle": ("Developers and funds", "Developers and funds that build data centers and power."),
    "hyperscaler": ("Hyperscalers", "Large platform companies that are also Nvidia customers."),
    "portfolio": ("Venture portfolio", "Venture stakes in robotics, quantum, energy, biotech and software. Almost none has a disclosed size."),
}
CONTRACT_TYPES = ("BK", "LB", "GU")  # a headline on these is a contract value, not an announcement
DATE_KINDS = (("announced", "Announced"), ("signed", "Signed"), ("effective", "Effective"), ("filed", "First reported"))


def _load(name):
    return json.loads((PUBLISHED / name).read_text(encoding="utf-8"))


def _source(rel, evidence):
    """The official source that states the amount shown; the deal's other sources only as a fallback.

    Among sources cited on the amount: an Nvidia release, an Nvidia filing, the partner's release, the partner's filing.
    """
    am = rel["amounts"]
    shown = [k for k in ("contingent_max", "committed_total", "funded") if (am.get(k) or {}).get("display_eligible") and (am.get(k) or {}).get("value")]
    on_amount = [i for k in shown + ["headline"] for i in ((am.get(k) or {}).get("evidence") or [])]
    best, best_rank = None, 99
    for tier, ids in enumerate((on_amount, rel.get("evidence") or [])):
        for i in ids:
            e = evidence.get(i)
            if not e or not e.get("url") or e["kind"] not in ("company_release", "sec_filing"):
                continue
            nvidia = e["publisher"].startswith("NVIDIA")
            rank = tier * 10 + {(True, "company_release"): 0, (True, "sec_filing"): 1, (False, "company_release"): 2, (False, "sec_filing"): 3}[(nvidia, e["kind"])]
            if rank < best_rank:
                best, best_rank = e, rank
        if best:
            break
    if not best:
        return None
    pub = best["publisher"]
    for cut in (" Corporation", ", Inc.", " Inc.", ", PBC", " plc", " Limited", " Corp."):
        pub = pub.replace(cut, "")
    pub = "Nvidia" if pub.upper() == "NVIDIA" else pub
    label = f"{pub} release" if best["kind"] == "company_release" else f"{pub} SEC filing"
    return {"u": best.get("source_link") or best["url"], "l": label}


def build_data():
    summary = _load("summary.json")
    entities = {e["id"]: e for e in _load("entities.json")}
    evidence = {e["id"]: e for e in _load("evidence.json")}
    included = set(summary["included_ids"])
    totals = summary["totals"]

    deals = []
    rels = _load("relationships.json")
    type_label = {r["type_primary"]: r["labels"]["type"] for r in rels}
    for rel in rels:
        if rel["id"] not in included:
            continue
        ent = entities[rel["to"]]
        ex = rel["exposure"]
        date, date_kind = None, None
        for key, label in DATE_KINDS:
            if rel["dates"].get(key):
                date, date_kind = rel["dates"][key], label
                break
        head = rel["amounts"].get("headline") or {}
        show_head = bool(head.get("display_eligible") and head.get("value"))
        funded = ex.get("funded") or 0.0
        committed = (ex.get("committed_unfunded") or 0.0) + (ex.get("committed_split_unknown") or 0.0)
        contingent = ex.get("contingent_max") or 0.0
        deals.append({
            "id": rel["id"], "ent": ent["id"], "name": ent["short_name"],
            "who": ent["cluster"],
            "kind": rel["labels"]["type"], "also": [type_label.get(t, t) for t in rel.get("types_secondary") or []],
            "nonBinding": rel["status"] == "loi_or_framework", "ended": rel["status"] == "terminated",
            "restructured": rel["status"] == "restructured",
            "contract": rel["status"] == "definitive" and rel["type_primary"] in CONTRACT_TYPES,
            "date": date, "dateText": date_long(date) if date else "Date not disclosed", "dateKind": date_kind,
            "f": funded, "c": committed, "k": contingent,
            "kOff": ex.get("contingent_not_in_force") or 0.0,
            "lb": bool(ex.get("lower_bound")),
            "head": head.get("text") if show_head else None,
            "insight": rel["insight"], "src": _source(rel, evidence),
        })

    # The page's sums must equal the published totals, or the build stops.
    def near(a, b):
        return abs(a - b) < 1.0
    sums = {k: sum(d[k] for d in deals) for k in "fck"}
    committed_total = totals["committed_unfunded"] + totals["committed_split_unknown"]
    assert len(deals) == totals["count"], (len(deals), totals["count"])
    assert near(sums["f"], totals["funded"]) and near(sums["c"], committed_total) and near(sums["k"], totals["contingent_max"]), sums
    assert near(sums["f"] + sums["c"] + sums["k"], totals["gross"])
    for key, row in summary["by_cluster"].items():
        got = sum(d["f"] + d["c"] + d["k"] for d in deals if d["who"] == key)
        assert key in WHO and near(got, row["gross"]), (key, got, row["gross"])
        assert sum(1 for d in deals if d["who"] == key) == row["count"], key
    assert {d["who"] for d in deals} <= set(WHO)
    openai = next(c for c in summary["top_concentrations"] if c["name"] == "OpenAI")
    assert near(openai["gross"], sum(d["f"] + d["c"] + d["k"] for d in deals if d["name"] == "OpenAI"))
    in_force = totals["gross"] - totals["contingent_not_in_force"]
    equity = summary["financials"]["shareholders_equity"]

    fresh = json.loads(FRESH.read_text(encoding="utf-8")) if FRESH.exists() else None
    return {
        "asOf": date_long(summary["data_as_of"]),
        "totals": {"f": totals["funded"], "c": committed_total, "k": totals["contingent_max"],
                   "kOff": totals["contingent_not_in_force"], "gross": totals["gross"],
                   "headline": totals["headline"], "count": totals["count"], "lowerBound": totals["lower_bound_count"],
                   "ended": sum(1 for d in deals if d["ended"]), "openaiShare": openai["gross"] / totals["gross"],
                   "inForce": in_force, "equityShare": in_force / equity["value"], "equityAsOf": date_long(equity["as_of"]),
                   "headlineGbp": [h for h in totals.get("headline_not_converted", []) if h["currency"] == "GBP"]},
        "who": {k: {"name": v[0], "note": v[1]} for k, v in WHO.items()},
        "deals": deals,
        "fresh": fresh,
        "builtBy": summary["display"].get("built_by"), "builtByUrl": summary["display"].get("built_by_url"),
    }


def render(data, register_href="index.html"):
    t = data["totals"]
    page = TEMPLATE.read_text(encoding="utf-8")
    fills = {
        "{{AS_OF}}": data["asOf"],
        "{{FUNDED}}": money_short(t["f"]), "{{COMMITTED}}": money_short(t["c"]), "{{CONTINGENT}}": money_short(t["k"]),
        "{{GROSS}}": money(t["gross"]), "{{HEADLINE}}": money(t["headline"]), "{{COUNT}}": str(t["count"]),
        "{{LOWER}}": str(t["lowerBound"]), "{{K_OFF}}": money(t["kOff"]), "{{REGISTER}}": register_href,
        "{{ENDED}}": str(t["ended"]), "{{OPENAI_PCT}}": f"{t['openaiShare'] * 100:.0f}%", "{{IN_FORCE}}": money(t["inForce"]),
        "{{EQUITY_PCT}}": f"{t['equityShare'] * 100:.0f}%", "{{EQUITY_AS_OF}}": t["equityAsOf"],
        "{{GBP_NOTE}}": "".join(f", plus \u00a3{h['value'] / 1e9:g} billion not converted" for h in t["headlineGbp"]),
        "{{DATA}}": json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"),
    }
    for key, value in fills.items():
        page = page.replace(key, value)
    assert "{{" not in page, "unfilled placeholder in the overview template"
    return page


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "site" / "overview.html"))
    ap.add_argument("--register-url", default="index.html", help="where the fragment links for the full register")
    ap.add_argument("--fragment", help="also write the page without doctype, html, head or body tags")
    args = ap.parse_args()
    data = build_data()
    fragment = render(data)
    head_end = fragment.index("</style>") + len("</style>")
    full = ("<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">\n"
            + fragment[:head_end] + "\n</head>\n<body>" + fragment[head_end:] + "\n</body></html>\n")
    Path(args.out).write_text(full, encoding="utf-8")
    print(f"wrote {args.out} ({len(full):,} bytes)")
    if args.fragment:
        Path(args.fragment).write_text(render(data, args.register_url), encoding="utf-8")
        print(f"wrote {args.fragment}")


if __name__ == "__main__":
    main()
