# DEXPI Engineering v0.9.0-beta.2 handoff

## Current checkpoint

PR #27 merged. Consecutive gap regression verified on both private drawings in
Edge with save, reload and apply on a copy. The reference row kept its two
outer endpoints and closed every internal gap. No crossing branches were added.

The beta.2 release branch includes #21 through #25. The gap proposal changes
from #22 needed a separate merge because the original base was a feature branch.
Combined local checks passed 15 Node and 122 Python tests with one skip.
Both private drawings passed save and reload of a join and a branch plus
batch gap proposals. Check stale revisions next, then continue with MCP.
Fetch origin/main and use a fresh branch for each small PR. Read AGENTS.md first.
Keep the UI, code and documentation in English. Never commit plant drawings,
derived previews, site rules, logs, or real identifiers. Use fictional tests.

## Model Editor

Open Import DXF folder > Model Editor without selecting a drawing. Load rules
first for a custom library. Copy a model under a CAD block name, edit local
port coordinates, media and valve groups, then Update diagram. Save library as
writes a local JSON file. Apply to wizard updates the pending import. Reimport
to rebuild the model. The diagram shows local ports, not exact CAD geometry.
Use Symbol Designer to place ports on actual CAD blocks including pumps.

## Import tuning

The two optional DXF recognition keys are documented in README. Older releases
ignore these keys. Test with fictional fixtures and keep private rules external.
Review proposed crossing joins and unresolved tags before downstream use.

## Equipment and port media

Choose Tank for large block references. Set each port medium from the configured
pipe layers or leave it inferred. Separate media may meet at different valve ports.
Loose outlines require a separate reviewed rule. Check routes
separately before assuming that fluid can pass through a valve.

## Standalone tag recognition

The Model Editor PR was refreshed against main to resolve a handoff conflict.
Check its live merge status. Optional text_tag_rules are described in README.
Regenerate the project with a local library. Inspect review_text_tag findings,
object tag_source handles and unassigned_text_tag entries. A geometric match is
a draft association, not proof of identity. Never commit private match tables.
The next review should focus on crowded groups and independent human checks.

## Interactive medium transitions

Route tracing defaults to one medium. Select a different End medium to trace
through declared internal connections in a selected state. Saved route checks
and replay remain single-medium. The mixed-media regression checks both open
and closed valve positions. No direct joining of different pipe media is allowed.

## Loose tank candidates after beta.2

In a fresh preview, search for TANK CANDIDATE. Verify the highlighted geometry,
open Symbol Designer, place ports and export rules. Reimport to create draft
tank objects. Matching uses the layer, width, height and base profile. Inspect
all matches for false positives. A rule applies to every matching outline.
Original source handles are retained. The lower left corner is the local origin.

The detector accepts upright, coplanar LINE entities on one layer with a level
rim, two equal walls and a closed base or two inward feet. Height must exceed
width and be at most five times the width. Coordinates are rounded to 0.001
drawing units. Curved, rotated and fragmented walls are outside this first pass.

Edge checks on the two original private drawings found one unverified outline
and none respectively. In disposable copies, exploding known tank inserts let
us verify all eight target shapes through port placement, rule export and
reimport. Trial ports are not approved nozzle locations. A synthetic regression
also checks the pipe endpoint, bounds, translation and ignored layers.
Local checks passed 15 Node and 124 Python tests, with one Python skip.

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
  closed states, exported JSON and invoked the desktop wizard buttons through Open project.
  Reopened the saved project in Edge and compared the full rule. Repeated with
  a lowercase rule key and verified the second export matched without duplicates.
  These were workflow samples, not verified engineering assignments. File choices and confirmation responses
  were supplied automatically. Native dialogs were not tested. No private fixtures are stored in this repo.
- Post-release checks passed 13 Node tests and 118 Python tests with one skip.

- Undo waypoint removes the last pending bend without changing recorded proposals.
  A fictional editor regression verifies the earlier bend, port target and note survive.

## Layer exclusions

Select a drawing row, choose Exclude layers, select unwanted names and Apply
exclusions. Preview again or reimport. Exclusions apply across the folder,
including tags and mapped pipes. Loading another rules file replaces this list.

## Next small changes

1. Verify pipe targets and open ends in the sheet editor. Check proposal export,
   reimport and rejection of stale revisions.
2. Expose paginated connection geometry and open ends in mcp_server.py using
   corrections.projection. In a separate PR add dry-run proposal validation.
   Local Qwen integration is untested. Never auto-approve or mutate the source.

## Quick connections

Branch codex/quick-connect builds on codex/undo-waypoint. Select two markers
or a marker and a pipe interior, then Add. Only intentional opens require notes.
On each private drawing, Edge saved an open join and a pipe branch together,
reloaded identical JSON and passed Python apply on a copy. Tests used sample
targets and dispatched DOM clicks, not verified process assignments.

## Gap proposals

Set Max gap in drawing units and use Propose gap joins before selecting an end.
Only unique facing horizontal or vertical ends of the same known medium qualify.
Review each proposed join. Unrecognized equipment may occupy a gap. Both ends of an intermediate segment may join distinct open ends. Splits and
port edits remain exclusive. The default gap is five drawing units. Crossings are not converted to branches.

## Object connections

Select an open end and click a recognized object path or its tag. Choose a port
if needed, then Add. Only free DXF ports with no assigned medium may inherit
the pipe medium through an explicit proposal. Previously generated review
files need regeneration to include handle ownership and inference metadata.
