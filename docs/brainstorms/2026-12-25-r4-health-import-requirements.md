---
date: 2026-12-25
topic: r4-health-import
status: design approved; server part shipped (PR #84); Android connected; iPhone open
---

# R4 Health import — Requirements

## Summary

A phone sends its health data to the server, so daily use needs less manual entry (`docs/strategy.md`, RELEASE 4). The app is a web page and cannot read Health Connect or HealthKit. A separate export app on the phone does that.

Threat model: in scope are a leaked import key, data of one user that reaches another, repeated or broken payloads, and a very large body. Out of scope are a user who sends false data about themselves, and an attacker who controls the phone or the server.

## Rules

| Topic | Rule |
|---|---|
| Key | One per user, made on Me and shown once. The server stores only its hash. The key opens only `POST /api/health/import`. A new key stops the old one, also for an upload in progress. |
| Steps | Of records that overlap, only the longest counts. A growing total for today replaces the earlier one; a partial total never replaces a full day. A total can therefore be too low, but not too high. A record with the same id is an edit of that record, so it replaces it, also when it is shorter. A fraction of a step is dropped. |
| Sleep | Counts time asleep on the wake-up date. Of sessions that overlap, only the one with the most time asleep counts. |
| Workouts | Go to the exercise log, so they count for the exercise quest and the streak. At least 5 minutes. A repeat adds nothing. An edit or deletion by the user in the app always wins over the phone. |
| Same workout twice | A workout that overlaps another imported one is dropped. A workout that the user also logs by hand is not detected and counts twice. |
| Walk quest | 5,000 steps, 40 XP. Only for users with imported steps dated in the last 7 days. The user can also complete it by hand, as every quest, for example when the phone stayed at home. |
| Other quests | Steps and sleep are not log entries. They never complete another quest. A completed walk quest makes the day active, as every completed quest does. |
| Late data | An import also completes the open quests of yesterday, because the phone often sends the evening after midnight. |
| Bad records | One bad record is skipped and counted in the reply. The rest is stored. |

## Payload

`POST /api/health/import` with `Authorization: Bearer <key>`. The format is the JSON of [health-connect-webhook](https://github.com/mcnaveen/health-connect-webhook/blob/main/docs/webhook.md). Data types other than these are ignored:

```json
{
  "timezone": "Europe/London",
  "steps": [{"count": 5200, "start_time": "2026-12-25T00:00:00+00:00", "end_time": "2026-12-25T18:00:00+00:00"}],
  "sleep": [{"session_end_time": "2026-12-25T07:00:00+00:00", "duration_seconds": 27000, "stages": []}],
  "exercise": [{"type": "79", "start_time": "2026-12-25T09:00:00+00:00", "end_time": "2026-12-25T09:30:00+00:00", "metadata": {"id": "abc"}}],
  "deleted": [{"type": "exercise", "id": "abc"}]
}
```

A steps record can also be `{"date": "2026-12-25", "count": 5200}`. This is the simple form for an iOS Shortcut.

## Phone setup

**Android (Health Connect, HC Webhook from Google Play, or free as `app-foss-release.apk` from its GitHub releases).** Add the address from Me as a webhook, with the header `Authorization` and the value from Me. Select only Steps, Sleep and Exercise. Keep the Steps resolution at Daily, which counts a phone and a watch once.

**iPhone (Life Dashboard, on the App Store as "Health Data for Home Assistant", one payment, iOS 17 or later).** Add the address from Me as a webhook. Open that destination and add the custom header `Authorization` with the value from Me. Select Steps, Sleep and Exercise Sessions. Leave "Daily totals in payload" on and the Steps resolution at every record. The app sends after the iPhone is unlocked, because Apple Health is encrypted while it is locked.

Its [payload](https://github.com/owen282000/life-dashboard-companion-app-ios/blob/main/docs/webhook.md) differs from the one above: names for stages and workouts, `uuid` in place of `metadata.id`, `deleted_records`, and `daily_totals`. The steps of `daily_totals` replace the step records of that day. Time in bed is not sleep, so a night with only `in_bed` is skipped.

Sleep on an iPhone without a watch needs an app that writes it to Apple Health, such as Sleep Cycle.

## Not verified

- Real data from an iPhone. The parser follows the documentation and source code of the app.
- What Sleep Cycle writes to Apple Health, and whether its free version writes it.
- A night that is deleted in Apple Health stays here, because the app names the deleted stages and not the night.
