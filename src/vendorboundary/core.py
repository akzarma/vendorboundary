"""Review an explicitly supplied vendor inventory. No evidence is fetched or verified."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date

from ._input import InputError, ident, idlist, obj, seq, version

DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _date(value, location):
    if not isinstance(value, str) or not DATE.fullmatch(value):
        raise InputError(f"{location}: expected YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise InputError(f"{location}: invalid Gregorian date") from exc


def _policy(mapping):
    obj(
        mapping,
        "policy",
        (
            "schema_version",
            "id",
            "review_days",
            "baseline_evidence",
            "category_evidence",
        ),
    )
    version(mapping["schema_version"], "policy")
    policy_id = ident(mapping["id"], "policy.id")
    intervals = mapping["review_days"]
    specific = mapping["category_evidence"]
    if not isinstance(intervals, dict) or not 1 <= len(intervals) <= 128:
        raise InputError("policy.review_days: expected 1..128 tiers")
    for tier, duration in intervals.items():
        ident(tier, "tier")
        if type(duration) is not int or not 1 <= duration <= 36500:
            raise InputError("review_days: expected integer calendar days in 1..36500")
    if not isinstance(specific, dict) or len(specific) > 128:
        raise InputError(
            "policy.category_evidence: expected mapping of at most 128 categories"
        )
    specific = {
        ident(c, "category"): idlist(kinds, "category_evidence requirements")
        for c, kinds in specific.items()
    }
    baseline = idlist(
        mapping["baseline_evidence"], "policy.baseline_evidence", minimum=1
    )
    return policy_id, intervals, specific, baseline


def assess(policy: dict, inventory: dict, *, as_of: str) -> dict:
    """Return a deterministic JSON-compatible report, or raise InputError for an invalid schema.

    Policy is separate from the inventory. Missing evidence is reported, not silently
    treated as satisfied. Inputs are never mutated.
    """
    day = _date(as_of, "as_of")
    policy_id, intervals, specific, baseline = _policy(policy)
    obj(inventory, "inventory", ("schema_version", "vendors", "attestations"))
    version(inventory["schema_version"], "inventory")
    vendors = {}
    evidence = defaultdict(list)
    evidence_ids = set()
    for i, v in enumerate(
        seq(inventory["vendors"], "vendors", minimum=1, maximum=2000)
    ):
        pos = f"vendors[{i}]"
        obj(
            v,
            pos,
            ("id",),
            ("tier", "owner", "data_categories", "contract_end", "last_reviewed"),
        )
        vendor = ident(v["id"], f"{pos}.id")
        if vendor in vendors:
            raise InputError("vendors: duplicate vendor identifier")
        tier = None if v.get("tier") is None else ident(v["tier"], f"{pos}.tier")
        owner = None if v.get("owner") is None else ident(v["owner"], f"{pos}.owner")
        categories = (
            None
            if v.get("data_categories") is None
            else idlist(v["data_categories"], f"{pos}.data_categories")
        )
        end = (
            None
            if v.get("contract_end") is None
            else _date(v["contract_end"], f"{pos}.contract_end")
        )
        last = (
            None
            if v.get("last_reviewed") is None
            else _date(v["last_reviewed"], f"{pos}.last_reviewed")
        )
        vendors[vendor] = (tier, owner, categories, end, last)

    for i, a in enumerate(
        seq(inventory["attestations"], "attestations", maximum=10000)
    ):
        pos = f"attestations[{i}]"
        obj(
            a,
            pos,
            ("id", "vendor_id", "kind", "issued_on", "valid_through"),
            ("reference", "withdrawn_on"),
        )
        eid = ident(a["id"], f"{pos}.id")
        if eid in evidence_ids:
            raise InputError("attestations: duplicate evidence id")
        evidence_ids.add(eid)
        vendor = ident(a["vendor_id"], f"{pos}.vendor_id")
        kind = ident(a["kind"], f"{pos}.kind")
        start = _date(a["issued_on"], f"{pos}.issued_on")
        end = _date(a["valid_through"], f"{pos}.valid_through")
        withdrawn = (
            None
            if a.get("withdrawn_on") is None
            else _date(a["withdrawn_on"], f"{pos}.withdrawn_on")
        )
        if end < start or (withdrawn is not None and withdrawn < start):
            raise InputError(f"{pos}: invalid evidence date order")
        ref = (
            None
            if a.get("reference") is None
            else ident(a["reference"], f"{pos}.reference")
        )
        evidence[(vendor, kind)].append((eid, start, end, withdrawn, ref))

    rows, global_findings = [], []
    for (vendor, _), entries in evidence.items():
        if vendor not in vendors:
            global_findings.extend(
                {
                    "code": "UNLISTED_VENDOR_EVIDENCE",
                    "vendor_id": vendor,
                    "evidence_id": e[0],
                }
                for e in entries
            )
    requirements_evaluated = 0
    for vendor, (tier, owner, categories, contract_end, last_review) in sorted(
        vendors.items()
    ):
        findings, accepted = [], []
        if not owner:
            findings.append({"code": "MISSING_OWNER"})
        if not tier:
            findings.append({"code": "MISSING_TIER"})
        elif tier not in intervals:
            findings.append({"code": "UNKNOWN_TIER", "tier": tier})
        if last_review is None:
            findings.append({"code": "MISSING_REVIEW_DATE"})
        elif last_review > day:
            findings.append({"code": "REVIEW_DATE_IN_FUTURE"})
        elif tier in intervals and (day - last_review).days > intervals[tier]:
            findings.append(
                {
                    "code": "REVIEW_OVERDUE",
                    "days_overdue": (day - last_review).days - intervals[tier],
                }
            )
        if contract_end is None:
            findings.append({"code": "MISSING_CONTRACT_END"})
        elif contract_end < day:
            findings.append(
                {
                    "code": "CONTRACT_EXPIRED",
                    "days_since_end": (day - contract_end).days,
                }
            )

        expected = set(baseline)
        if categories is None:
            findings.append({"code": "MISSING_DATA_SCOPE"})
        else:
            for category in categories:
                if category not in specific:
                    findings.append(
                        {"code": "UNKNOWN_DATA_CATEGORY", "category": category}
                    )
                else:
                    expected.update(specific[category])
        requirements_evaluated += len(expected)
        if requirements_evaluated > 50_000:
            raise InputError(
                "inventory: more than 50,000 supplier/requirement checks; split the inventory into batches"
            )
        for kind in sorted(expected):
            counts, usable = Counter(), []
            for eid, start, end, withdrawn, ref in evidence.get((vendor, kind), ()):
                if start > day:
                    counts["future"] += 1
                elif withdrawn is not None and withdrawn <= day:
                    counts["withdrawn"] += 1
                elif end < day:
                    counts["expired"] += 1
                elif ref is None:
                    counts["missing_reference"] += 1
                else:
                    usable.append((eid, end))
            if not usable:
                findings.append(
                    {
                        "code": "NO_CURRENT_EVIDENCE",
                        "kind": kind,
                        "excluded": dict(sorted(counts.items())),
                    }
                )
            else:
                # Longest remaining validity; smallest ID breaks a tie. Never dereference a document.
                eid, end = min(usable, key=lambda x: (-x[1].toordinal(), x[0]))
                accepted.append(
                    {"kind": kind, "evidence_id": eid, "valid_through": end.isoformat()}
                )
        rows.append(
            {
                "vendor_id": vendor,
                "status": "review" if findings else "satisfied",
                "findings": findings,
                "supporting_evidence": accepted,
            }
        )

    return {
        "schema_version": 1,
        "policy_id": policy_id,
        "as_of": day.isoformat(),
        "status": "review"
        if any(r["findings"] for r in rows) or global_findings
        else "satisfied",
        "summary": {
            "vendors": len(rows),
            "vendors_needing_review": sum(bool(r["findings"]) for r in rows),
            "unlisted_evidence": len(global_findings),
        },
        "findings": sorted(
            global_findings, key=lambda x: (x["vendor_id"], x["evidence_id"])
        ),
        "vendors": rows,
    }
