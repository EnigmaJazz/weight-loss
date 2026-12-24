# Roadmap & Consolidated TODO

Snapshot: 2026-12-24. Governing product plan: `docs/strategy.md` (releases R0–R11, §838–1397).
This file consolidates `docs/backlog.md`, `docs/plans/*`, `docs/brainstorms/*` and repo state into one ordered list. Update it when an item ships.

## Where we are

| Release | Scope | Status |
|---|---|---|
| R0 | Skeleton, accounts, core logging | Shipped |
| R1 | Quests, XP, momentum, mood/habits, onboarding, Journey | Shipped (PRs #43–#51, quick check-in #68) |
| R2 | Achievements, World island, weekly objectives, collectibles, celebration queue | Shipped (r2-completion S1–S6, #64) |
| R2B | Per-user accent colour | Shipped (#67) |
| R2A | Island theme polish (Duolingo-style fox, 16 progressive plants, scenery, quest badges) | Shipped (PRs #69–#76) |
| R3 | Rules-based personalisation (scoring, rerolls, easy/challenge, planned rest, recovery quests) | In progress |
| R4–R11 | Health integrations, NL logging/AI, AI coach, world expansion, analytics, nutrition, social, maintenance | Not started |

## Now — close R2A

Done. The art pass shipped in PRs #69–#76. The plant mapping gate, the island smoke pins and this documentation update close the release.

## Next — housekeeping

- [ ] Decide what to do with `artifacts/` (smoke screenshots) and `odd/` (task documents): commit, gitignore, or delete (owner decision)

## Small follow-ups (deferred from shipped plans)

- [x] Quest-row "Check in" button that moves to the quick check-in card
- [x] Check-in history card on Journey (newest 10 moods and habits)
- [x] Browser theme-color follows the accent
- [ ] Per-accent favicon and manifest: static files, so this needs per-user routes (owner decision)

## Later — R3 rules-based personalisation (next release)

Scope per `docs/strategy.md` §1018. Requirements and open decisions D1–D7: `docs/brainstorms/2026-12-24-r3-personalisation-requirements.md`.

- [x] Draft R3 requirements
- [x] Decisions D1–D3: quest levels
- [x] Decision D5: planned rest
- [ ] Answer decisions D4, D6 and D7 (owner)
- [x] Quest scoring: relevance × preference × difficulty × novelty (`recommend.py`)
- [ ] Quest rerolls: one replacement a day exists; more is D4
- [x] Easy / challenge levels for the exercise quest (5, 10 or 20 minutes)
- [x] Planned rest days: at most 2 in any 7 days
- [ ] Recovery quests after missed days
- [x] Adaptation rules: 3 misses in a row give an easier level, 5 completions a harder one; rejected quests become less likely
- [ ] Coach screen surface (backlog "Coach + World screens (R3+)")

## Continuous / unscheduled

- [ ] Asset polish (R2A+): PWA icons, plant artwork, fox pose variants, favicon/metadata — does not gate any release
- [ ] Mascot personality pass: fox reaction states on milestones/streaks (World/Coach surfaces)

## Future releases (not yet planned)

R4 health integrations & auto-complete · R5 natural-language logging & AI summaries · R6 AI quest generation, coach, adaptive difficulty · R7 world expansion · R8 analytics & experiments · R9 nutrition expansion · R10 social · R11 maintenance & graduation. See `docs/strategy.md` §1068–1397 and the development order at §1399.
