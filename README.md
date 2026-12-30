# VendorBoundary

[![Tests](https://github.com/akzarma/vendorboundary/actions/workflows/test.yml/badge.svg)](https://github.com/akzarma/vendorboundary/actions/workflows/test.yml) [![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Review a third-party inventory against a policy you control. VendorBoundary answers a narrow question: **which suppliers are missing an owner, a current review, a contract end date, a defined data scope or a required piece of evidence?** It reads two local JSON files and returns a deterministic report. It never contacts suppliers or opens evidence links.

For example, a supplier may have a current service review but an expired privacy review. It should not be marked current just because one document is in date. Requirements here are per supplier: the baseline plus the obligations attached to that supplier’s data categories.

## Try it locally

Python 3.10+ and no runtime dependencies. Clone the repository and install it locally:

```sh
git clone https://github.com/akzarma/vendorboundary.git
cd vendorboundary
python -m venv .venv
. .venv/bin/activate
python -m pip install .
vendorboundary examples/policy.json examples/inventory.json --as-of 2026-03-04
```

The example shows one supplier with both required reviews. Its report lists the evidence IDs without disclosing their reference strings. For a useful failure, replace `examples/inventory.json` with `examples/needs-review.json`. The latter has no recorded owner and its privacy attestation expired the day before. The findings for that supplier are:

```json
[
  {"code": "MISSING_OWNER"},
  {"code": "NO_CURRENT_EVIDENCE", "kind": "privacy-review", "excluded": {"expired": 1}}
]
```

**Exit codes:** 0 = recorded obligations satisfied; 1 = findings to review; 2 = invalid input or arguments. JSON is on stdout; input errors are on stderr. No API credentials, discovery or network are needed to run it.

## Use it in your own process

```python
import json
from pathlib import Path
from vendorboundary import assess

policy = json.loads(Path("examples/policy.json").read_text())
inventory = json.loads(Path("examples/inventory.json").read_text())
report = assess(policy, inventory, as_of="2026-03-04")
for vendor in report["vendors"]:
    print(vendor["vendor_id"], vendor["status"])
```

`assess` does not mutate its inputs. It returns a JSON-compatible dictionary or raises `vendorboundary.InputError`. The installed command and `python -m vendorboundary` accept the same arguments.

## Input contract (schema version 1)

**Policy.** Supply `schema_version: 1`, a policy `id`, a `review_days` mapping from tier ID to maximum review age (1–36,500 calendar days), a nonempty `baseline_evidence` list, and a `category_evidence` mapping from each accepted data category to required evidence kinds. An empty list for a **known** category explicitly means no additional evidence. Keep these rules separate from the inventory they assess.

**Inventory.** Supply `schema_version: 1`, a nonempty `vendors` list and an `attestations` list (which may be empty).

| Supplier fields | Meaning |
|---|---|
| `id` | Required, unique, opaque supplier identifier |
| `owner`, `tier` | Accountable team or person ID and the selected policy tier |
| `data_categories` | Explicit list. `[]` means known empty scope; omitted or null means scope is unknown |
| `contract_end`, `last_reviewed` | Inclusive contract end and last completed review dates, or null/omitted if unknown |

Missing or unknown supplier attributes become review findings; a malformed value is an input error. A contract with no fixed end is intentionally flagged for manual review in this version. No dates are guessed.

| Attestation fields | Meaning |
|---|---|
| `id`, `vendor_id`, `kind` | Unique evidence ID, supplier ID, and evidence kind |
| `issued_on`, `valid_through` | Inclusive dates for this evidence |
| `withdrawn_on` | Optional date; the record no longer counts from this date |
| `reference` | Opaque internal document identifier, never fetched or returned. Omit/null when not recorded; it cannot then satisfy a requirement. |

All dates are calendar dates in `YYYY-MM-DD` format. Unknown fields, duplicate IDs and duplicate category entries are rejected. IDs are case-sensitive ASCII, 1–128 characters, beginning with an alphanumeric character; later characters can also be `_ . : @ / -`. Use opaque IDs rather than real names or URLs. A CLI input file is capped at 4 MiB. The review supports up to 2,000 suppliers, 10,000 attestations, 128 categories and 128 tiers. A batch can evaluate up to 50,000 supplier/requirement pairs; split larger inventories along supplier boundaries, including only evidence for that batch. Duplicate JSON object keys are invalid.

## What the report tells you

* Fixed `as_of` makes repeated reviews reproducible. A review exactly at the tier’s maximum age is still current. A contract or attestation is valid **through** its last day.
* Evidence is matched to supplier **and** required kind. A renewed record supersedes a stale one for the same requirement. Among usable records the report selects the latest validity end and breaks ties by smallest evidence ID. A missing requirement names the kind and explains why its records were excluded.
* An attestation referring to an unlisted supplier appears as a finding at the **inventory** level. The overall status can be `review` even if all listed suppliers have satisfied their obligations. Unknown categories or tiers cannot produce a clean result.
* This checks a supplied snapshot, not reality. It does not establish that the inventory contains every supplier, that dates or data classifications are truthful, or that a document genuinely supports its recorded kind. It does not discover vendors, inspect contracts, perform supplier security assessments or certify compliance. Minimise source fields, retain the original inventory securely and ask a human to review exceptions.

For the governance concepts behind supplier inventories, ownership and criticality, see the **GV.SC** category of the [NIST Cybersecurity Framework 2.0](https://doi.org/10.6028/NIST.CSWP.29). The example thresholds are illustrative, not NIST requirements.

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE).

## Related projects

Complementary, independent tools for financial engineering and security-control reviews:

- [LedgerProof](https://github.com/akzarma/ledgerproof) — settlement reconciliation and double-entry ledger checks.
- [PolicyProof](https://github.com/akzarma/policyproof) — review of change approval and separation-of-duties evidence.
- [PrivacyScope](https://github.com/akzarma/privacyscope) — schema-based data minimisation and retention.
- [RecoveryProof](https://github.com/akzarma/recoveryproof) — synthetic restore exercise evidence and recovery objectives.
- [IncidentEvidence](https://github.com/akzarma/incidentevidence) — incident claim, source and review tracking.

Each tool is independently installable. These are early open-source releases with synthetic examples, not audited production security products.
