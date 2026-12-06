"""Command line: demo, validate, check, report, rerate, normalize, savings, policy, rules.

Every command that reads data takes one folder holding sites.csv, accounts.csv, bills.csv,
tariffs.csv and weather.csv. The policy is --policy, else policy.toml in that folder, else
the built-in example policy.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from utility_audit import __version__
from utility_audit.analysis import CATEGORIES, Analysis, analyze
from utility_audit.demo import write_demo
from utility_audit.html_report import to_html
from utility_audit.loader import InputError, load
from utility_audit.policy import POLICY_TOML, Policy, PolicyError, load_policy
from utility_audit.reports import (
    findings_csv,
    normalize_csv,
    problems_csv,
    rerate_csv,
    savings_csv,
    to_json,
    to_text,
)
from utility_audit.rules import RULES


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="utility-audit", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"utility-audit {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("folder", help="folder with the input CSVs")
        sp.add_argument("--policy", help="policy TOML (default: folder/policy.toml, else the "
                        "built-in example)")
        sp.add_argument("-o", "--output", help="write to this file instead of stdout")

    d = sub.add_parser("demo", help="write the synthetic inputs and every output")
    d.add_argument("folder")
    d.add_argument("--inputs-only", action="store_true")
    common(sub.add_parser("validate", help="list unreadable rows as CSV, exit 1 if any"))
    c = sub.add_parser("check", help="list findings as CSV, exit 1 if any")
    common(c)
    c.add_argument("--rule", help="only this rule, such as UA001")
    r = sub.add_parser("report", help="the full report")
    common(r)
    r.add_argument("--format", choices=["text", "json", "html"], default="text")
    common(sub.add_parser("rerate", help="every bill re-rated against its tariff, as CSV"))
    common(sub.add_parser("normalize", help="weather fits per account, as CSV"))
    s = sub.add_parser("savings", help="the savings list as CSV")
    common(s)
    s.add_argument("--category", choices=list(CATEGORIES), help="only this category")
    po = sub.add_parser("policy", help="print the built-in example policy")
    po.add_argument("-o", "--output")
    sub.add_parser("rules", help="list the audit rules")
    return p


def _emit(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)


def _policy(args: argparse.Namespace) -> Policy:
    local = Path(args.folder) / "policy.toml"
    return load_policy(args.policy or (local if local.is_file() else None))


def _analysis(args: argparse.Namespace) -> Analysis:
    policy = _policy(args)
    return analyze(load(args.folder), policy)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "demo":
            files = write_demo(args.folder, args.inputs_only)
            print(f"wrote {len(files)} files under {args.folder}")
            return 0
        if args.cmd == "policy":
            _emit(POLICY_TOML, args.output)
            return 0
        if args.cmd == "rules":
            for r in RULES.values():
                print(f"{r.id}  {r.group:<8} {r.title} ({r.effect})")
            return 0
        if args.cmd == "check" and args.rule and args.rule.upper() not in RULES:
            print(f"error: unknown rule {args.rule}", file=sys.stderr)
            return 2
        if args.cmd == "validate":
            _policy(args)
            ds = load(args.folder)
            _emit(problems_csv(ds.problems), args.output)
            return 1 if ds.problems else 0
        an = _analysis(args)
        if args.cmd == "check":
            if args.rule:
                an.findings[:] = [f for f in an.findings if f.rule == args.rule.upper()]
            _emit(findings_csv(an), args.output)
            return 1 if an.findings else 0
        if args.cmd == "rerate":
            _emit(rerate_csv(an), args.output)
        elif args.cmd == "normalize":
            _emit(normalize_csv(an), args.output)
        elif args.cmd == "savings":
            if args.category:
                an.savings[:] = [r for r in an.savings if r["category"] == args.category]
            _emit(savings_csv(an), args.output)
        else:
            fmt = args.format
            _emit(to_html(an) if fmt == "html" else to_json(an) if fmt == "json"
                  else to_text(an), args.output)
        return 0
    except (InputError, PolicyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
