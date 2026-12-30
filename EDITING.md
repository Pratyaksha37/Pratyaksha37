# Editing your profile README

Everything you see is generated from `termcard.config.json` by `scripts/termcard.py`.
Never edit the SVGs in `assets/` by hand, they get overwritten.

## Change text (About, role, degree, banner title, contact)
1. Open `termcard.config.json` on GitHub (pencil icon) or locally.
2. Edit the value, e.g. `"title": "AI/ML ENGINEER"`, `"fields"`, `"about"`, `"contact"`.
3. Commit. The workflow notices the change and rebuilds every card within about a minute.

## Add or remove a skill
1. In `termcard.config.json`, add the name to a row under `"skills"`, e.g. `"cloud/devops": ["AWS", "Docker", "Kubernetes"]`.
2. Add its logo (optional): `python scripts/add_icon.py "Kubernetes" kubernetes`
   (second argument is the slug from https://simpleicons.org). Without a logo the chip is text only.
3. Commit `termcard.config.json` and `scripts/icons.json`.

## What updates by itself
Only the stats box (repos, contributions, active days, streak, merged PRs) refreshes, every 6 hours.
Run it now: Actions tab, "Update live stats", Run workflow. Tick "full" to rebuild every card.

## Preview locally
`python scripts/termcard.py` (uses the numbers in `stats.json`) or `python scripts/termcard.py --live` (needs `GH_TOKEN`).
