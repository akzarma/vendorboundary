# Contributing

Small examples and counterexamples make the best issues. Use invented identifiers and dates; do not attach customer records or confidential documents. Describe the expected report and the control rule behind it.

For a pull request, work on a branch, include a regression test for each behaviour change and update the README if the JSON contract or exit codes change. No runtime dependencies are necessary. Run from the repository root:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
vendorboundary examples/policy.json examples/inventory.json --as-of 2026-03-04
```

Prefer small, deterministic changes that can be tested entirely offline. Changes must preserve the difference between incomplete evidence and malformed input. Use the private channel in [SECURITY.md](SECURITY.md) for security issues.
