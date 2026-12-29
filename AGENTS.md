# Notes for AI agents

A personal NYC Restaurant Week site, updated every season. `README.md` has the steps. These are the owner's principles.

**Make each season cheap**
- Scripts do the work; AI handles only restaurants that are new, changed, failing or odd. `scripts/update.py` runs everything and lists those in `NEEDS-ATTENTION.md`.
- Keep last season's answers and test them again. Do not research them from scratch.
- Fix the script when a problem affects many restaurants. For a single one, a hard-coded fix is fine: put it in `overrides.json` with a reason.
- Keep results, and what they were based on, in the repo so a script can tell when they are out of date.
- Nothing season-specific in code. Dates go in `season.json`, reviews in `reviews.json`.

**Rate the deal, not the restaurant**
- "Worth booking" needs a sourced reason to go that week rather than any other. Awards and general praise do not count.

**Be clear and honest**
- Link a source for every claim, and label anything from an earlier season.
- Keep pages simple. Write "AI", never "we", for work AI did.
- Respect sites that block AI. Paraphrase sources.

**Keep GitHub current**
- Commit and push finished work. Pushing to `main` deploys the public site, so run lint, tests and the build first, never force-push, and check the deployment after.
