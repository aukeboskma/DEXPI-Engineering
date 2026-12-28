# DEXPI Engineering v0.9.0-beta.1 handoff

## Current checkpoint

PRs #13 through #18 are merged. The Windows beta is published.
Check branch codex/rule-roundtrip for the post-release designer fix.
Fetch origin/main and use a fresh branch for each small PR. Read AGENTS.md first.
Keep the UI, code and documentation in English. Never commit plant drawings,
derived previews, site rules, logs, or real identifiers. Use fictional tests.

## Verified

- Folder import > select drawing > Preview CAD > search for a tag or value.
  Select a result or click the lettering. The details show ATTRIB, tag, value,
  owning block handle and attribute handle. Click the block geometry to design
  a symbol. Export rules, load them in the wizard and import the folder.
- Regenerate previews to pick up the new handles. This change covers visible
  attributes attached to modelspace INSERTs. Shared nested definition geometry
  still selects its enclosing block. Invisible attributes have no clickable path.
- Headless Edge with a fictional preview passed search, attribute selection,
  disabled design on attributes, then direct clicks on the block and attribute.
  Regression suite on Python 3.12 with dexpi installed ran 119 tests, one skipped.
  Run `py -3.12 -m unittest discover -s tests -v`.
- Fresh previews of both private reference drawings passed an Edge spot check.
  On each sheet, a search result focused an attribute. After selecting its parent,
  a direct click on the lettering selected the attribute and disabled Design.
  This sampled one visible attribute per sheet. Full visual parity remains unverified.

- Tested both private drawings separately in headless Edge. For each, selected
  two nearby blocks as a test assembly, placed two trial ports, saved open and
  closed states, exported JSON and ran the wizard's import_folder backend.
  Reopened the saved project in Edge and compared the full rule. Repeated with
  a lowercase rule key and verified the second export matched without duplicates.
  These were workflow samples, not verified engineering assignments. Native
  file dialogs were not tested. No private fixtures are stored in this repo.
- Post-release checks passed 12 Node tests and 118 Python tests with one skip.

## Next small changes

1. Review graphical connection correction in the sheet editor. Test open ends,
   waypoints and port or pipe targets, including rejection of stale revisions.
2. Expose paginated connection geometry and open ends in mcp_server.py using
   corrections.projection. In a separate PR add dry-run proposal validation.
   Local Qwen integration is untested. Never auto-approve or mutate the source.
