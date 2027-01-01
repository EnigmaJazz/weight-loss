/* Thrivefox — pure display formatters shared by the SPA and tests.
 * Classic-script UMD: assigns `WeightFormat` on globalThis for the browser and
 * `module.exports` for node:test. static/index.html loads this BEFORE app.js. */
"use strict";
(function (global) {
  function fmt1(v) {
    return v == null ? "—" : Number(v).toFixed(1);
  }

  /** "82.5 kg (181.9 lb)" or "82.5 kg (13 st 0.4 lb)" from flat keys;
   * null-safe. displayUnit picks which imperial form follows kg: "lb" (total
   * pounds, the default) or "st-lb" (stones + pounds). In st-lb mode the
   * breakdown only appears when there is at least one whole stone — "0 st
   * 1.1 lb" would duplicate the lb already shown — so sub-stone values fall
   * back to total lb. */
  function weightLabel(kg, lb, stone, stoneLb, displayUnit) {
    if (kg == null) return "—";
    const stLbMode = displayUnit === "st-lb";
    const parts = [];
    parts.push(`${fmt1(kg)} kg`);
    if (stLbMode && stone != null && stoneLb != null && Math.round(stone) > 0) {
      parts.push(`${Math.round(stone)} st ${fmt1(stoneLb)} lb`);
    } else if (lb != null) {
      parts.push(`${fmt1(lb)} lb`);
    }
    return parts.length > 1 ? `${parts[0]} (${parts.slice(1).join("; ")})` : parts[0];
  }

  /** Summary rows use prefixed keys: prefix_kg, prefix_lb, prefix_stone, prefix_stone_lb. */
  function summaryLabel(o, prefix, displayUnit) {
    return weightLabel(o[`${prefix}_kg`], o[`${prefix}_lb`], o[`${prefix}_stone`], o[`${prefix}_stone_lb`], displayUnit);
  }

  /** The imperial form of one weight WITHOUT the kg prefix: "181.9 lb" in lb
   * mode, or "13 st 0.4 lb" in st-lb mode when there is at least one whole
   * stone (sub-stone values fall back to total lb, mirroring weightLabel).
   * Pure display helper for summary sub-lines; null lb -> "". */
  function weightImperial(lb, stone, stoneLb, displayUnit) {
    if (lb == null) return "";
    if (displayUnit === "st-lb" && stone != null && Math.round(stone) > 0) {
      return `${Math.round(stone)} st ${fmt1(stoneLb)} lb`;
    }
    return `${fmt1(lb)} lb`;
  }

  /** stone + lb -> kg. The exact international pound (1 lb = 0.45359237 kg),
   * inverse of units.py's KG_TO_LB = 2.2046226218. Null-safe, rounding-free
   * (raw value; display rounding is the SPA's job). */
  function stoneLbToKg(stone, lb) {
    if (stone == null || lb == null) return null;
    return (stone * 14 + lb) * 0.45359237;
  }

  /** ft + in -> cm (1 in = 2.54 cm exactly). Null-safe, rounding-free. */
  function ftInToCm(ft, inches) {
    if (ft == null || inches == null) return null;
    return (ft * 12 + inches) * 2.54;
  }

  /** API "YYYY-MM-DD" -> "DD/MM/YY" (zero-padded day/month, two-digit year).
   * Null-safe (missing date renders ""); a full timestamp or any other input
   * that starts with an ISO date is formatted from its date part, and
   * non-ISO input passes through unchanged so a contract violation surfaces
   * instead of crashing the UI. */
  function formatDate(isoDate) {
    if (isoDate == null) return "";
    const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(isoDate));
    if (!match) return String(isoDate);
    const [, year, month, day] = match;
    return `${day}/${month}/${String(year).slice(-2)}`;
  }

  /** "Your week, 21 to 27 December" for the Monday of a week. */
  function weekTitle(monday) {
    const start = new Date(`${monday}T00:00:00Z`);
    const end = new Date(start.getTime() + 6 * 86400000);
    const month = (d) => d.toLocaleDateString("en-GB", { month: "long", timeZone: "UTC" });
    const first = month(start) === month(end) ? "" : ` ${month(start)}`;
    return `Your week, ${start.getUTCDate()}${first} to ${end.getUTCDate()} ${month(end)}`;
  }

  /** Resolve a persisted unit preference; missing/empty falls back to the
   * project default (kg / cm) so the app opens in the user's format. */
  function unitPref(value, fallback) {
    return value === null || value === undefined || value === "" ? fallback : value;
  }

  /** The API returns entries newest-first (the history list shows them that
   * way); the chart reads left -> right in time, so it plots this reversed
   * copy — oldest on the left, newest on the right. Never mutates input. */
  function chronological(entries) {
    return entries.slice().reverse();
  }

  /** The Monday ("YYYY-MM-DD") of the ISO week an entry's date falls in. JS
   * lacks Python's date.isocalendar(), so compute it from the weekday: days
   * since Monday = (getDay() + 6) % 7, then subtract. Parsed as UTC so the
   * result is deterministic in every timezone. */
  function isoWeekStart(isoDate) {
    const [year, month, day] = String(isoDate).slice(0, 10).split("-").map(Number);
    const d = new Date(Date.UTC(year, month - 1, day));
    d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
    const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
    const dd = String(d.getUTCDate()).padStart(2, "0");
    return `${d.getUTCFullYear()}-${mm}-${dd}`;
  }

  /** Exercise entries -> total minutes per ISO week. Returns
   * [{ weekStart, minutes }] oldest -> newest; weekStart is the Monday of the
   * entry's ISO week. Input order is irrelevant and the input is never
   * mutated. */
  function exerciseMinutesPerWeek(entries) {
    const byWeek = new Map();
    for (const e of entries) {
      const weekStart = isoWeekStart(e.date);
      byWeek.set(weekStart, (byWeek.get(weekStart) || 0) + e.duration_min);
    }
    return [...byWeek.entries()]
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([weekStart, minutes]) => ({ weekStart, minutes }));
  }

  /** Meal entries -> total calories per calendar date. Returns
   * [{ date, calories }] oldest -> newest. The input is never mutated. */
  function caloriesPerDay(entries) {
    const byDay = new Map();
    for (const e of entries) {
      const date = String(e.date).slice(0, 10);
      byDay.set(date, (byDay.get(date) || 0) + e.calories);
    }
    return [...byDay.entries()]
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([date, calories]) => ({ date, calories }));
  }

  /** Target kg for a BMI at a height — mirrors units.weight_kg_from_bmi:
   * round(bmi*(h/100)**2, 1). None when either input is unset. Drives the
   * wizard's BMI-mode derived-weight hint, so it must match the server. */
  function weightKgFromBmi(bmi, heightCm) {
    if (bmi == null || heightCm == null) return null;
    const meters = heightCm / 100;
    return Math.round(bmi * meters * meters * 10) / 10;
  }

  /** BMI = kg / (m)^2 — mirrors units.calculate_bmi; None when the weight is
   * unset or the height is unset/non-positive. */
  function bmiFromKg(weightKg, heightCm) {
    if (weightKg == null || heightCm == null || heightCm <= 0) return null;
    const meters = heightCm / 100;
    return weightKg / (meters * meters);
  }

  /** Healthy BMI band (18.5-24.9) expressed in kg — mirrors
   * units.healthy_weight_range. [minKg, maxKg]; null when height is unset. */
  function healthyRange(heightCm) {
    if (heightCm == null) return null;
    const meters = heightCm / 100;
    return [
      Math.round(18.5 * meters * meters * 10) / 10,
      Math.round(24.9 * meters * meters * 10) / 10,
    ];
  }

  /** BMI bucket: underweight (<18.5), healthy (18.5-24.9), overweight (>=25)
   * — mirrors units.classify_bmi. Null input -> null. */
  function classifyBmi(bmi) {
    if (bmi == null) return null;
    if (bmi < 18.5) return "underweight";
    if (bmi <= 24.9) return "healthy";
    return "overweight";
  }

  /** Shared healthy-range hint used by the onboarding wizard AND the settings
   * goal form. targetStatus is the classification ("healthy" |
   * "underweight" | "overweight"): the API's summary.target_status when
   * available, otherwise classifyBmi() of the entered target. Returns null
   * when the healthy range is unknown (height unset); with a target it flags
   * under/overweight targets, without one it still surfaces the range. */
  function targetRangeHint(targetKg, healthyMinKg, healthyMaxKg, targetStatus) {
    if (healthyMinKg == null || healthyMaxKg == null) return null;
    const range = `${fmt1(healthyMinKg)}-${fmt1(healthyMaxKg)} kg`;
    if (targetKg == null || targetStatus == null) {
      return { outOfRange: false, status: null, message: `Healthy range: ${range}.` };
    }
    if (targetStatus === "underweight" || targetStatus === "overweight") {
      const side = targetStatus === "overweight" ? "above" : "below";
      return {
        outOfRange: true,
        status: targetStatus,
        message: `Target is ${side} the healthy range (${range}).`,
      };
    }
    return {
      outOfRange: false,
      status: "healthy",
      message: `Target is within the healthy range (${range}).`,
    };
  }

  /** Python's round(x, 4) — round half to even (banker's rounding). Mirrors
   * rewards.checkpoint_thresholds' `round(..., 4)` so threshold kg matches
   * the server. Private: not part of the public api surface. */
  function round4(value) {
    const factor = 10000;
    const scaled = value * factor;
    const floored = Math.floor(scaled);
    const frac = scaled - floored;
    if (frac < 0.5) return floored / factor;
    if (frac > 0.5) return (floored + 1) / factor;
    return (floored % 2 === 0 ? floored : floored + 1) / factor;
  }

  /** 0..1 goal progress: (baseline − current) / (baseline − target), clamped
   * to 0..1 so overshoot never exceeds 100% and weight gain floors at 0;
   * null when any input is missing OR baseline <= target (no loss goal). */
  function goalProgress(baseline, current, target) {
    if (baseline == null || current == null || target == null || baseline <= target) {
      return null;
    }
    const pct = (baseline - current) / (baseline - target);
    return Math.max(0, Math.min(1, pct));
  }

  /** Threshold kg per checkpoint — mirrors rewards.checkpoint_thresholds:
   * baseline − (p/100)·(baseline − target), banker's-rounded to 4dp, for p in
   * 10/25/50/75/100; [] when inputs are missing or target >= baseline. */
  function checkpointThresholds(baseline, target) {
    if (baseline == null || target == null || target >= baseline) return [];
    const totalLoss = baseline - target;
    return [10, 25, 50, 75, 100].map((percent) =>
      round4(baseline - (percent / 100) * totalLoss)
    );
  }

  /** kg -> {lb, stone, stoneLb} — mirrors units.kg_to_stone incl. the 14-lb
   * carry snap (a float epsilon a hair below an exact stone lands on the
   * whole stone, not "9 st 14 lb"). Raw values; display rounding is the
   * SPA's job. Null-safe. */
  function kgToImperial(kg) {
    if (kg == null) return null;
    const lb = kg * 2.2046226218;
    let stone = Math.floor(lb / 14);
    let stoneLb = lb - 14 * stone;
    if (stoneLb >= 14 - 1e-6) {
      stone += 1;
      stoneLb = 0.0;
    }
    return { lb, stone, stoneLb };
  }

  /** The milestone strip's next line: "Next: 50% at 90.0 kg (14 st 2.4 lb)"
   * from the raw threshold kg + display unit (same weightLabel path the
   * milestone dots use). The all-earned copy ("All checkpoints earned!") is
   * the caller's concern — it has no percent. Null-safe: missing percent or
   * kg -> "" (no goal data renders no next line). */
  function milestoneNextLabel(percent, kg, displayUnit) {
    if (percent == null || kg == null) return "";
    const imp = kgToImperial(kg);
    return `Next: ${percent}% at ${weightLabel(kg, imp.lb, imp.stone, imp.stoneLb, displayUnit)}`;
  }

  /** Achievements read-diff (design §Celebration): the keys newly present in
   * the earned-key set since the previous successful read. null/undefined
   * previous suppresses the first render; set subtraction ignores unchanged
   * and lost keys so only genuinely new unlocks are returned. Pure, no side
   * effects. */
  function newAchievementKeys(previous, current) {
    if (previous == null) return [];
    const prev = new Set(previous);
    return (current ?? []).filter((key) => !prev.has(key));
  }

  /** Confetti eligibility gate (design §Confetti): "fire" only when the
   * earned checkpoint count increased since the previous load; the first
   * render (null/undefined previous count) is always "suppress". Equal or
   * lower counts are also suppressed. */
  function shouldCelebrate(prevEarned, curEarned) {
    if (prevEarned == null) return "suppress";
    return curEarned > prevEarned ? "fire" : "suppress";
  }

  const SLEEP_MS = 12 * 3600 * 1000;

  /** True while the fox sleeps: from the bedtime ("22:00", or empty for never)
   * or from the moment that the user put it to bed (`sleptAt`), until the user
   * wakes it (`wokeAt`) or 12 hours are over. All moments are in milliseconds. */
  function foxAsleep({ bedtime, sleptAt, wokeAt, now }) {
    let start = sleptAt || 0;
    const [, hours, minutes] = /^(\d\d):(\d\d)$/.exec(bedtime ?? "") ?? [];
    if (hours) {
      const bed = new Date(now);
      bed.setHours(Number(hours), Number(minutes), 0, 0);
      if (bed.getTime() > now) bed.setDate(bed.getDate() - 1);
      start = Math.max(start, bed.getTime());
    }
    return start > (wokeAt || 0) && now - start < SLEEP_MS;
  }

  /** Resolve a three-state theme preference to a concrete light/dark choice.
   * An explicit light/dark pref always wins; "system" (or any unknown pref)
   * follows the OS color scheme via systemPref ("dark" | "light"); an
   * unavailable/null systemPref resolves to light (the no-JS default). */
  function resolveTheme(pref, systemPref) {
    if (pref === "dark") return "dark";
    if (pref === "light") return "light";
    return systemPref === "dark" ? "dark" : "light";
  }

  /** Resolve an accent colour preference to a known value.
   * Known colours: purple, teal, blue, green, orange. Green is the default.
   * Null, empty, or unknown values resolve to "green" (the default — no CSS
   * override needed). Pure mirror of the server-side accent validation.
   * Used by the SPA post-login (loadData/renderSettings/applyAccent); the
   * head FOUC bootstrap mirrors this logic inline (pinned by
   * tests/test_spa_gate.py) because format.js loads after first paint. */
  function resolveAccent(pref) {
    if (pref === "purple" || pref === "teal" || pref === "blue" ||
        pref === "green" || pref === "orange") {
      return pref;
    }
    return "green";
  }

  /* ---- XP level curve mirrors (r1-quests-xp S4a) ----
   * Pure mirrors of xp.py + constants.py (LEVEL_XP_PER_LEVEL/LEVEL_XP_STEP),
   * pinned by tests/frontend/xp.test.mjs against tests/test_xp.py so the XP
   * chip's level/progress can never drift from the backend (spec 'XP Summary
   * Chip and Mirrors'). The chip renders the backend's title directly — only
   * the numeric curve needs mirroring client-side. */
  const LEVEL_XP_PER_LEVEL = 100; // mirrors constants.LEVEL_XP_PER_LEVEL
  const LEVEL_XP_STEP = 50; // mirrors constants.LEVEL_XP_STEP

  /** Cumulative XP at which ``level`` starts — mirrors xp.threshold_for_level:
   * T(1) = 0 and T(L) = sum_{k=1}^{L-1} (100 + (k-1)*50), i.e. 25*(L-1)*(L+2).
   * The (L-1)*(L-2) product is always even, so the /2 division is exact. */
  function thresholdForLevel(level) {
    return (
      LEVEL_XP_PER_LEVEL * (level - 1) +
      (LEVEL_XP_STEP * (level - 1) * (level - 2)) / 2
    );
  }

  /** Greatest level L >= 1 whose start threshold is not above ``totalXp`` —
   * mirrors xp.level_from_xp: L = floor((isqrt(225 + 4*X) - 5) / 10), clamped
   * to at least 1. Math.sqrt of a perfect square is exact in IEEE 754, so
   * Math.floor(Math.sqrt(n)) equals Python's integer isqrt for every XP total
   * the app can reach (n < 2^52), keeping the 100/250/450 boundaries exact. */
  function levelFromXp(totalXp) {
    const root = Math.floor(Math.sqrt(225 + 4 * totalXp));
    return Math.max(1, Math.floor((root - 5) / 10));
  }

  /** (xpIntoNext, nextLevelAt) for ``totalXp`` — mirrors xp.level_progress:
   * XP earned into the current level and the absolute XP the next level
   * starts at (both derived from the threshold mirror above). */
  function xpIntoNext(totalXp) {
    const level = levelFromXp(totalXp);
    return {
      xpIntoNext: totalXp - thresholdForLevel(level),
      nextLevelAt: thresholdForLevel(level + 1),
    };
  }

  /* ---- World island stage bands (r2-world-xp-island S1) ----
   * Total XP where each stage begins — mirrors the LEVEL_TITLES bands from
   * the world-island-ui spec 'Five XP Stages': 1 Sprout 0-699, 2 Explorer
   * 700-2699, 3 Adventurer 2700-10449, 4 Champion 10450-23199, 5 Legend
   * 23200+. Pure numeric banding like the XP mirrors above; pinned by
   * tests/frontend/world.test.mjs against the spec boundary vectors. */
  const WORLD_STAGE_THRESHOLDS = [700, 2700, 10450, 23200];

  /** World island stage (1-5) for a total XP total. */
  function worldStage(totalXp) {
    return 1 + WORLD_STAGE_THRESHOLDS.filter((t) => totalXp >= t).length;
  }

  /** World stage-up confetti eligibility (game-appearance spec 'World stage
   * diff'): "fire" only when the stage strictly increased between consecutive
   * successfully rendered stages; first render (null/undefined previous), a
   * failed read (null/undefined current), an unchanged stage, and a lower
   * stage all "suppress". Mirrors shouldCelebrate's fire/suppress contract. */
  function stageChanged(previous, current) {
    if (previous == null || current == null) return "suppress";
    return current > previous ? "fire" : "suppress";
  }

  /* ---- Quest domain icons (r2-completion S1, spec 'Quest Icons' R1) ----
   * Decorative inline-SVG glyphs for the nine quest domains. Array-of-
   * ["domain", "svg"] pairs so the SPA gate test can regex-extract and
   * ast.literal_eval the exact literal (drift-guard mirror of the
   * EXERCISE_TYPES/HABIT_TYPES convention): the SVG strings stay simple —
   * no `]`, no backslashes, single-quoted attributes inside double-quoted
   * strings. Each icon is a Duolingo-style badge: a domain-coloured circle
   * (currentColor, set per domain by the .qi-<domain> token rule) with a
   * darker 3D lip and a white glyph; they are decorative (aria-hidden at the call site), never a
   * substitute for the domain text. */
  const QUEST_DOMAIN_ICONS = [
    ["exercise", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' class='qi qi-exercise'><circle cx='12' cy='13' r='10.5' fill='currentColor'/><circle class='qi-shade' cx='12' cy='13' r='10.5'/><circle cx='12' cy='11.5' r='10.5' fill='currentColor'/><ellipse class='qi-shine' cx='7.6' cy='6.4' rx='3.2' ry='1.8' transform='rotate(-35 7.6 6.4)'/><g transform='translate(5.4 4.9) scale(0.55)'><path class='qi-glyph' d='M13 2 4 13h6l-2 9 9-11h-6l2-9z'/></g></svg>"],
    ["nutrition", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' class='qi qi-nutrition'><circle cx='12' cy='13' r='10.5' fill='currentColor'/><circle class='qi-shade' cx='12' cy='13' r='10.5'/><circle cx='12' cy='11.5' r='10.5' fill='currentColor'/><ellipse class='qi-shine' cx='7.6' cy='6.4' rx='3.2' ry='1.8' transform='rotate(-35 7.6 6.4)'/><g transform='translate(5.4 4.9) scale(0.55)'><circle class='qi-glyph' cx='12' cy='13.5' r='8'/><path class='qi-glyph' d='M12 5.5c1.5-2.5 5-3 6.5-2-.5 2-2 3.5-4.5 3.5-1 0-1.8-.5-2-1.5z'/></g></svg>"],
    ["movement", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' class='qi qi-movement'><circle cx='12' cy='13' r='10.5' fill='currentColor'/><circle class='qi-shade' cx='12' cy='13' r='10.5'/><circle cx='12' cy='11.5' r='10.5' fill='currentColor'/><ellipse class='qi-shine' cx='7.6' cy='6.4' rx='3.2' ry='1.8' transform='rotate(-35 7.6 6.4)'/><g transform='translate(5.4 4.9) scale(0.55)'><ellipse class='qi-glyph' cx='7.5' cy='12.5' rx='3' ry='4.2'/><circle class='qi-glyph' cx='5.2' cy='6.6' r='1.2'/><circle class='qi-glyph' cx='7.6' cy='5.6' r='1.3'/><circle class='qi-glyph' cx='10' cy='6.6' r='1.2'/><ellipse class='qi-glyph' cx='16.5' cy='17' rx='3' ry='4.2'/><circle class='qi-glyph' cx='14.2' cy='11.1' r='1.2'/><circle class='qi-glyph' cx='16.6' cy='10.1' r='1.3'/><circle class='qi-glyph' cx='19' cy='11.1' r='1.2'/></g></svg>"],
    ["routine", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' class='qi qi-routine'><circle cx='12' cy='13' r='10.5' fill='currentColor'/><circle class='qi-shade' cx='12' cy='13' r='10.5'/><circle cx='12' cy='11.5' r='10.5' fill='currentColor'/><ellipse class='qi-shine' cx='7.6' cy='6.4' rx='3.2' ry='1.8' transform='rotate(-35 7.6 6.4)'/><g transform='translate(5.4 4.9) scale(0.55)'><rect class='qi-glyph-line' x='4' y='5' width='16' height='15' rx='2.5'/><path class='qi-glyph-line' d='M8 3v4M16 3v4M9 14l2.2 2.2L15.5 11'/></g></svg>"],
    ["wellbeing", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' class='qi qi-wellbeing'><circle cx='12' cy='13' r='10.5' fill='currentColor'/><circle class='qi-shade' cx='12' cy='13' r='10.5'/><circle cx='12' cy='11.5' r='10.5' fill='currentColor'/><ellipse class='qi-shine' cx='7.6' cy='6.4' rx='3.2' ry='1.8' transform='rotate(-35 7.6 6.4)'/><g transform='translate(5.4 4.9) scale(0.55)'><path class='qi-glyph' d='M12 20.5S4.8 16 3 12.1C1.4 8.6 3.4 4.5 7 4.5c2 0 3.6 1.1 4.5 2.7l.5.8.5-.8c.9-1.6 2.5-2.7 4.5-2.7 3.6 0 5.6 4.1 4 7.6C19.2 16 12 20.5 12 20.5z'/></g></svg>"],
    ["weight", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' class='qi qi-weight'><circle cx='12' cy='13' r='10.5' fill='currentColor'/><circle class='qi-shade' cx='12' cy='13' r='10.5'/><circle cx='12' cy='11.5' r='10.5' fill='currentColor'/><ellipse class='qi-shine' cx='7.6' cy='6.4' rx='3.2' ry='1.8' transform='rotate(-35 7.6 6.4)'/><g transform='translate(5.4 4.9) scale(0.55)'><path class='qi-glyph-line' d='M12 4v14M5 6.5h14M7.5 19h9'/><path class='qi-glyph' d='M5 6.5 2.5 12h5zM19 6.5l2.5 5.5h-5z'/></g></svg>"],
    ["strength", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' class='qi qi-strength'><circle cx='12' cy='13' r='10.5' fill='currentColor'/><circle class='qi-shade' cx='12' cy='13' r='10.5'/><circle cx='12' cy='11.5' r='10.5' fill='currentColor'/><ellipse class='qi-shine' cx='7.6' cy='6.4' rx='3.2' ry='1.8' transform='rotate(-35 7.6 6.4)'/><g transform='translate(5.4 4.9) scale(0.55)'><rect class='qi-glyph' x='5' y='10.5' width='14' height='3' rx='1'/><rect class='qi-glyph' x='3.5' y='7' width='3.5' height='10' rx='1.2'/><rect class='qi-glyph' x='17' y='7' width='3.5' height='10' rx='1.2'/><rect class='qi-glyph' x='1' y='9' width='2.5' height='6' rx='1'/><rect class='qi-glyph' x='20.5' y='9' width='2.5' height='6' rx='1'/></g></svg>"],
    ["sleep", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' class='qi qi-sleep'><circle cx='12' cy='13' r='10.5' fill='currentColor'/><circle class='qi-shade' cx='12' cy='13' r='10.5'/><circle cx='12' cy='11.5' r='10.5' fill='currentColor'/><ellipse class='qi-shine' cx='7.6' cy='6.4' rx='3.2' ry='1.8' transform='rotate(-35 7.6 6.4)'/><g transform='translate(5.4 4.9) scale(0.55)'><path class='qi-glyph' d='M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z'/><path class='qi-glyph' d='M18.5 3.5l.7 1.6 1.6.7-1.6.7-.7 1.6-.7-1.6-1.6-.7 1.6-.7.7-1.6z'/></g></svg>"],
    ["recovery", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' class='qi qi-recovery'><circle cx='12' cy='13' r='10.5' fill='currentColor'/><circle class='qi-shade' cx='12' cy='13' r='10.5'/><circle cx='12' cy='11.5' r='10.5' fill='currentColor'/><ellipse class='qi-shine' cx='7.6' cy='6.4' rx='3.2' ry='1.8' transform='rotate(-35 7.6 6.4)'/><g transform='translate(5.4 4.9) scale(0.55)'><path class='qi-glyph' d='M5 19C5 10 10 5 19 5c0 9-5 14-14 14z'/><path d='M5 19c3-6 7-10 12-12' fill='none' stroke='currentColor' stroke-width='1.8' stroke-linecap='round'/></g></svg>"],
  ];

  /** Resolve the decorative inline SVG for a quest domain by EXACT lookup
   * (spec 'Quest Icons' R1): the stored domain maps without translation or
   * aliasing, and an unknown domain throws instead of falling back — a
   * missing icon must fail loudly at render time, never substitute. */
  function iconForDomain(domain) {
    for (const [key, svg] of QUEST_DOMAIN_ICONS) {
      if (key === domain) return svg;
    }
    throw new Error(`Unknown quest domain: ${domain}`);
  }

  /* Celebration queue (S6): pure once-per-transition diffs + R18 priority.
   * First render (previous == null) and failed reads stay quiet; events are
   * plain serializable data in current order. */
  function questStatusChanged(previous, current) {
    if (previous == null) return [];
    const prev = Object.fromEntries(previous.map((q) => [q.id, q.status]));
    return (current ?? [])
      .filter((q) => q.id in prev && q.status === "done" && prev[q.id] !== "done")
      .map((q) => ({ questId: q.id }));
  }
  function weeklyMetDiff(previous, current) {
    if (previous == null) return [];
    const prev = new Set(previous);
    return (current ?? []).filter((goal) => !prev.has(goal)).map((goal) => ({ goal }));
  }
  function collectibleKeysetDiff(previous, current) {
    if (previous == null) return [];
    const prev = new Set(previous);
    return (current ?? []).filter((key) => !prev.has(key));
  }
  /** One reward for every quest that one refresh completed, or null when there
   * is none. The last quest of the day makes it the Great Day reward, which
   * counts the XP of every quest of the day. */
  function questReward(previous, current) {
    const done = new Set(questStatusChanged(previous, current).map((d) => d.questId));
    if (done.size === 0) return null;
    const greatDay = plantState(current).inBloom;
    const quests = greatDay ? current : current.filter((q) => done.has(q.id));
    return {
      type: "quest_done",
      titles: quests.map((q) => q.title),
      xp: quests.reduce((sum, q) => sum + q.xp_value, 0),
      done: current.filter((q) => q.status === "done").length,
      total: current.length,
      greatDay,
    };
  }
  /** The plants to draw on the island, in the order of the last stage: the ones
   * of this stage, and every earned one at any stage. */
  function islandPlants(stages, stage, earned) {
    return stages.at(-1).filter((key) => stages[stage - 1].includes(key) || earned.has(key));
  }
  /** What the full-screen reward shows for a finished quest, a new level or a
   * new collectible.
   * A streak of null (failed read) is left out. */
  function rewardScreen(ev, streak) {
    if (ev.type === "level_up") {
      return {
        tone: "gold",
        pose: "proud",
        title: `Level ${ev.to}!`,
        text: `Your title is ${ev.title}.`,
        stats: [["Total XP", ev.totalXp.toLocaleString("en-GB")], ["XP to next level", (ev.nextLevelAt - ev.totalXp).toLocaleString("en-GB")]],
      };
    }
    if (ev.type === "collectible_first_earn") {
      const many = ev.titles.length > 1;
      return {
        tone: "gold",
        pose: "cheer",
        title: many ? `${ev.titles.length} new collectibles!` : "New collectible!",
        text: `${ev.titles.join(", ")}. ${many ? "They grow" : "It grows"} on your island now.`,
        stats: [],
        plants: ev.keys,
      };
    }
    const stats = [[ev.greatDay ? "Quest XP" : "XP earned", `+${ev.xp}`]];
    if (ev.greatDay) stats.push(["Quests", `${ev.done} of ${ev.total}`]);
    if (streak != null) stats.push(["Day streak", String(streak)]);
    if (ev.greatDay) return { tone: "gold", pose: "cheer", title: "Great Day!", text: "Your plant is in full bloom. It grows on your island now.", stats };
    const several = ev.titles.length > 1;
    return { tone: "accent", pose: "thumb", title: several ? `${ev.titles.length} quests complete!` : "Quest complete!", text: ev.titles.join(" · "), stats };
  }
  const CELEBRATION_PRIORITY = { quest_done: 1, level_up: 2, collectible_first_earn: 3, achievement: 4, weekly_met: 5, new_record: 5, valley_level: 5, valley_visitor: 6 };
  /** The full-screen rewards come first. Six collectibles are also achievements,
   * and the reward of the collectible is then enough. */
  function enqueueCelebrations(events) {
    const shown = new Set((events ?? []).flatMap((ev) => (ev?.type === "collectible_first_earn" ? ev.keys : [])));
    return (events ?? [])
      .filter((ev) => ev && typeof ev.type === "string" && CELEBRATION_PRIORITY[ev.type] !== undefined)
      .filter((ev) => ev.type !== "achievement" || !shown.has(ev.key))
      .sort((a, b) => CELEBRATION_PRIORITY[a.type] - CELEBRATION_PRIORITY[b.type]);
  }

  /* ---- Personal records (R4) --------------------------------------------- */
  const RECORD_LABELS = {
    most_steps: "Most steps in a day",
    longest_workout: "Longest workout",
    best_exercise_week: "Most exercise in a week",
    longest_streak: "Longest streak",
  };
  function recordValue(record) {
    if (record.key === "most_steps") return `${record.value.toLocaleString("en-GB")} steps`;
    return record.key === "longest_streak" ? `${record.value} days` : `${record.value} min`;
  }
  /* The records that beat an earlier one. A record that only grows (today's
   * steps, this week, the current streak) keeps its date and stays quiet, and
   * so does a first record. */
  function newRecords(previous, current) {
    const prev = Object.fromEntries((previous ?? []).map((r) => [r.key, r]));
    return (current ?? []).filter((r) => {
      const old = prev[r.key];
      return old !== undefined && r.value > old.value && r.date !== old.date;
    });
  }

  /* ---- Check-in helpers (mood scale + habit quick-log) -------------------
   * Pure mirrors for the Today check-in card: HABIT_LABELS is the display
   * catalogue whose KEYS stay lockstep with the HABIT_TYPES literal in app.js
   * (the SPA catalogue location, pinned by the drift-guard gate) — the node
   * test parses app.js and pins this mirror against it. validateMood is the
   * client-side guard that rejects empty/0/6/non-integers before any POST. */
  const HABIT_LABELS = {
    water: "Water",
    fruit_veg: "Fruit & veg",
    home_cooked: "Home-cooked",
    sleep_routine: "Sleep routine",
  };

  /** Human-readable label for a habit type; unknown values fail loudly so a
   * catalogue drift surfaces at render time, never as an empty chip. */
  function habitLabel(type) {
    const label = HABIT_LABELS[type];
    if (!label) throw new Error(`Unknown habit type: ${type}`);
    return label;
  }

  /** Mood scale validation: only the integers 1..5 are valid (matches the
   * server contract). Numeric strings from the data-mood attribute are
   * accepted; empty, zero, six, and non-integers are rejected. */
  function validateMood(value) {
    if (value === "" || value == null) return false;
    const n = typeof value === "number" ? value : Number(value);
    return Number.isInteger(n) && n >= 1 && n <= 5;
  }

  // Same words as the aria-labels of the five mood buttons (index.html).
  const MOOD_LABELS = ["not great", "a bit low", "okay", "good", "great"];

  /** "Mood 2: a bit low" for a stored mood; fails loudly outside 1..5. */
  function moodLabel(value) {
    if (!validateMood(value)) throw new Error(`Unknown mood: ${value}`);
    return `Mood ${value}: ${MOOD_LABELS[Number(value) - 1]}`;
  }

  /** Mood and habit entries as one list of {kind, date, label, note}: newest
   * day first, then the entry logged last, at most `limit` rows. */
  function recentCheckins(moods, habits, limit) {
    const rows = [
      ...moods.map((e) => ({ kind: "mood", entry: e, label: moodLabel(e.mood), note: e.note ?? "" })),
      ...habits.map((e) => ({ kind: "habit", entry: e, label: habitLabel(e.habit_type), note: "" })),
    ];
    const sortKey = ({ entry }) => `${entry.date} ${entry.created_at}`;
    rows.sort((a, b) => (sortKey(a) < sortKey(b) ? 1 : sortKey(a) > sortKey(b) ? -1 : 0));
    return rows.slice(0, limit).map(({ kind, entry, label, note }) => ({ kind, date: entry.date, label, note }));
  }

  /* ---- the valley ----------------------------------------------------------- */
  /** What builds one place of the valley, and how far the next level is. */
  function valleyText(place, visitor) {
    const visit = visitor && (!place || visitor.place === place.key) ? ` ${visitor.name} visits today.` : "";
    if (!place) return `Each quest you finish builds one of these places. Tap a place to see more.${visit}`;
    const areas = place.domains.join(", ").replace(/, ([^,]*)$/, " and $1");
    const start = `${place.name}${place.level ? `, level ${place.level}` : ""}. It grows from ${areas} quests.`;
    if (place.next_at === null) return `${start} It is complete, and you built it with ${place.done} quests.${visit}`;
    const left = place.next_at - place.done;
    return `${start} ${left} more ${left === 1 ? "quest" : "quests"} until ${place.level ? `level ${place.level + 1}` : "you can see it"}.${visit}`;
  }

  /** One celebration for each place that has a higher level than at the last read. */
  function newValleyLevels(previous, current) {
    const before = new Map((previous ?? []).map(({ key, level }) => [key, level]));
    return current.filter(({ key, level }) => level > (before.get(key) ?? level)).map(({ key, name, level }) => ({ type: "valley_level", key, name, level }));
  }

  /** One message for each animal that came for the first time since the last read. */
  function newVisitors(previous, current) {
    if (!previous) return [];
    const met = new Set(previous.filter(({ seen_on }) => seen_on).map(({ key }) => key));
    return current.filter(({ key, seen_on }) => seen_on && !met.has(key)).map(({ key, name }) => ({ type: "valley_visitor", key, name }));
  }

  /* ---- the shop ------------------------------------------------------------- */
  /** The words on the button of one thing. `asked` is true after the first tap on a price. */
  function shopAction({ price, slot, owned, in_use }, acorns, asked) {
    if (owned && slot === "valley") return in_use ? "Put away" : "Put in the valley";
    if (owned) return in_use ? "Take off" : "Put on";
    if (acorns < price) return `${price - acorns} more ${price - acorns === 1 ? "acorn" : "acorns"}`;
    return asked ? `Yes, buy for ${price}` : `Buy for ${price}`;
  }

  /* ---- Today's plant ------------------------------------------------------- */
  /** Today's plant: each quest is one bud, in no order. Returns whether every
   * bud is open (a skipped quest blocks it, as in momentum.py), the fox's line
   * and the fox's pose. `note` is the first line of a light or quiet day. */
  function plantState(quests, note) {
    const open = quests.filter((q) => q.status === "open").length;
    const done = quests.filter((q) => q.status === "done").length;
    const inBloom = quests.length > 0 && done === quests.length;
    if (inBloom) return { inBloom, say: "Full bloom! It grows on your island now.", pose: "cheer" };
    if (open === 0) return { inBloom, say: "That is all for today. See you tomorrow!", pose: "wave" };
    if (open === quests.length) return { inBloom, say: note || `${open} buds today. Which one first?`, pose: "wave" };
    if (open === 1) return { inBloom, say: "One more bud to go!", pose: "thumb" };
    return { inBloom, say: done ? `${done} of ${quests.length} in bloom. Pick any bud!` : `${open} buds left. Pick any one!`, pose: "thumb" };
  }

  /** One press of a − or + button: never below one step, no float noise.
   * An empty or bad field counts as 0. */
  function stepValue(value, by) {
    const next = Math.round(((Number(value) || 0) + by) * 10) / 10;
    return Math.max(Math.abs(by), next);
  }

  /** Total pounds -> whole stone plus the rest, with one decimal, for the two
   * weight fields. The total is rounded first, so the rest never shows 14. */
  function stoneAndLb(totalLb) {
    const tenths = Math.round(totalLb * 10);
    return { stone: Math.floor(tenths / 140), lb: (tenths % 140) / 10 };
  }

  /** The size of a photo whose longer side is at most `most` pixels. */
  function fitWithin(width, height, most) {
    const scale = Math.min(1, most / Math.max(width, height));
    return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
  }

  /** Sound samples (-1 to 1) as 16-bit little-endian bytes, at most `most` samples. */
  function samplesToPcm(samples, most) {
    const count = Math.min(samples.length, most);
    const view = new DataView(new ArrayBuffer(count * 2));
    for (let i = 0; i < count; i += 1) {
      const value = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(i * 2, Math.round(value * 32767), true);
    }
    return view.buffer;
  }

  /** The text of the box with the spoken words after it. */
  function joinSpeech(text, spoken, most) {
    return [text.trim(), spoken].filter(Boolean).join(" ").slice(0, most);
  }

  /** Calories of the portions that the user ate. Printed calories are for one
   * portion; otherwise the ingredients are shared by the portions that the
   * recipe makes. null when a number is missing. */
  function recipeCalories(recipe, makes, eaten) {
    if (!(eaten > 0)) return null;
    if (recipe.printed_kcal) return Math.round(recipe.printed_kcal * eaten);
    if (!(makes > 0)) return null;
    const total = recipe.ingredients.reduce((sum, item) => sum + (recipeFood(item)?.kcal ?? 0), 0);
    return Math.max(1, Math.round((total / makes) * eaten));
  }

  /** The nutrients of the portions that the user ate, or null when they are not
   * known for all foods, because the total would be too low. Printed calories
   * hide the question about portions, so there the two readings must agree. */
  function recipeNutrients(recipe, makes, eaten) {
    if (!(makes > 0) || !(eaten > 0) || (recipe.printed_kcal && recipe.other_servings !== null)) return null;
    const foods = recipe.ingredients.map(recipeFood);
    const counted = foods.filter((food) => food?.grams);
    if (!counted.length || foods.includes(null) || counted.some((food) => !food.nutrients)) return null;
    const total = Object.fromEntries(NUTRIENTS.map(([key]) => [key, counted.reduce((sum, food) => sum + food.nutrients[key], 0)]));
    return scaleNutrients(total, eaten / makes);
  }

  /** The digits of a barcode, or null when the check digit is wrong. */
  function barcodeDigits(text) {
    const code = text.replace(/[\s-]/g, "");
    if (!/^[0-9]{8,14}$/.test(code)) return null;
    const sum = [...code].reverse().reduce((total, digit, i) => total + Number(digit) * (i % 2 ? 3 : 1), 0);
    return sum % 10 ? null : code;
  }

  const packetTitle = (food) => (food.brand && !food.name.toLowerCase().includes(food.brand.toLowerCase()) ? `${food.brand} ${food.name}` : food.name);

  /** The amounts that one press fills in. */
  function packetAmounts(food) {
    const { pack, serving, unit } = food;
    const amounts = [];
    // 100 often means that nobody typed a serving
    if (serving && serving !== pack && !(pack && serving === 100)) amounts.push(["One serving", serving]);
    if (pack) amounts.push(["Whole packet", pack], ["Half", Math.round(pack / 2)]);
    if (!amounts.length) amounts.push(["100", 100]);
    return amounts.map(([words, amount]) => ({ amount, text: words === "100" ? `100 ${unit}` : `${words} (${amount} ${unit})` }));
  }

  function packetCalories(food, eaten) {
    return eaten > 0 ? Math.max(1, Math.round((food.kcal * eaten) / 100)) : null;
  }

  const NUTRIENTS = [["protein", "protein"], ["fibre", "fibre"], ["carbs", "carbohydrate"], ["sugar", "sugar"], ["fat", "fat"], ["saturates", "saturated fat"], ["salt", "salt"]];

  /** All nutrients times a factor; null means that the value is not known. */
  const scaleNutrients = (nutrients, factor) => Object.fromEntries(NUTRIENTS.map(([key]) => [key, nutrients[key] === null ? null : Math.round(nutrients[key] * factor * 100) / 100]));

  /** The nutrients in the amount that the user ate, or null without an amount or a known value. */
  function packetNutrients(food, eaten) {
    if (!(eaten > 0) || NUTRIENTS.every(([key]) => food[key] === null)) return null;
    return scaleNutrients(food, eaten / 100);
  }

  /** The known nutrients in words. */
  function nutrientsText(nutrients) {
    const words = NUTRIENTS.filter(([key]) => nutrients && nutrients[key] !== null)
      .map(([key, word]) => `${word} ${fmt1(nutrients[key])} g`).join(", ");
    return words && `${words[0].toUpperCase()}${words.slice(1)}.`;
  }

  /** What stays of the nutrients of `source` ({ name, calories, nutrients }) when the
   * user changes the name or the calories. The server has the same rule for an edit
   * (nutrients.py): the same food with other calories is a different amount. */
  function keptNutrients(source, name, calories) {
    if (!source?.nutrients || !(calories > 0)) return null;
    if (calories === source.calories) return source.nutrients;
    const same = (text) => (text || "").trim().toLowerCase();
    return same(name) === same(source.name) ? scaleNutrients(source.nutrients, calories / source.calories) : null;
  }

  /** The lines about protein and fibre for the newest day (not after `today`) with a
   * known value. Each line says how many meals it counts, because a total without
   * the other meals is too low. */
  function dayNutrients(entries, today) {
    const known = (entry, key) => entry.nutrients !== null && entry.nutrients[key] !== null;
    const days = entries.filter((entry) => entry.date <= today && (known(entry, "protein") || known(entry, "fibre"))).map((entry) => entry.date);
    if (!days.length) return null;
    const date = days.sort().at(-1);
    const meals = entries.filter((entry) => entry.date === date);
    const lines = [["protein", "Protein"], ["fibre", "Fibre"]].map(([key, word]) => {
      const counted = meals.filter((entry) => known(entry, key));
      if (!counted.length) return null;
      const grams = Math.round(counted.reduce((sum, entry) => sum + entry.nutrients[key], 0));
      return { word, grams: `${grams} g`, from: `from ${counted.length} of ${meals.length} ${meals.length === 1 ? "meal" : "meals"}` };
    }).filter(Boolean);
    return { date, lines };
  }

  /** The food of the reading that the user chose; the first one until then. */
  function recipeFood(item) {
    return item.useOther ? item.other_food : item.food;
  }

  /** The words of one reading. The reader writes [?] where it cannot read. */
  function recipeText(text) {
    return text.replaceAll("[?]", "…");
  }

  /** What the user must know about a recipe before the calories are saved. */
  function recipeNotes(recipe) {
    const { printed_kcal: printed, other_printed_kcal: otherPrinted, servings, other_servings: otherServings, ingredients } = recipe;
    const notes = [printed
      ? `The recipe says ${printed} kcal for one portion.`
      : "This is an estimate from the ingredients. Check them below."];
    if (!recipe.read_twice) notes.push("I read this only once. Check the amounts.");
    if (printed) {
      if (otherPrinted != null) notes.push(otherPrinted ? `My second reading says ${otherPrinted} kcal. Check the recipe.` : "I saw this number in only one of two readings. Check the recipe.");
      return notes;
    }
    if (!servings && !otherServings) notes.push("How many portions does the recipe make?");
    else if (servings && otherServings) notes.push(`I read ${servings} portions, and then ${otherServings}. Check the recipe.`);
    else if (otherServings != null) notes.push("I saw the number of portions in only one of two readings. Check it.");
    const list = (items) => items.map(recipeText).join("; ");
    const once = ingredients.filter((item) => item.other === "").map((item) => item.text);
    if (once.length) notes.push(`I saw these in only one of two readings: ${list(once)}. Check them.`);
    const odd = ingredients.filter((item) => item.check_weight).map((item) => item.text);
    if (odd.length) notes.push(`Check the weight that I used for: ${list(odd)}.`);
    const uncounted = ingredients.filter((item) => recipeFood(item) && !recipeFood(item).grams).map((item) => recipeFood(item).name);
    if (uncounted.length) notes.push(`Not counted, because the recipe gives no amount: ${uncounted.join(", ")}.`);
    if (recipe.unused) notes.push(`I could not use ${recipe.unused} of the ingredients, so the number is too low.`);
    if (recipe.left_out.length) notes.push(`I did not count these lines. Are they ingredients? ${list(recipe.left_out)}.`);
    return notes;
  }

  /** The row on Today for a recipe photo: the text and the words of its two
   * buttons. "lost" means that the server no longer has the photo. */
  function recipeJobRow(state) {
    const again = { open: "Try again", drop: "Close" };
    switch (state) {
      case "reading":
        return { text: "I am reading your recipe. I will tell you when it is ready.", open: null, drop: "Stop" };
      case "ready":
        return { text: "Your recipe is ready.", open: "Check it", drop: "Delete" };
      case "nothing":
        return { text: "I found no recipe in your photo. Make sure that the ingredients are in it.", ...again };
      case "lost":
        return { text: "I no longer have your recipe. Please send the photo again.", ...again };
      default:
        return { text: "I could not read your recipe.", ...again };
    }
  }

  /** The API request that saves one checked card of "Tell the fox". `values`
   * holds the field values of the card, as strings, and `source` the saved meal of
   * the card (see keptNutrients). */
  function tellRequest(kind, values, source = null) {
    const { date } = values;
    switch (kind) {
      case "exercise":
        return { url: "/api/exercise", body: { date, exercise_type: values.exercise_type, duration_min: Number(values.duration_min) } };
      case "meal":
        return { url: "/api/meals", body: { date, calories: Number(values.calories), description: values.description.trim() || null, nutrients: keptNutrients(source, values.description, Number(values.calories)) } };
      case "weight": {
        const kg = "stone" in values ? stoneLbToKg(Number(values.stone), Number(values.lb)) : Number(values.weight_kg);
        return { url: "/api/weight", body: { date, weight_kg: kg } };
      }
      case "mood":
        return { url: "/api/mood", body: { date, mood: Number(values.mood) } };
      case "habit":
        return { url: "/api/habits", body: { date, habit_type: values.habit_type } };
      default:
        throw new Error(`Unknown entry kind: ${kind}`);
    }
  }

  /* ---- the coach (R6) ------------------------------------------------------ */
  /** What an offer of the coach does, in words. */
  function coachOfferText(offer) {
    if (offer.kind === "quiet") return "A quiet day: gentle quests only, and no exercise or weigh-in message.";
    return `${offer.old_title} → ${offer.title}`;
  }

  /** The request that accepts an offer. */
  function coachRequest(offer) {
    switch (offer.kind) {
      case "quiet":
        return { url: "/api/quiet-day", body: null };
      case "swap":
        return { url: `/api/quests/${offer.quest_id}/replace`, body: { key: offer.key } };
      case "level":
        return { url: `/api/quests/${offer.quest_id}/level`, body: { level: offer.level } };
      default:
        throw new Error(`Unknown offer: ${offer.kind}`);
    }
  }

  /* ---- Journey cards (interface redesign) --------------------------------- */
  /** Totals of `field` for the last `count` days, oldest first; `today` is the
   * last one. A day without an entry is 0. */
  function dailyTotals(entries, field, today, count) {
    const totals = new Map();
    for (const e of entries) {
      const date = String(e.date).slice(0, 10);
      totals.set(date, (totals.get(date) || 0) + e[field]);
    }
    const [year, month, day] = today.split("-").map(Number);
    return Array.from({ length: count }, (_, i) => {
      const date = new Date(Date.UTC(year, month - 1, day - count + 1 + i)).toISOString().slice(0, 10);
      return totals.get(date) || 0;
    });
  }

  /** Minutes of the entries in the ISO week of `today`. */
  function minutesThisWeek(entries, today) {
    const week = exerciseMinutesPerWeek(entries).find((w) => w.weekStart === isoWeekStart(today));
    return week ? week.minutes : 0;
  }

  /** Bars for a small card, in a 140 x 44 box. A 0 keeps a thin line. */
  function miniBars(values) {
    const max = Math.max(...values) || 1;
    const slot = 140 / values.length;
    return values.map((v, i) => {
      const height = Math.max(2, Math.round((v / max) * 44));
      return `<rect x="${(i * slot + slot * 0.15).toFixed(1)}" y="${44 - height}" width="${(slot * 0.7).toFixed(1)}" height="${height}" rx="3"/>`;
    }).join("");
  }

  /** A trend line for a small card, in the same box. One value is a flat line. */
  function miniLine(values) {
    if (!values.length) return "";
    const points = values.length === 1 ? [values[0], values[0]] : values;
    const min = Math.min(...points);
    const span = Math.max(...points) - min;
    const at = (v, i) => `${((i / (points.length - 1)) * 134 + 3).toFixed(1)},${span ? (40 - ((v - min) / span) * 36).toFixed(1) : "22.0"}`;
    return `<polyline points="${points.map(at).join(" ")}"/>`;
  }

  /** The line below the current weight: the change since the start. */
  function weightChange(lostKg) {
    if (lostKg == null) return "";
    const kg = fmt1(Math.abs(lostKg));
    if (kg === "0.0") return "same as at the start";
    return lostKg > 0 ? `${kg} kg lost` : `${kg} kg above the start`;
  }

  /* ---- Friends (R10) -------------------------------------------------------- */
  const amount = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

  /** The lines about a friend. Only good news: a zero is not shown, so a slow
   * day of a friend never stands out. */
  function friendLines(progress) {
    if (!progress) return ["Nothing to show at the moment."];
    const { level, title, quests_done: quests, plants, activity } = progress;
    const lines = [`Level ${level}, ${title}`];
    if (quests) lines.push(`${amount(quests, "quest")} finished today`);
    if (plants) lines.push(`${amount(plants, "plant")} from Great Days`);
    if (activity?.active_days) lines.push(`Exercise this week: ${amount(activity.active_days, "day")}, ${amount(activity.minutes, "minute")}`);
    return lines;
  }

  /** The words of the card for a meal that a friend sent. */
  function sharedMealText({ username, name, calories }) {
    return `${username} shared ${name ? `a meal: ${name}` : "a meal"}. One portion is about ${Math.round(calories)} kcal.`;
  }

  /** The friends who can get a meal: not the ones that the user paused. */
  const mealFriends = (friends) => friends.filter((friend) => !friend.mine.paused);

  const SHARED_PLANT_TEXT = [
    "The next quest that one of you finishes starts your plant.",
    "Your plant is a sprout.",
    "Your plant has new leaves.",
    "Your plant has buds.",
    "Your plant is in bloom!",
  ];

  function sharedPlantText({ stage, grown }) {
    const text = SHARED_PLANT_TEXT[stage];
    return grown ? `${text} You grew ${amount(grown, "plant")} together.` : text;
  }

  /** How far the next stage is. An empty pot already says it in sharedPlantText. */
  function sharedPlantNext({ stage, quests_left: left }) {
    if (left === null) return "A new plant starts on Monday.";
    return stage ? `${left} more ${left === 1 ? "quest" : "quests"} until the next stage.` : "";
  }

  /** The drawing of the shared plant, for the inside of a 60 x 80 viewBox. */
  function sharedPlantArt(stage) {
    const leaf = (x, y, side) => `<path class="garden-leaf" d="M${x} ${y}q${side * 4} -11 ${side * 16} -9q-3 11 ${side * -16} 9Z"/>`;
    const top = [68, 52, 34, 24, 24][stage];
    const buds = [[30, top], [16, top + 14], [44, top + 14]];
    const petals = [[0, -6], [5.7, -1.9], [3.5, 4.9], [-3.5, 4.9], [-5.7, -1.9]];
    return [
      stage > 0 ? `<path class="shared-stem" d="M30 66V${top}"/>` + leaf(30, 62, 1) + leaf(30, 62, -1) : "",
      stage > 1 ? leaf(30, 50, 1) + leaf(30, 50, -1) : "",
      stage > 2 ? `<path class="shared-stem" d="M30 52Q18 50 16 ${top + 14}M30 52Q42 50 44 ${top + 14}"/>` : "",
      stage === 3 ? buds.map(([x, y]) => `<ellipse class="garden-petal" cx="${x}" cy="${y}" rx="4" ry="6"/>`).join("") : "",
      stage === 4 ? buds.map(([x, y]) => `${petals.map(([dx, dy]) => `<circle class="garden-petal" cx="${x + dx}" cy="${y + dy}" r="4.6"/>`).join("")}<circle class="garden-heart" cx="${x}" cy="${y}" r="3.6"/>`).join("") : "",
      '<path class="garden-trunk" d="M12 78q4-14 18-14t18 14Z"/>',
    ].join("");
  }

  const api = { foxAsleep, islandPlants, valleyText, newValleyLevels, newVisitors, shopAction, friendLines, sharedMealText, mealFriends, sharedPlantText, sharedPlantNext, sharedPlantArt, samplesToPcm, joinSpeech, fitWithin, barcodeDigits, packetTitle, packetAmounts, packetCalories, packetNutrients, nutrientsText, keptNutrients, dayNutrients, recipeCalories, recipeNutrients, recipeFood, recipeText, recipeNotes, recipeJobRow, tellRequest, coachOfferText, coachRequest, MOOD_LABELS, dailyTotals, minutesThisWeek, miniBars, miniLine, weightChange, stepValue, stoneAndLb, fmt1, weightLabel, summaryLabel, weightImperial, stoneLbToKg, ftInToCm, formatDate, weekTitle, unitPref, chronological, exerciseMinutesPerWeek, caloriesPerDay, weightKgFromBmi, bmiFromKg, healthyRange, classifyBmi, targetRangeHint, goalProgress, checkpointThresholds, kgToImperial, milestoneNextLabel, newAchievementKeys, shouldCelebrate, resolveTheme, resolveAccent, thresholdForLevel, levelFromXp, xpIntoNext, worldStage, stageChanged, QUEST_DOMAIN_ICONS, iconForDomain, questStatusChanged, questReward, rewardScreen, weeklyMetDiff, collectibleKeysetDiff, enqueueCelebrations, HABIT_LABELS, habitLabel, validateMood, moodLabel, recentCheckins, RECORD_LABELS, recordValue, newRecords, plantState };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (global) global.WeightFormat = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
