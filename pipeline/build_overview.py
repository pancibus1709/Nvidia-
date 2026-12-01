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

# Who receives the support. Order here is only a tie-break; the page sorts by exposure.
WHO = {
    "ai_lab": ("AI labs", "Model builders. The largest buyers of Nvidia systems."),
    "neocloud": ("Neoclouds", "GPU clouds that run on Nvidia chips. Nvidia owns stakes, rents capacity back and stands behind leases."),
    "semis_supply": ("Chip supply chain", "Optics, packaging, test and design suppliers. Nvidia buys stakes and prepays for capacity."),
    "vehicle": ("Infrastructure vehicles", "Developers and funds that build data centers and power."),
    "hyperscaler": ("Hyperscalers", "Large platform companies that are also Nvidia customers."),
    "portfolio": ("Venture portfolio", "Smaller stakes in robotics, quantum, energy and biotech. Few have a disclosed size."),
}
# What kind of support it is. Each register type code maps to one kind.
HOW = {
    "own": ("Equity stakes", "Shares, warrants, conditional equity and fund interests.", ("EQ", "EQ-C", "EQ-SPV", "LP")),
    "credit": ("Guarantees and backstops", "Nvidia pays if a partner cannot: lease guarantees, capacity backstops, residual value support.", ("GU", "BK", "RV")),
    "rent": ("Capacity rental", "Nvidia rents GPU capacity from clouds that bought its chips.", ("LB",)),
    "lend": ("Lending", "Notes and loans to partners.", ("FC",)),
    "prepay": ("Supplier prepayments", "Advances that pay for supplier capacity before it is built.", ("PP",)),
}
HOW_OF = {code: key for key, (_, _, codes) in HOW.items() for code in codes}
DATE_KINDS = (("announced", "Announced"), ("signed", "Signed"), ("effective", "Effective"), ("filed", "First reported"))


def _load(name):
    return json.loads((PUBLISHED / name).read_text(encoding="utf-8"))


def _source(rel, evidence):
    """The most official source for a deal: an Nvidia release, then the partner's, then a filing."""
    ids = list((rel["amounts"].get("headline") or {}).get("evidence") or []) + list(rel.get("evidence") or [])
    best, best_rank = None, 99
    for i in ids:
        e = evidence.get(i)
        if not e or not e.get("url"):
            continue
        nvidia = e["publisher"].startswith("NVIDIA")
        if e["kind"] == "company_release":
            rank = 0 if nvidia else 1
        elif e["kind"] == "sec_filing":
            rank = 2 if nvidia else 3
        else:
            rank = 4
        if rank < best_rank:
            best, best_rank = e, rank
    if not best:
        return None
    pub = best["publisher"].replace(" Corporation", "").replace(", Inc.", "").replace(" Inc.", "")
    pub = "Nvidia" if pub.upper() == "NVIDIA" else pub
    label = {"company_release": f"{pub} release", "sec_filing": f"{pub} SEC filing"}.get(best["kind"], pub)
    return {"u": best.get("source_link") or best["url"], "l": label}


def build_data():
    summary = _load("summary.json")
    entities = {e["id"]: e for e in _load("entities.json")}
    evidence = {e["id"]: e for e in _load("evidence.json")}
    included = set(summary["included_ids"])
    totals = summary["totals"]

    deals = []
    for rel in _load("relationships.json"):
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
            "who": ent["cluster"], "how": HOW_OF[rel["type_primary"]],
            "kind": rel["labels"]["type"], "status": rel["labels"]["status"],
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
    assert {d["who"] for d in deals} <= set(WHO) and {d["how"] for d in deals} <= set(HOW)

    fresh = json.loads(FRESH.read_text(encoding="utf-8")) if FRESH.exists() else None
    return {
        "asOf": date_long(summary["data_as_of"]),
        "totals": {"f": totals["funded"], "c": committed_total, "k": totals["contingent_max"],
                   "kOff": totals["contingent_not_in_force"], "gross": totals["gross"],
                   "headline": totals["headline"], "count": totals["count"], "lowerBound": totals["lower_bound_count"]},
        "who": {k: {"name": v[0], "note": v[1]} for k, v in WHO.items()},
        "how": {k: {"name": v[0], "note": v[1]} for k, v in HOW.items()},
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
        "{{DATA}}": json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"),
    }
    for key, value in fills.items():
        page = page.replace(key, value)
    assert "{{" not in page, "unfilled placeholder in the overview template"
    return page


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "site" / "overview.html"))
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
        Path(args.fragment).write_text(render(data, "register.html"), encoding="utf-8")
        print(f"wrote {args.fragment}")


if __name__ == "__main__":
    main()
