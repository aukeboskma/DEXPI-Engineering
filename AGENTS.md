# Working in this repository

This repository contains the standalone DEXPI Engineering / P&ID converter for eventual Skipper integration. Both human and automated contributors use these rules.

## Git workflow
- Develop each feature or fix on a branch based on the latest main.
- Use small descriptive commits; create pull requests with scope, test evidence, and known limitations.
- Do not merge other contributors' work or force-push without explicit approval.
- Keep this document and README up to date; discuss larger changes via issues.

## Data boundary
- Keep all real drawings, plant identifiers, exports, PLC code, logs, database contents, and credentials outside Git. Only fictional examples and tests belong here, even while the repo is private.
- Never commit files generated from a real drawing. Use private offline working directories and review exported artifacts separately.
- Never write to a PLC, make runtime changes, or mark inferred topology approved automatically. Preserve source identifiers and revision provenance.
- Connections, valve states and flow direction are review proposals, not process authorisation.
- Check staged changes for private data and secrets before pushing.

## Quality gates
- Run `python -m unittest discover -s tests -v` with `.[dexpi]` installed before requesting review.
- Keep optional DEXPI validation and strict XML roundtrips in tests. No claimed validation beyond actual coverage.
- Add a regression test for new recognition rules or correction behavior.
- Keep the recognition engine, visual editor, and DEXPI adapter modular. Do not copy third-party project code or introduce licenses without review.
- Future editor correction files must be explicit, revision-bound proposals; validate on application to a new model, never silently change the original.
