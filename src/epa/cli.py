"""epa CLI.

    epa run e1                                   full CRD -> DTR -> attest -> PAS flow (rules filler)
    epa run e2 --edit pt_completed=true          clinician adds an answer before attesting
    epa run e3 --filler hybrid                   rules first, LLM for gaps (needs API key)
    epa run e1 --payer-url http://127.0.0.1:8090 call the payer over HTTP (python -m epa.http)
"""
from __future__ import annotations

import argparse

from .dtr import HybridFiller, LLMFiller, RulesFiller
from .provider import run_case

VALUE_KEYS = {"true": ("valueBoolean", True), "false": ("valueBoolean", False)}


def parse_edit(s: str) -> tuple[str, dict]:
    k, v = s.split("=", 1)
    if v.lower() in VALUE_KEYS:
        key, val = VALUE_KEYS[v.lower()]
    elif len(v) == 10 and v[4] == "-":
        key, val = "valueDate", v
    elif "." in v:
        key, val = "valueDecimal", float(v)
    else:
        key, val = "valueInteger", int(v)
    return k, {key: val}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="epa")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("case")
    r.add_argument("--filler", choices=["rules", "llm", "hybrid"], default="rules")
    r.add_argument("--provider", default="anthropic")
    r.add_argument("--model")
    r.add_argument("--payer-url")
    r.add_argument("--edit", action="append", default=[], help="clinician answer, e.g. pt_completed=true")
    args = ap.parse_args(argv)

    filler = RulesFiller()
    if args.filler != "rules":
        from .providers import get_provider

        llm = LLMFiller(get_provider(args.provider, args.model))
        filler = llm if args.filler == "llm" else HybridFiller(llm)
    payer = None
    if args.payer_url:
        from .http import PayerClient

        payer = PayerClient(args.payer_url)
    edits = dict(parse_edit(e) for e in args.edit) or None
    res = run_case(args.case, filler, payer, edits)
    print(f"Case {res.case_id}\n")
    for i, s in enumerate(res.steps, 1):
        print(f"{i}. {s}")
    print("\nDocumentation:")
    for a in res.answers:
        mark = "auto" if a["status"] == "filled" else "CLINICIAN"
        print(f"  [{mark:9}] {a['link_id']:<20} {a['value']!s:<12} {', '.join(a['evidence'])}  {a['reason']}")
    print(f"\nDecision: {res.decision.upper()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
