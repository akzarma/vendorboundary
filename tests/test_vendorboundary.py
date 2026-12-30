import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from vendorboundary import InputError, assess

EX = Path(__file__).resolve().parents[1] / "examples"
AT = "2026-03-04"


class Review(unittest.TestCase):
    def setUp(self):
        self.p = json.loads((EX / "policy.json").read_text())
        self.inv = json.loads((EX / "inventory.json").read_text())
        self.v = self.inv["vendors"][0]
        self.e = self.inv["attestations"][0]

    def report(self, when=AT):
        return assess(self.p, self.inv, as_of=when)

    def findings(self):
        return self.report()["vendors"][0]["findings"]

    def test_sample(self):
        original = copy.deepcopy(self.inv)
        self.assertEqual(self.report()["status"], "satisfied")
        self.assertEqual(self.inv, original)
        self.assertNotIn("review/001", json.dumps(self.report()))

    def test_stable_order(self):
        self.inv["vendors"].append({"id": "vendor-99"})
        original = self.report()
        self.inv["vendors"].reverse()
        self.inv["attestations"].reverse()
        self.assertEqual(self.report(), original)

    def test_missing_information(self):
        self.inv["vendors"][0] = {"id": "vendor-01"}
        self.assertEqual(
            {f["code"] for f in self.findings()},
            {
                "MISSING_TIER",
                "MISSING_OWNER",
                "MISSING_DATA_SCOPE",
                "MISSING_CONTRACT_END",
                "MISSING_REVIEW_DATE",
            },
        )

    def test_unknown_policy_terms(self):
        self.v.update(tier="new", data_categories=["not-classified"])
        self.assertEqual(
            {f["code"] for f in self.findings()},
            {"UNKNOWN_TIER", "UNKNOWN_DATA_CATEGORY"},
        )

    def test_explicit_empty_scope_keeps_baseline(self):
        self.v["data_categories"] = []
        self.inv["attestations"] = []
        self.assertEqual(
            self.findings(),
            [{"code": "NO_CURRENT_EVIDENCE", "kind": "service-review", "excluded": {}}],
        )

    def test_expiry_inclusive(self):
        self.e["valid_through"] = self.v["contract_end"] = AT
        self.assertEqual(self.report()["status"], "satisfied")
        self.assertEqual(
            {x["code"] for x in self.report("2026-03-05")["vendors"][0]["findings"]},
            {"NO_CURRENT_EVIDENCE", "CONTRACT_EXPIRED"},
        )

    def test_exact_review_age(self):
        self.p["review_days"]["critical"] = 31
        self.assertEqual(self.report()["status"], "satisfied")
        self.assertEqual(
            self.report("2026-03-05")["vendors"][0]["findings"],
            [{"code": "REVIEW_OVERDUE", "days_overdue": 1}],
        )

    def test_future_review(self):
        self.v["last_reviewed"] = "2026-03-05"
        self.assertEqual(self.findings(), [{"code": "REVIEW_DATE_IN_FUTURE"}])

    def test_future_attestation(self):
        self.e["issued_on"] = "2026-03-05"
        self.assertEqual(self.findings()[0]["excluded"], {"future": 1})

    def test_withdrawal(self):
        self.e["withdrawn_on"] = AT
        self.assertEqual(self.findings()[0]["excluded"], {"withdrawn": 1})
        self.assertEqual(self.report("2026-03-03")["status"], "satisfied")

    def test_require_document_reference(self):
        self.e.pop("reference")
        self.assertEqual(self.findings()[0]["excluded"], {"missing_reference": 1})

    def test_renewal_witness(self):
        self.inv["attestations"].extend(
            [
                dict(self.e, id="01-new", valid_through="2026-10-31"),
                dict(self.e, id="02-new", valid_through="2026-10-31"),
            ]
        )
        self.e["valid_through"] = "2026-03-03"
        self.assertEqual(self.report()["status"], "satisfied")
        self.assertEqual(
            self.report()["vendors"][0]["supporting_evidence"][1]["evidence_id"],
            "01-new",
        )

    def test_unlisted_vendor_does_not_cover_listed_vendor(self):
        self.e["vendor_id"] = "unlisted-02"
        result = self.report()
        self.assertEqual(
            result["summary"],
            {"vendors": 1, "vendors_needing_review": 1, "unlisted_evidence": 1},
        )
        self.assertEqual(
            result["findings"],
            [
                {
                    "code": "UNLISTED_VENDOR_EVIDENCE",
                    "vendor_id": "unlisted-02",
                    "evidence_id": "evidence-01",
                }
            ],
        )

    def test_same_kind_required_by_multiple_scopes(self):
        self.p["category_evidence"]["public"] = ["privacy-review", "service-review"]
        self.v["data_categories"].append("public")
        self.assertEqual(len(self.report()["vendors"][0]["supporting_evidence"]), 2)

    def test_expanded_requirement_limit(self):
        self.p["baseline_evidence"] = [f"obligation-{n}" for n in range(128)]
        self.inv["vendors"] = [dict(self.v, id=f"v{n}") for n in range(400)]
        with self.assertRaisesRegex(InputError, "50,000"):
            self.report()

    def test_inventory_cannot_be_vacuously_clear(self):
        self.inv["vendors"] = []
        with self.assertRaises(InputError):
            self.report()

    def test_duplicate_ids(self):
        self.inv["vendors"].append(self.v)
        with self.assertRaises(InputError):
            self.report()
        self.inv["vendors"].pop()
        self.inv["attestations"].append(self.e)
        with self.assertRaises(InputError):
            self.report()

    def test_schema_version_and_extra_keys(self):
        self.p["schema_version"] = True
        with self.assertRaises(InputError):
            self.report()
        self.p["schema_version"] = 1
        self.v["last_reveiwed"] = AT
        with self.assertRaises(InputError):
            self.report()

    def test_policy_limits(self):
        for bad in (0, -1, True, 36501, "90"):
            self.p["review_days"]["critical"] = bad
            with self.assertRaises(InputError):
                self.report()
        self.p["review_days"]["critical"] = 31
        self.p["baseline_evidence"] = []
        with self.assertRaises(InputError):
            self.report()

    def test_invalid_dates(self):
        for bad in ("2026-02-31", "2026-2-03", "tomorrow", 1):
            with self.assertRaises(InputError):
                self.report(bad)
        self.e["valid_through"] = "2025-01-01"
        with self.assertRaises(InputError):
            self.report()

    def test_incomplete_evidence_does_not_hide_existing_issue(self):
        self.v["owner"] = None
        self.inv["attestations"] = []
        self.assertEqual(len(self.findings()), 3)

    def cli(self, file):
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "vendorboundary",
                str(EX / "policy.json"),
                str(file),
                "--as-of",
                AT,
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_cli_examples(self):
        for name, code in [("inventory.json", 0), ("needs-review.json", 1)]:
            p = self.cli(EX / name)
            self.assertEqual(p.returncode, code, p.stderr)
            self.assertEqual(json.loads(p.stdout)["as_of"], AT)

    def test_cli_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "input.json"
            for data in [
                b'{"id":1,"id":2}',
                b'{"x":Infinity}',
                b"[",
                b"\xff",
                b" " * ((4 << 20) + 1),
            ]:
                f.write_bytes(data)
                p = self.cli(f)
                self.assertEqual(p.returncode, 2)
                self.assertEqual(p.stdout, "")
                self.assertIn("invalid input:", p.stderr)
            self.assertEqual(self.cli(Path(d) / "missing").returncode, 2)
