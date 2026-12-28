# Working in this repository

This repository contains DEXPI Engineering. Both human and automated contributors use these rules.

## Git workflow
- Develop each feature or fix on a branch based on the latest main.
- Use small descriptive commits; create pull requests with scope, test evidence, and known limitations.
- Do not merge other contributors' work or force-push without explicit approval.
- Keep this document, README and CHANGELOG up to date.

## Data boundary
- Keep all real drawings, plant identifiers, exports, PLC code, logs, project files (`.dexpiproj`) and credentials outside Git. Only fictional examples and tests belong here.
- Never write to a PLC.
- Check staged changes for private data and secrets before pushing.

## Design rules (since 1.0.0)
- An edit by the user or the AI is saved immediately and is final. There are no proposals to apply afterwards.
- Every automatic repair records what was done, why and how certain it is, and can be reverted on its own.
- The editor and the AI use the same operations in `bewerken.py`.
- Connections, valve states and flow direction come from drawings; they are not process authorisation.

## Quality gates
- Run `pytest` with `.[dev]` installed before requesting review.
- Keep DEXPI validation in the tests. No claimed validation beyond actual coverage.
- Add a regression test for new recognition rules or repair behavior.
- Do not introduce third-party code or licenses without review.
