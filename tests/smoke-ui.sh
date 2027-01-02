#!/usr/bin/env bash
# smoke-ui.sh — Browser smoke test for the Thrivefox SPA.
#
# Drives the real browser UI via playwright-cli (installed globally, skill at
# ~/.claude/skills/playwright-cli). Verifies the full user loop:
#   gate shown unauthenticated -> register a fresh account -> tracker loads
#   -> kg entry + st/lb (unit-toggle) entry -> me/BMI -> rewards ->
#   today quests card + XP chip -> logout returns to the gate. The tracker is
#   tabbed, so Journey/World/Me assertions click their tab first.
#
# NOTE: this registers a fresh account and writes test weight entries into the
# target app's database. Point it at a scratch instance (WEIGHT_LOSS_DB tmp)
# if you don't want that.
#
# Usage:
#   tests/smoke-ui.sh [BASE_URL]        # default http://localhost:8000
#
# Exit 0 on pass, 1 on any failed assertion.
set -u

BASE_URL="${1:-http://localhost:8000}"
# Browser selection: system Chrome when present (CI runners have it),
# else the bundled Playwright Chromium (local dev machines).
# Override with SMOKE_BROWSER=chromium|chrome|firefox|webkit.
if [ -n "${SMOKE_BROWSER:-}" ]; then
  BROWSER="$SMOKE_BROWSER"
elif command -v google-chrome >/dev/null 2>&1 || [ -x /usr/bin/google-chrome ]; then
  BROWSER=chrome
else
  BROWSER=chromium
fi
TEST_WEIGHT="88.8"
TEST_DATE="$(date +%F)"
ST_DATE="$(date -d "yesterday" +%F 2>/dev/null || date -v-1d +%F)"
# Fresh unique account per run, so reruns against a persistent DB don't 409.
TEST_USER="smoke$(date +%s)"
TEST_PASSWORD="password123"
# The server under test must run with the same WEIGHT_LOSS_INVITE_CODE.
TEST_INVITE="${WEIGHT_LOSS_INVITE_CODE:-smoke-invite}"
TEST_EMAIL="${TEST_USER}@example.com"
PASS=0
FAIL=0
declare -a FAILED_STEPS=()

# ---- helpers ---------------------------------------------------------------

step_ok()   { PASS=$((PASS+1)); echo "  ✔ $1"; }
step_fail() { FAIL=$((FAIL+1)); FAILED_STEPS+=("$1"); echo "  ✘ $1"; }

# assert a substring appears in the live page: args = <step name> <needle>
assert_find() {
  local name="$1"; shift
  local needle="$1"; shift
  local out
  out="$(playwright-cli find --regex "/${needle}/i" 2>&1)"
  if printf '%s' "$out" | grep -qi "$needle"; then
    step_ok "$name"
  else
    step_fail "$name"
    echo "      (find '$needle' produced: ${out:0:200})"
  fi
}

# assert an element's hidden state: args = <step name> <selector> visible|hidden
assert_visibility() {
  local name="$1"; shift
  local selector="$1"; shift
  local expect="$1"; shift
  local raw
  raw="$(playwright-cli --raw eval "!document.querySelector('$selector').hidden" 2>&1 | tr -d '"')"
  if [ "$raw" = "true" ] && [ "$expect" = "visible" ]; then
    step_ok "$name"
  elif [ "$raw" = "false" ] && [ "$expect" = "hidden" ]; then
    step_ok "$name"
  else
    step_fail "$name (expected $expect, got hidden=$raw)"
  fi
}

# R2A island pins: the fox is drawn in the visible stage, and the plant layer
# matches the stage set with an earned split equal to GET /api/collectibles
# (server truth, so the pin does not depend on the quest rotation).
# args = <theme label>
assert_island_scene() {
  local theme="$1"
  local got
  got="$(playwright-cli --raw eval "(() => { const stage = Number(document.querySelector('#world-island').dataset.currentStage); const vis = [...document.querySelectorAll('#world-island .island-stage')].find(s => getComputedStyle(s).display !== 'none'); const fox = vis && vis.querySelector('.island-fox'); const box = fox && fox.getBoundingClientRect(); const x = new XMLHttpRequest(); x.open('GET', '/api/collectibles', false); x.send(); const server = new Set(JSON.parse(x.responseText).collectibles.filter(c => c.earned).map(c => c.key)); const plants = [...document.querySelectorAll('#island-plants .island-plant')]; const keys = plants.map(p => p.dataset.plantKey); const problems = []; if (!box || box.width <= 0 || box.height <= 0) problems.push('no-fox'); if (keys.toSorted().join() !== WeightFormat.islandPlants(ISLAND_PLANT_STAGES, stage, server).toSorted().join()) problems.push('plant-set'); if (plants.some(p => (p.dataset.earned === 'true') !== server.has(p.dataset.plantKey))) problems.push('earned-split'); return problems.length ? problems.join(' ') : 'ok ' + plants.length; })()" 2>&1 | tr -d '"')"
  case "$got" in
    "ok "[1-9]*) step_ok "island scene: fox visible, plant set and earned split match the server ($theme, ${got#ok } plants)" ;;
    *) step_fail "island scene: fox visible, plant set and earned split match the server ($theme, got '$got')" ;;
  esac
}

cleanup() {
  playwright-cli close >/dev/null 2>&1
}
trap cleanup EXIT

# ---- prerequisites ---------------------------------------------------------

command -v playwright-cli >/dev/null || { echo "error: playwright-cli not installed"; exit 1; }
curl -s -o /dev/null "$BASE_URL/" || { echo "error: app not reachable at $BASE_URL (is the service running?)"; exit 1; }

echo "== Thrivefox UI smoke test"
echo "   target: $BASE_URL  (user: $TEST_USER, entry: $TEST_DATE $TEST_WEIGHT kg)"

# ---- 1. page loads: gate first ---------------------------------------------

echo "-- page load (unauthenticated gate)"
playwright-cli open "$BASE_URL" --browser="$BROWSER" >/dev/null 2>&1 || { echo "error: could not open browser ($BROWSER)"; exit 1; }
# The fox must not sleep when this runs at night; the night check puts it to bed.
playwright-cli --raw eval "(() => { localStorage.setItem('fox-bedtime', ''); drawNight(); })()" >/dev/null 2>&1

TITLE="$(playwright-cli --raw eval 'document.title' 2>&1 | tr -d '"')"
if [ "$TITLE" = "Thrivefox" ]; then
  step_ok "page title is 'Thrivefox'"
else
  step_fail "page title is 'Thrivefox' (got '$TITLE')"
fi
# game-appearance: the fox mascot must render visibly in the header lockup
# (visual selector only — no text pin).
MASCOT_VIS="$(playwright-cli --raw eval "!!document.querySelector('.header-row .mascot') && document.querySelector('.header-row .mascot').offsetParent !== null" 2>&1 | tr -d '"')"
if [ "$MASCOT_VIS" = "true" ]; then
  step_ok "fox mascot visible in header"
else
  step_fail "fox mascot visible in header (got '$MASCOT_VIS')"
fi
assert_find "auth form visible" "Username"
assert_find "password field visible" "Password"
assert_visibility "tracker hidden on load" "#tracker" "hidden"
assert_visibility "auth screen shown on load" "#auth-screen" "visible"

# ---- 2. register a fresh account -------------------------------------------

echo "-- signup"
playwright-cli click "#auth-toggle" >/dev/null 2>&1
playwright-cli fill "#auth-username" "$TEST_USER" >/dev/null 2>&1
# registration requires an email; the field is only visible in signup mode
playwright-cli fill "#auth-email" "$TEST_EMAIL" >/dev/null 2>&1
playwright-cli fill "#auth-invite" "$TEST_INVITE" >/dev/null 2>&1
playwright-cli fill "#auth-password" "$TEST_PASSWORD" >/dev/null 2>&1
playwright-cli click "#auth-form button[type=submit]" >/dev/null 2>&1
sleep 1

# A fresh account has no onboarding_complete row, so the SPA must land in the
# wizard (the gate test pins this branch), NOT the tracker.
assert_visibility "wizard visible after signup" "#onboarding-screen" "visible"
assert_visibility "tracker hidden while wizard shows" "#tracker" "hidden"
assert_visibility "auth screen hidden after signup" "#auth-screen" "hidden"
assert_find "wizard heading visible" "set up your tracker"

# ---- 2.5 complete the onboarding wizard -------------------------------------

echo "-- onboarding wizard"
# step 1: height (cm default) -> step 2: current weight -> step 3: target
# (weight mode default) -> step 4: goals & lifestyle (all optional, defaults
# pass through untouched) -> step 5: units (defaults) -> step 6:
# notifications (defaults) -> finish. The wizard's weight entry is today's
# first entry, so section 3's identical kg entry becomes an idempotent upsert.
playwright-cli fill "#ob-height-cm" "175" >/dev/null 2>&1
playwright-cli click "#wizard-step-height [data-action=next]" >/dev/null 2>&1
playwright-cli fill "#ob-weight-kg" "$TEST_WEIGHT" >/dev/null 2>&1
playwright-cli click "#wizard-step-weight [data-action=next]" >/dev/null 2>&1
playwright-cli fill "#ob-target-weight" "70" >/dev/null 2>&1
playwright-cli click "#wizard-step-target [data-action=next]" >/dev/null 2>&1
# The goals & lifestyle step must actually be the NEXT step (spec: between
# target and units) — assert its visibility in the real browser, then click
# through and confirm units follows.
assert_visibility "goals-lifestyle step shown after target" "#wizard-step-goals-lifestyle" "visible"
playwright-cli click "#wizard-step-goals-lifestyle [data-action=next]" >/dev/null 2>&1
assert_visibility "units step shown after goals-lifestyle" "#wizard-step-units" "visible"
playwright-cli click "#wizard-step-units [data-action=next]" >/dev/null 2>&1
playwright-cli click "#wizard-step-notifications [data-action=finish]" >/dev/null 2>&1
sleep 1

assert_visibility "tracker visible after wizard" "#tracker" "visible"
assert_visibility "wizard hidden after completion" "#onboarding-screen" "hidden"
# game-appearance: once streaks render, every tile carries a flame (visual
# selector only — no text pin).
FLAME_COUNT="$(playwright-cli --raw eval "document.querySelectorAll('.flame').length" 2>&1 | tr -d '"')"
if [ "$FLAME_COUNT" -gt 0 ] 2>/dev/null; then
  step_ok "streak tiles render flames ($FLAME_COUNT)"
else
  step_fail "streak tiles render flames (count='$FLAME_COUNT')"
fi
# goals-dashboard S2: the hero goal ring must render on the Today tab with an
# arc — a non-zero stroke-dashoffset means less than a full ring (a fresh
# account has 0% progress, dashoffset = C; the null empty state also renders
# no arc). Selector-only, no text pins.
RING_ARC="$(playwright-cli --raw eval "(() => { const p = document.querySelector('#goal-ring .goal-ring-progress'); return String(!!p && parseFloat(p.getAttribute('stroke-dashoffset')) > 0); })()" 2>&1 | tr -d '"')"
if [ "$RING_ARC" = "true" ]; then
  step_ok "goal ring renders with an arc on Today"
else
  step_fail "goal ring renders with an arc on Today (got '$RING_ARC')"
fi
TODAY_FIT="$(playwright-cli --raw eval "(() => { const map = document.querySelector('#daily-plant').getBoundingClientRect(); const bar = id => document.querySelector(id).getBoundingClientRect(); return [document.querySelectorAll('#plant-buds .garden-tap').length, document.querySelectorAll('#plant-buds .bud-petals').length === document.querySelectorAll('#plant-buds [data-status=done]').length, Math.abs(map.top - bar('#topbar').bottom) < 2, document.documentElement.scrollHeight <= innerHeight || innerHeight < 660, document.documentElement.scrollWidth <= innerWidth].join('|'); })()" 2>&1 | tr -d '"')"
[ "$TODAY_FIT" = "3|true|true|true|true" ] && step_ok "Today is one screen with three buds, and only the finished quests are flowers" || step_fail "Today is one screen with three buds, and only the finished quests are flowers (got '$TODAY_FIT')"
assert_find "add button visible" "Add an entry"

# The "+" sheet opens the full-screen steps for one kind of entry.
# Close every full-screen reward. Sets REWARDS to the titles, in order.
close_rewards() {
  REWARDS=""
  local title
  for _ in 1 2 3 4; do
    title="$(playwright-cli --raw eval "document.querySelector('#reward').open ? document.querySelector('#reward-title').textContent : ''" 2>&1 | tr -d '"')"
    [ -z "$title" ] && break
    REWARDS="$REWARDS$title|"
    playwright-cli click "#reward-next" >/dev/null 2>&1
  done
}
open_log() {
  close_rewards
  playwright-cli click "#add-btn" >/dev/null 2>&1
  playwright-cli click "[data-add=$1]" >/dev/null 2>&1
  sleep 1
}
open_log meal
log_state() {
  playwright-cli --raw eval "(() => { const flow = document.querySelector('#log-flow'); const r = flow.getBoundingClientRect(); const save = [...flow.querySelectorAll('.log-save')].find(b => b.checkVisibility()); return [flow.open, r.width === innerWidth && r.height === innerHeight, document.activeElement.textContent, document.querySelector('#log-close').getAttribute('aria-label'), save ? save.getBoundingClientRect().bottom <= innerHeight : 'none'].join('|'); })()" 2>&1 | tr -d '"'
}
ADD_JUMP="$(log_state)"
[ "$ADD_JUMP" = "true|true|About how many calories?|Close|true" ] && step_ok "the add sheet opens the meal steps on the full screen" || step_fail "the add sheet opens the meal steps on the full screen (got '$ADD_JUMP')"
playwright-cli click '[data-set="meal-calories"][data-value="700"]' >/dev/null 2>&1
playwright-cli click '[data-step="meal-calories"][data-by="-50"]' >/dev/null 2>&1
MEAL_KCAL="$(playwright-cli --raw eval "document.querySelector('#meal-calories').value" 2>&1 | tr -d '"')"
playwright-cli press Escape >/dev/null 2>&1
[ "$MEAL_KCAL|$(log_state | cut -d'|' -f1)" = "650|false" ] && step_ok "amount buttons change the calories and Escape closes the steps" || step_fail "amount buttons change the calories and Escape closes the steps (got '$MEAL_KCAL')"
open_log exercise
playwright-cli click '[data-exercise-type="run"]' >/dev/null 2>&1
EX_STEPS="$(log_state)"
playwright-cli click "#log-close" >/dev/null 2>&1
EX_STEPS="$EX_STEPS $(log_state)"
playwright-cli click "#log-close" >/dev/null 2>&1
[ "$EX_STEPS" = "true|true|For how long?|Back|true true|true|What did you do?|Close|none" ] && step_ok "exercise has two steps and Back returns to the first" || step_fail "exercise has two steps and Back returns to the first (got '$EX_STEPS')"
TOPBAR="$(playwright-cli --raw eval "[...document.querySelectorAll('#topbar-streak, #topbar-level, #topbar-xp')].map(e => e.textContent).join('|') + '|' + document.querySelector('.xp-chip-total').textContent" 2>&1 | tr -d '"')"
printf '%s' "$TOPBAR" | grep -Eq '^1\|Level 1\|([0-9]+)\|\1 XP$' && step_ok "top bar shows streak, level and XP ($TOPBAR)" || step_fail "top bar shows streak, level and XP (got '$TOPBAR')"

# Choose a theme on the Me tab. The caller goes back to the tab that it needs.
set_theme() {
  playwright-cli click "[data-tab=me]" >/dev/null 2>&1
  playwright-cli click "[data-view=look]" >/dev/null 2>&1
  playwright-cli click "input[name=appearance][value=$1]" >/dev/null 2>&1
}

# ---- 2.75 fresh-account World island (r2-world-xp-island S3) --------------
# A brand-new account (scratch DB, first user id=1) finishes onboarding with
# 0 or 20 total XP depending on the day's deterministic quest rotation: the
# wizard's weight entry auto-completes any entry-triggered quest (e.g.
# streak_alive) on rotation days that include one. The XP truth is the server's
# GET /api/xp; this section pins the CONSISTENCY contract before section 5.16
# manually completes a quest — in both themes: chip == API, stage name,
# level-span progress (API_total / 100), exactly one visible stage group
# (computed display, not DOM count), placeholder absent.
echo "-- world island (fresh account)"

# Server truth first (synchronous XHR rides the session cookie); every later
# pin derives from it, so rotation-dependent auto-completions cannot flake.
API_TOTAL="$(playwright-cli --raw eval "(() => { const x = new XMLHttpRequest(); x.open('GET', '/api/xp', false); x.send(); return String(JSON.parse(x.responseText).total_xp); })()" 2>&1 | tr -d '"')"
if printf '%s' "$API_TOTAL" | grep -Eq '^[0-9]+$' && [ "$API_TOTAL" -lt 100 ]; then
  step_ok "GET /api/xp reports a sub-level-2 total (got $API_TOTAL)"
else
  step_fail "GET /api/xp reports a sub-level-2 total (got '$API_TOTAL')"
fi
# Chip must mirror the server total exactly (rotation-independent invariant).
CHIP_TOTAL="$(playwright-cli --raw eval "document.querySelector('.xp-chip-total')?.textContent" 2>&1 | tr -d '"')"
if [ "$CHIP_TOTAL" = "$API_TOTAL XP" ]; then
  step_ok "XP chip mirrors server total ($CHIP_TOTAL)"
else
  step_fail "XP chip mirrors server total (got '$CHIP_TOTAL', API $API_TOTAL)"
fi

# Deterministic light theme via the Me-tab Appearance radio (same path section
# 5.75 uses), then the island pins on the World tab.
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=look]" >/dev/null 2>&1
playwright-cli click 'input[name="appearance"][value="light"]' >/dev/null 2>&1
sleep 1
LIGHT_THEME="$(playwright-cli --raw eval 'document.documentElement.dataset.theme' 2>&1 | tr -d '"')"
if [ "$LIGHT_THEME" = "light" ]; then
  step_ok "light theme applied for world assertions (data-theme=light)"
else
  step_fail "light theme applied for world assertions (got '$LIGHT_THEME')"
fi
playwright-cli click "[data-tab=world]" >/dev/null 2>&1
sleep 1
assert_visibility "world panel visible" "#tab-world" "visible"

WORLD_STAGE="$(playwright-cli --raw eval "document.querySelector('#world-stage-name')?.textContent.trim()" 2>&1 | tr -d '"')"
if [ "$WORLD_STAGE" = "Sprout Isle" ]; then
  step_ok "world shows Sprout Isle on a fresh account (light)"
else
  step_fail "world shows Sprout Isle on a fresh account (got '$WORLD_STAGE')"
fi
WORLD_PROGRESS="$(playwright-cli --raw eval "document.querySelector('#world-progress .progress-label')?.textContent.trim()" 2>&1 | tr -d '"')"
if [ "$WORLD_PROGRESS" = "$API_TOTAL / 100" ]; then
  step_ok "world shows level progress $API_TOTAL / 100 (light)"
else
  step_fail "world shows level progress $API_TOTAL / 100 (got '$WORLD_PROGRESS')"
fi
WORLD_VISIBLE_STAGES="$(playwright-cli --raw eval "(() => { const vis = [...document.querySelectorAll('#world-island .island-stage')].filter(s => getComputedStyle(s).display !== 'none'); return String(vis.length) + '|' + (vis[0]?.dataset.stage ?? 'none'); })()" 2>&1 | tr -d '"')"
if [ "$WORLD_VISIBLE_STAGES" = "1|1" ]; then
  step_ok "exactly one island stage visible, stage 1 (light, $WORLD_VISIBLE_STAGES)"
else
  step_fail "exactly one island stage visible, stage 1 (got '$WORLD_VISIBLE_STAGES')"
fi
assert_island_scene light
PLACEHOLDER_GONE="$(playwright-cli --raw eval "!document.body.textContent.includes('Your adventure map is coming soon.')" 2>&1 | tr -d '"')"
if [ "$PLACEHOLDER_GONE" = "true" ]; then
  step_ok "world placeholder copy absent (light)"
else
  step_fail "world placeholder copy absent (got '$PLACEHOLDER_GONE')"
fi

# Dark theme: from the light pref, choose
# dark; re-run the same island assertions.
set_theme dark
playwright-cli click "[data-tab=world]" >/dev/null 2>&1
sleep 1
DARK_THEME="$(playwright-cli --raw eval 'document.documentElement.dataset.theme' 2>&1 | tr -d '"')"
if [ "$DARK_THEME" = "dark" ]; then
  step_ok "dark theme applied for world assertions (data-theme=dark)"
else
  step_fail "dark theme applied for world assertions (got '$DARK_THEME')"
fi
WORLD_STAGE_DARK="$(playwright-cli --raw eval "document.querySelector('#world-stage-name')?.textContent.trim()" 2>&1 | tr -d '"')"
if [ "$WORLD_STAGE_DARK" = "Sprout Isle" ]; then
  step_ok "world shows Sprout Isle on a fresh account (dark)"
else
  step_fail "world shows Sprout Isle on a fresh account (dark, got '$WORLD_STAGE_DARK')"
fi
WORLD_PROGRESS_DARK="$(playwright-cli --raw eval "document.querySelector('#world-progress .progress-label')?.textContent.trim()" 2>&1 | tr -d '"')"
if [ "$WORLD_PROGRESS_DARK" = "$API_TOTAL / 100" ]; then
  step_ok "world shows level progress $API_TOTAL / 100 (dark)"
else
  step_fail "world shows level progress $API_TOTAL / 100 (dark, got '$WORLD_PROGRESS_DARK')"
fi
WORLD_VISIBLE_STAGES_DARK="$(playwright-cli --raw eval "(() => { const vis = [...document.querySelectorAll('#world-island .island-stage')].filter(s => getComputedStyle(s).display !== 'none'); return String(vis.length) + '|' + (vis[0]?.dataset.stage ?? 'none'); })()" 2>&1 | tr -d '"')"
if [ "$WORLD_VISIBLE_STAGES_DARK" = "1|1" ]; then
  step_ok "exactly one island stage visible, stage 1 (dark, $WORLD_VISIBLE_STAGES_DARK)"
else
  step_fail "exactly one island stage visible, stage 1 (dark, got '$WORLD_VISIBLE_STAGES_DARK')"
fi
assert_island_scene dark
PLACEHOLDER_GONE_DARK="$(playwright-cli --raw eval "!document.body.textContent.includes('Your adventure map is coming soon.')" 2>&1 | tr -d '"')"
if [ "$PLACEHOLDER_GONE_DARK" = "true" ]; then
  step_ok "world placeholder copy absent (dark)"
else
  step_fail "world placeholder copy absent (dark, got '$PLACEHOLDER_GONE_DARK')"
fi

# Restore: a second toggle returns the pref to system (resolves to the OS
# scheme — light in the headless browser) and back to the Today tab, so the
# rest of the smoke (section 3 entry form) runs unchanged.
set_theme system
sleep 1
playwright-cli click "[data-tab=today]" >/dev/null 2>&1
sleep 1

# ---- 3. add a weight entry (kg) --------------------------------------------

echo "-- weight entry"
open_log weight
playwright-cli click "#log-weight summary" >/dev/null 2>&1
playwright-cli fill "#entry-date" "$TEST_DATE" >/dev/null 2>&1
playwright-cli fill "#entry-weight" "$TEST_WEIGHT" >/dev/null 2>&1
playwright-cli click "#entry-form button[type=submit]" >/dev/null 2>&1
sleep 1
close_rewards

# The weight history list lives on the Journey tab (the longitudinal view);
# switch to it before asserting, then back to Today for the summary assertion.
playwright-cli click "[data-tab=journey]" >/dev/null 2>&1
playwright-cli click "[data-view=weight]" >/dev/null 2>&1
assert_find "journey shows the new weight entry" "$TEST_WEIGHT"
assert_find "summary shows a current value (not —)" "Current"

# ---- 4. unit-input toggle (st + lb) still works after login ----------------

echo "-- unit-input toggle (st + lb)"
open_log weight
KG_SHOWN="$(playwright-cli --raw eval "Number(document.querySelector('#entry-weight').value)" 2>&1 | tr -d '"')"
playwright-cli click 'input[name="weight-unit"][value="st-lb"]' >/dev/null 2>&1
LB_SHOWN="$(playwright-cli --raw eval "Math.round((document.querySelector('#entry-stone').value * 14 + Number(document.querySelector('#entry-lb').value)) * 4.5359237) / 10" 2>&1 | tr -d '"')"
[ "$KG_SHOWN" != "0" ] && [ "$KG_SHOWN" = "$LB_SHOWN" ] && step_ok "a unit change keeps the weight ($KG_SHOWN kg)" || step_fail "a unit change keeps the weight ('$KG_SHOWN' kg, then '$LB_SHOWN' kg)"
playwright-cli click "#log-weight summary" >/dev/null 2>&1
playwright-cli fill "#entry-date" "$ST_DATE" >/dev/null 2>&1
playwright-cli fill "#entry-stone" "12" >/dev/null 2>&1
playwright-cli fill "#entry-lb" "4" >/dev/null 2>&1
playwright-cli click "#entry-form button[type=submit]" >/dev/null 2>&1
sleep 1
close_rewards

playwright-cli click "[data-tab=journey]" >/dev/null 2>&1
playwright-cli click "[data-view=weight]" >/dev/null 2>&1
# The st+lb entry (12 st 4 lb = 172 lb) renders as total pounds in the
# default weight-display mode (lb); "12 st" no longer appears anywhere.
assert_find "journey shows the st+lb entry" "172.0 lb"

# ---- 5. settings + BMI -----------------------------------------------------

echo "-- me (settings)"
# The Goal & body form lives on the Me tab (the old Settings panel); switch to
# it before filling.
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=goal]" >/dev/null 2>&1
playwright-cli fill "#height-cm" "175" >/dev/null 2>&1
playwright-cli fill "#target-weight" "70" >/dev/null 2>&1
playwright-cli click "#goal-form button[type=submit]" >/dev/null 2>&1
sleep 1

# The summary card on Journey renders the BMI.
playwright-cli click "[data-tab=journey]" >/dev/null 2>&1
playwright-cli click "[data-view=weight]" >/dev/null 2>&1
assert_find "BMI renders after height saved" "BMI 2"

# ---- 5.1 goals & lifestyle settings card (S5b) ----------------------------
# The wizard completed with all four goals/lifestyle fields untouched, so the
# Me card must prefill the empty state; then a select save round-trips through
# PUT /api/settings and back into the re-rendered card (loadData re-renders
# settings and stays on the open view).
echo "-- goals & lifestyle settings card"
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=lifestyle]" >/dev/null 2>&1
GOAL_EMPTY="$(playwright-cli --raw eval "document.querySelector('#primary-goal').value" 2>&1 | tr -d '"')"
if [ "$GOAL_EMPTY" = "" ]; then
  step_ok "goals card prefills empty primary goal after wizard"
else
  step_fail "goals card prefills empty primary goal after wizard (got '$GOAL_EMPTY')"
fi
playwright-cli --raw eval "document.querySelector('#primary-goal').value = 'weight_loss'" >/dev/null 2>&1
playwright-cli --raw eval "document.querySelector('#activity-level').value = 'moderate'" >/dev/null 2>&1
playwright-cli click "#goals-lifestyle-settings-form button[type=submit]" >/dev/null 2>&1
sleep 1
GOAL_AFTER="$(playwright-cli --raw eval "document.querySelector('#primary-goal').value" 2>&1 | tr -d '"')"
LEVEL_AFTER="$(playwright-cli --raw eval "document.querySelector('#activity-level').value" 2>&1 | tr -d '"')"
assert_visibility "a save on Me stays on the open view" "#view-lifestyle" "visible"
if [ "$GOAL_AFTER" = "weight_loss" ] && [ "$LEVEL_AFTER" = "moderate" ]; then
  step_ok "goals card save round-trips primary_goal + activity_level"
else
  step_fail "goals card save round-trips primary_goal + activity_level (goal='$GOAL_AFTER', level='$LEVEL_AFTER')"
fi

# ---- 5.15 today quests card + XP chip (r1-quests-xp S4a) ------------------
# The quests card and XP chip render on the Today tab after login. The
# wizard's weight entry auto-completes any assigned streak_alive quest with
# source 'detected' (so done rows must read Auto-completed), and the chip
# shows the derived Level-1 XP state (a fresh account is always below 100 XP:
# at most log_weight 20 + streak_alive 20). Mutation order is chosen so every
# step only needs the one open row that is always guaranteed (mood_checkin is
# assigned daily and never auto-completes without a mood entry): surface,
# replace -> replace-cap 409 -> complete.
echo "-- today quests + XP chip"
playwright-cli click "[data-tab=today]" >/dev/null 2>&1
sleep 1

QUEST_ROWS="$(playwright-cli --raw eval "document.querySelectorAll('#quests-card .quest-row').length" 2>&1 | tr -d '"')"
if [ "$QUEST_ROWS" = "3" ]; then
  step_ok "quests card renders exactly 3 rows ($QUEST_ROWS)"
else
  step_fail "quests card renders exactly 3 rows (count='$QUEST_ROWS')"
fi

# r2-completion S1: a visible quest row must lead with a decorative domain
# icon — an inline SVG (never an external asset) hidden from the
# accessibility tree (spec 'Quest Icons' R3/R4).
QUEST_ICON_OK="$(playwright-cli --raw eval "(() => { const rows = [...document.querySelectorAll('#quests-card .quest-row')]; const icon = rows.map(r => r.querySelector('.quest-domain-icon')).find(i => i); return String(!!icon && icon.getAttribute('aria-hidden') === 'true' && !!icon.querySelector('svg') && icon.querySelector('svg').innerHTML.trim().length > 0); })()" 2>&1 | tr -d '"')"
if [ "$QUEST_ICON_OK" = "true" ]; then
  step_ok "quest rows lead with a decorative inline domain icon"
else
  step_fail "quest rows lead with a decorative inline domain icon (got '$QUEST_ICON_OK')"
fi
# The header mascot must be the cartoon fox: it references the shared
# island-fox-symbol, whose face carries the big cartoon eye whites (not
# merely .mascot existence; spec R2 + R-R2A-1 single shared definition).
MASCOT_CARTOON="$(playwright-cli --raw eval "(() => { const use = document.querySelector('.header-row .mascot svg use[href=\"#island-fox-symbol\"]'); const sym = document.getElementById('island-fox-symbol'); return String(!!use && !!sym && sym.querySelectorAll('ellipse.island-fox-eye-white').length === 2); })()" 2>&1 | tr -d '"')"
if [ "$MASCOT_CARTOON" = "true" ]; then
  step_ok "header mascot is the cartoon fox (shared symbol, cartoon eyes)"
else
  step_fail "header mascot is the cartoon fox (got '$MASCOT_CARTOON')"
fi
# No World placeholder regression after the quest surface renders (the former
# placeholder copy must stay absent end-to-end, spec R2 inline delivery).
PLACEHOLDER_GONE_TODAY="$(playwright-cli --raw eval "!document.body.textContent.includes('Your adventure map is coming soon.')" 2>&1 | tr -d '"')"
if [ "$PLACEHOLDER_GONE_TODAY" = "true" ]; then
  step_ok "world placeholder copy absent after quest render"
else
  step_fail "world placeholder copy absent after quest render (got '$PLACEHOLDER_GONE_TODAY')"
fi

OPEN_ROWS="$(playwright-cli --raw eval "document.querySelectorAll('#quests-card .quest-row[data-status=\"open\"]').length" 2>&1 | tr -d '"')"
if [ "$OPEN_ROWS" -ge 1 ] 2>/dev/null; then
  step_ok "at least one open quest row renders ($OPEN_ROWS)"
else
  step_fail "at least one open quest row renders (count='$OPEN_ROWS')"
fi

# Every open row offers exactly Complete/Skip/Replace; terminal rows none.
OPEN_ACTIONS="$(playwright-cli --raw eval "(() => { let ok = true; for (const row of document.querySelectorAll('#quests-card .quest-row[data-status=\"open\"]')) { const a = [...row.querySelectorAll('.quest-action')].map(b => b.dataset.action).sort().join(','); if (a !== 'complete,replace,skip') ok = false; } return String(ok); })()" 2>&1 | tr -d '"')"
if [ "$OPEN_ACTIONS" = "true" ]; then
  step_ok "open quest rows offer Complete/Skip/Replace"
else
  step_fail "open quest rows offer Complete/Skip/Replace (got '$OPEN_ACTIONS')"
fi

# Quest level: the choice changes the open exercise quest, and focus stays on
# the pressed level. The rotation decides whether that quest is assigned today.
if [ "$(playwright-cli --raw eval "document.querySelectorAll('.quest-row[data-status=\"open\"] .quest-level').length" 2>&1 | tr -d '"')" = "3" ]; then
  LEVELS=""
  playwright-cli --raw eval "(() => { const id = document.querySelector('.quest-level').dataset.questId; onGardenTap(budOf(id)); })()" >/dev/null 2>&1
  for level in challenge normal; do
    playwright-cli click ".quest-level[data-level=\"$level\"]" >/dev/null 2>&1
    sleep 1
    LEVELS="$LEVELS$(playwright-cli --raw eval "(() => { const b = document.querySelector('.quest-level[aria-pressed=\"true\"]'); const row = b.closest('.quest-row'); return [b.dataset.level, document.activeElement === b, row.querySelector('.quest-title').textContent.trim(), row.querySelector('.quest-xp').textContent].join('|'); })()" 2>&1 | tr -d '"');"
  done
  if [ "$LEVELS" = "challenge|true|Move for 20 minutes|+60 XP;normal|true|Move for 10 minutes|+40 XP;" ]; then
    step_ok "quest level buttons change the quest, its XP and the focus"
  else
    step_fail "quest level buttons change the quest, its XP and the focus (got '$LEVELS')"
  fi
else
  step_ok "no open exercise quest today — quest level pin skipped (rotation)"
fi

TERMINAL_ACTIONS="$(playwright-cli --raw eval "(() => { let n = 0; for (const row of document.querySelectorAll('#quests-card .quest-row[data-status=\"done\"], #quests-card .quest-row[data-status=\"skipped\"]')) n += row.querySelectorAll('.quest-action').length; return String(n); })()" 2>&1 | tr -d '"')"
if [ "$TERMINAL_ACTIONS" = "0" ]; then
  step_ok "terminal quest rows expose no action controls"
else
  step_fail "terminal quest rows expose no action controls (count='$TERMINAL_ACTIONS')"
fi

# Detected completion must display as auto-completed (vacuous when no done
# row exists that day: every() over an empty list is true).
AUTO_COMPLETED="$(playwright-cli --raw eval "(() => { const rows = [...document.querySelectorAll('#quests-card .quest-row[data-status=\"done\"]')]; return String(rows.every(r => r.querySelector('.quest-status')?.textContent === 'Auto-completed')); })()" 2>&1 | tr -d '"')"
if [ "$AUTO_COMPLETED" = "true" ]; then
  step_ok "detected-done rows read as Auto-completed"
else
  step_fail "detected-done rows read as Auto-completed (got '$AUTO_COMPLETED')"
fi

# XP chip: title, level, total, and progress toward the next level.
CHIP_LEVEL="$(playwright-cli --raw eval "document.querySelector('.xp-chip-level')?.textContent" 2>&1 | tr -d '"')"
if [ "$CHIP_LEVEL" = "Level 1" ]; then
  step_ok "XP chip shows Level 1"
else
  step_fail "XP chip shows Level 1 (got '$CHIP_LEVEL')"
fi
CHIP_TITLE="$(playwright-cli --raw eval "document.querySelector('.xp-chip-title')?.textContent" 2>&1 | tr -d '"')"
if [ "$CHIP_TITLE" = "Sprout" ]; then
  step_ok "XP chip shows Sprout title"
else
  step_fail "XP chip shows Sprout title (got '$CHIP_TITLE')"
fi
CHIP_TOTAL="$(playwright-cli --raw eval "document.querySelector('.xp-chip-total')?.textContent" 2>&1 | tr -d '"')"
if printf '%s' "$CHIP_TOTAL" | grep -Eq '^[0-9]+ XP$'; then
  step_ok "XP chip shows a total ($CHIP_TOTAL)"
else
  step_fail "XP chip shows a total (got '$CHIP_TOTAL')"
fi
CHIP_PROGRESS="$(playwright-cli --raw eval "document.querySelector('.xp-chip-progress .progress-label')?.textContent" 2>&1 | tr -d '"')"
if printf '%s' "$CHIP_PROGRESS" | grep -Eq 'XP to level 2$'; then
  step_ok "XP chip shows progress to level 2 ($CHIP_PROGRESS)"
else
  step_fail "XP chip shows progress to level 2 (got '$CHIP_PROGRESS')"
fi

# ---- 5.155 check-in card: mood + habit quick-log (r1-mood-habit) ---------
# The Check in card is the honest-logging surface: logging a mood auto-
# completes the always-assigned mood_checkin quest (source 'detected', row
# reads Auto-completed) and the chip rises by that quest's XP. Habit is
# rotation-aware: habit_checkin is only pinned when today's rotation assigned
# it (the chip click still proves the quick-log path).
echo "-- check-in card (mood + habit quick-log)"
playwright-cli click "[data-tab=today]" >/dev/null 2>&1
sleep 1

# Presence: five mood buttons 1-5 in order + the four HABIT_TYPES chips.
CHECKIN_CARD="$(playwright-cli --raw eval "(() => { const card = document.querySelector('#log-flow'); if (!card) return 'missing'; const moods = [...card.querySelectorAll('.checkin-mood')].map(b => b.dataset.mood).join(','); const chips = [...card.querySelectorAll('.checkin-habit')].map(c => c.dataset.habitType).sort().join(','); return moods + '|' + chips; })()" 2>&1 | tr -d '"')"
if [ "$CHECKIN_CARD" = "5,4,3,2,1|fruit_veg,home_cooked,sleep_routine,water" ]; then
  step_ok "check-in card ships 5 mood buttons and the four HABIT_TYPES chips"
else
  step_fail "check-in card ships 5 mood buttons and the four HABIT_TYPES chips (got '$CHECKIN_CARD')"
fi

# The mood stop on the path opens the pop-up; Escape closes it and gives the
# focus back; "Start" opens the mood steps and does not change the quest.
MOOD_STOP="$(playwright-cli --raw eval "document.querySelector('.quest-goto[data-quest-key=\"mood_checkin\"]').closest('.quest-row').dataset.questId" 2>&1 | tr -d '"')"
pop_state() { playwright-cli --raw eval "[document.querySelector('#quests-card').hidden, document.querySelectorAll('.quest-row:not([hidden])').length, document.activeElement.className.baseVal ?? document.activeElement.className].join('|')" 2>&1 | tr -d '"'; }
# A mouse press at the centre of the bud: "click" waits for the animated map to hold still.
read -r STOP_X STOP_Y < <(playwright-cli --raw eval "(() => { const r = document.querySelector('.garden-tap[data-bud=\"$MOOD_STOP\"] > svg').getBoundingClientRect(); return Math.round(r.x + r.width / 2) + ' ' + Math.round(r.y + r.height / 2); })()" 2>&1 | tr -d '"')
playwright-cli mousemove "$STOP_X" "$STOP_Y" >/dev/null 2>&1
playwright-cli mousedown >/dev/null 2>&1
playwright-cli mouseup >/dev/null 2>&1
POP="$(pop_state)"
playwright-cli press Escape >/dev/null 2>&1
POP="$POP $(pop_state | cut -d'|' -f1,3)"
playwright-cli press Enter >/dev/null 2>&1
POP="$POP $(pop_state)"
[ "$POP" = "false|1|quest-goto true|garden-tap false|1|quest-goto" ] && step_ok "a bud opens its quest, Escape closes it, Enter opens it again" || step_fail "a bud opens its quest, Escape closes it, Enter opens it again (got '$POP')"
for SHAPE in "440 650" "930 640" "360 740"; do
  playwright-cli resize $SHAPE >/dev/null 2>&1; sleep 0.3
  FIT="$(playwright-cli --raw eval "(() => { const map = document.querySelector('#daily-plant').getBoundingClientRect(); const inMap = el => { const r = el.getBoundingClientRect(); return r.top >= map.top && r.bottom <= map.bottom + 1 && r.left >= 0 && r.right <= innerWidth; }; const card = document.querySelector('#quests-card'); return [document.documentElement.scrollHeight <= innerHeight, [...document.querySelectorAll('.garden-tap > svg')].every(inMap), !card.hidden && inMap(card) && card.scrollHeight <= card.clientHeight + 1].join('|'); })()" 2>&1 | tr -d '"')"
  [ "$FIT" = "true|true|true" ] && step_ok "Today and its quest fit a $SHAPE screen" || step_fail "Today and its quest fit a $SHAPE screen (got '$FIT')"
done
playwright-cli resize 1920 1080 >/dev/null 2>&1
playwright-cli click '.quest-goto[data-quest-key="mood_checkin"]' >/dev/null 2>&1
sleep 1
GOTO_STATE="$(playwright-cli --raw eval "(() => { const row = document.querySelector('.quest-goto[data-quest-key=\"mood_checkin\"]')?.closest('.quest-row'); return row?.dataset.status + '|' + document.querySelectorAll('.log-kind:not([hidden])').length; })()" 2>&1 | tr -d '"')"
GOTO_STATE="$GOTO_STATE|$(log_state)"
if [ "$GOTO_STATE" = "open|1|true|true|How do you feel today?|Close|true" ]; then
  step_ok "Start opens the mood steps and leaves the quest open"
else
  step_fail "Start opens the mood steps and leaves the quest open (got '$GOTO_STATE')"
fi

# Mood check-in -> the always-assigned mood_checkin flips to Auto-completed
# and the XP chip rises by that quest's xp_value (rotation-independent).
MOOD_QUEST_ID="$(playwright-cli --raw eval "(() => { const x = new XMLHttpRequest(); x.open('GET', '/api/quests', false); x.send(); const q = JSON.parse(x.responseText).quests.find(q => q.key === 'mood_checkin'); return q ? String(q.id) : 'none'; })()" 2>&1 | tr -d '"')"
if [ "$MOOD_QUEST_ID" != "none" ]; then
  MOOD_XP="$(playwright-cli --raw eval "(() => { const x = new XMLHttpRequest(); x.open('GET', '/api/quests', false); x.send(); const q = JSON.parse(x.responseText).quests.find(q => q.key === 'mood_checkin'); return String(q.xp_value); })()" 2>&1 | tr -d '"')"
  CHIP_PRE_MOOD="$(playwright-cli --raw eval "Number(document.querySelector('.xp-chip-total').textContent.replace(/[^0-9]/g, ''))" 2>&1 | tr -d '"')"
  playwright-cli click '.checkin-mood[data-mood="4"]' >/dev/null 2>&1
  playwright-cli click '#mood-submit' >/dev/null 2>&1
  sleep 1
  MOOD_ROW_STATUS="$(playwright-cli --raw eval "document.querySelector('#quests-card .quest-row[data-quest-id=\"$MOOD_QUEST_ID\"] .quest-status')?.textContent" 2>&1 | tr -d '"')"
  CHIP_POST_MOOD="$(playwright-cli --raw eval "Number(document.querySelector('.xp-chip-total').textContent.replace(/[^0-9]/g, ''))" 2>&1 | tr -d '"')"
  if [ "$MOOD_ROW_STATUS" = "Auto-completed" ] && [ "$CHIP_POST_MOOD" = "$((CHIP_PRE_MOOD + MOOD_XP))" ]; then
    step_ok "mood check-in auto-completes mood_checkin (+$MOOD_XP XP: $CHIP_PRE_MOOD -> $CHIP_POST_MOOD)"
  else
    step_fail "mood check-in auto-completes mood_checkin (status '$MOOD_ROW_STATUS', chip $CHIP_PRE_MOOD + $MOOD_XP = $((CHIP_PRE_MOOD + MOOD_XP)), got $CHIP_POST_MOOD)"
  fi
  REWARD_SCREEN="$(playwright-cli --raw eval "(() => { const r = document.querySelector('#reward').getBoundingClientRect(); return [r.width === innerWidth && r.height === innerHeight, document.activeElement.id, document.querySelector('#reward-stats').textContent].join('|'); })()" 2>&1 | tr -d '"')"
  close_rewards
  REWARDS="${REWARDS/New collectible!|/}" # the first quest also earns Getting Started
  case "$REWARD_SCREEN|$REWARDS" in
    "true|reward-next|XP earned+$MOOD_XP"*"|Quest complete!|"|"true|reward-next|XP earned+$MOOD_XP"*"|Great Day!|") step_ok "a finished quest fills the screen with its reward ($REWARD_SCREEN)" ;;
    *) step_fail "a finished quest fills the screen with its reward (got '$REWARD_SCREEN|$REWARDS')" ;;
  esac
else
  step_fail "mood_checkin quest is assigned today (rotation invariant)"
fi

# Habit quick-log: pinned only when today's rotation assigned habit_checkin.
HABIT_QUEST_ID="$(playwright-cli --raw eval "(() => { const x = new XMLHttpRequest(); x.open('GET', '/api/quests', false); x.send(); const q = JSON.parse(x.responseText).quests.find(q => q.key === 'habit_checkin'); return q ? String(q.id) : 'none'; })()" 2>&1 | tr -d '"')"
if [ "$HABIT_QUEST_ID" != "none" ]; then
  HABIT_XP="$(playwright-cli --raw eval "(() => { const x = new XMLHttpRequest(); x.open('GET', '/api/quests', false); x.send(); const q = JSON.parse(x.responseText).quests.find(q => q.key === 'habit_checkin'); return String(q.xp_value); })()" 2>&1 | tr -d '"')"
  CHIP_PRE_HABIT="$(playwright-cli --raw eval "Number(document.querySelector('.xp-chip-total').textContent.replace(/[^0-9]/g, ''))" 2>&1 | tr -d '"')"
  open_log habit
  playwright-cli click '.checkin-habit[data-habit-type="water"]' >/dev/null 2>&1
  sleep 1
  HABIT_ROW_STATUS="$(playwright-cli --raw eval "document.querySelector('#quests-card .quest-row[data-quest-id=\"$HABIT_QUEST_ID\"] .quest-status')?.textContent" 2>&1 | tr -d '"')"
  CHIP_POST_HABIT="$(playwright-cli --raw eval "Number(document.querySelector('.xp-chip-total').textContent.replace(/[^0-9]/g, ''))" 2>&1 | tr -d '"')"
  if [ "$HABIT_ROW_STATUS" = "Auto-completed" ] && [ "$CHIP_POST_HABIT" = "$((CHIP_PRE_HABIT + HABIT_XP))" ]; then
    step_ok "habit quick-log auto-completes habit_checkin (+$HABIT_XP XP)"
  else
    step_fail "habit quick-log auto-completes habit_checkin (status '$HABIT_ROW_STATUS', chip $CHIP_PRE_HABIT + $HABIT_XP = $((CHIP_PRE_HABIT + HABIT_XP)), got $CHIP_POST_HABIT)"
  fi
  close_rewards
else
  step_ok "habit_checkin not assigned today — habit quick-log pin skipped (rotation)"
fi

# Error path (R2): a 422 from the server must show the accessible error hint
# and preserve the user's selection + note (submit re-enables). Route /api/mood
# to 422, then unroute so later sections hit the real server.
playwright-cli route "**/api/mood" --status=422 --body='{"detail":"mood must be 1-5"}' --content-type=application/json >/dev/null 2>&1
open_log mood
playwright-cli click '.checkin-mood[data-mood="3"]' >/dev/null 2>&1
playwright-cli fill '#mood-note' 'kept after failure' >/dev/null 2>&1
playwright-cli click '#mood-submit' >/dev/null 2>&1
sleep 1
MOOD_ERROR_VISIBLE="$(playwright-cli --raw eval "!document.querySelector('#mood-error').hidden && document.querySelector('#mood-error').textContent.includes('Could not log mood')" 2>&1 | tr -d '"')"
MOOD_SELECTION_KEPT="$(playwright-cli --raw eval "document.querySelector('.checkin-mood[data-mood=\"3\"]').getAttribute('aria-pressed')" 2>&1 | tr -d '"')"
MOOD_NOTE_KEPT="$(playwright-cli --raw eval "document.querySelector('#mood-note').value" 2>&1 | tr -d '"')"
playwright-cli unroute "**/api/mood" >/dev/null 2>&1
if [ "$MOOD_ERROR_VISIBLE" = "true" ] && [ "$MOOD_SELECTION_KEPT" = "true" ] && [ "$MOOD_NOTE_KEPT" = "kept after failure" ]; then
  step_ok "422 shows the mood error hint and preserves selection + note"
else
  step_fail "422 shows the mood error hint and preserves selection + note (error='$MOOD_ERROR_VISIBLE', pressed='$MOOD_SELECTION_KEPT', note='$MOOD_NOTE_KEPT')"
fi
playwright-cli press Escape >/dev/null 2>&1

# A refused entry keeps the steps open, with the error inside them.
playwright-cli route "**/api/meals" --status=422 --body='{"detail":"bad meal"}' --content-type=application/json >/dev/null 2>&1
open_log meal
playwright-cli click '#meal-form [type=submit]' >/dev/null 2>&1
sleep 1
MEAL_ERROR="$(log_state | cut -d'|' -f1)|$(playwright-cli --raw eval "document.querySelector('#log-error').checkVisibility() + '|' + document.querySelector('#meal-form [type=submit]').disabled + '|' + document.querySelector('#meal-calories').value" 2>&1 | tr -d '"')"
playwright-cli unroute "**/api/meals" >/dev/null 2>&1
playwright-cli press Escape >/dev/null 2>&1
[ "$MEAL_ERROR" = "true|true|false|500" ] && step_ok "a refused meal keeps the steps open with an error" || step_fail "a refused meal keeps the steps open with an error (got '$MEAL_ERROR')"

# Journey check-in history: the mood and habit logged above, newest first.
CHECKIN_HISTORY="$(playwright-cli --raw eval "[...document.querySelectorAll('#checkin-history-card .checkin-history-label')].map(e => e.textContent).join('|')" 2>&1 | tr -d '"')"
case "$CHECKIN_HISTORY" in
  "Water|Mood 4: good"|"Mood 4: good") step_ok "check-in history lists the logged check-ins ($CHECKIN_HISTORY)" ;;
  *) step_fail "check-in history lists the logged check-ins (got '$CHECKIN_HISTORY')" ;;
esac

# ---- 5.157 planned rest days (R3) ------------------------------------------
# Rest today, plan one more day, meet the 2-in-7 limit, then undo everything.
echo "-- rest days"
rest_state() {
  playwright-cli --raw eval "document.querySelector('#rest-today').dataset.resting + '|' + document.querySelectorAll('.rest-row').length + '|' + (document.querySelector('#rest-error').hidden ? '' : 'error')" 2>&1 | tr -d '"'
}
plan_rest_day() {
  playwright-cli --raw eval "(() => { document.querySelector('#rest-date').value = '$1'; document.querySelector('#rest-form').requestSubmit(); })()" >/dev/null 2>&1
  sleep 1
}
open_log rest
playwright-cli click "#rest-today" >/dev/null 2>&1; sleep 1
REST_FLOW="$(rest_state)"
plan_rest_day "$(date -d '+3 days' +%F)"; REST_FLOW="$REST_FLOW $(rest_state)"
plan_rest_day "$(date -d '+5 days' +%F)"; REST_FLOW="$REST_FLOW $(rest_state)"
playwright-cli click ".rest-remove" >/dev/null 2>&1; sleep 1
playwright-cli click "#rest-today" >/dev/null 2>&1; sleep 1
REST_FLOW="$REST_FLOW $(rest_state)"
if [ "$REST_FLOW" = "true|0| true|1| true|1|error false|0|" ]; then
  step_ok "rest days: mark today, plan a day, limit error, undo"
else
  step_fail "rest days: mark today, plan a day, limit error, undo (got '$REST_FLOW')"
fi
# A quiet day has only gentle quests, and undo keeps the day at the same size.
quiet_state() {
  playwright-cli --raw eval "[document.querySelector('#quiet-today').dataset.quiet, document.querySelectorAll('#quests-list .quest-row').length, [...document.querySelectorAll('#quests-list .quest-row[data-status=\"open\"] .quest-domain')].some(d => ['exercise', 'movement', 'strength', 'nutrition', 'weight'].includes(d.textContent)), document.querySelector('#rest-error').hidden].join('|')" 2>&1 | tr -d '"'
}
playwright-cli click "#quiet-today" >/dev/null 2>&1; sleep 1
QUIET_ON="$(quiet_state)"
playwright-cli click "#quiet-today" >/dev/null 2>&1; sleep 1
QUIET_OFF="$(quiet_state)"
if [ "$QUIET_ON" = "true|3|false|true" ] && [ "${QUIET_OFF%|*|*}" = "false|3" ]; then
  step_ok "quiet day: gentle quests, then undo"
else
  step_fail "quiet day: gentle quests, then undo (got '$QUIET_ON' then '$QUIET_OFF')"
fi
playwright-cli press Escape >/dev/null 2>&1

# ---- 5.16 quest actions: replace -> 409 -> complete (r1-quests-xp S4a) -----
# Replace an open quest (one replacement per day): the replaced row disappears
# and a fresh open row takes its place (still 3 current rows). A second
# Replace must 409: accessible error feedback appears and the assignment is
# unchanged. Then Complete must refresh the row to done (open count drops by
# one) and raise the chip total by the quest's XP.
#
# Rotation-aware: on days the check-in section (5.155) plus the wizard's
# weight entry auto-complete EVERY assigned quest (e.g. rotation
# {mood_checkin, streak_alive, habit_checkin}), no open row exists and these
# mutation pins are skipped with an explicit note — the same all-done state
# the celebration fallback (5.20) already handles.
echo "-- quest actions"
OPEN_ROWS_5_16="$(playwright-cli --raw eval "document.querySelectorAll('#quests-card .quest-row[data-status=\"open\"]').length" 2>&1 | tr -d '"')"
if [ "$OPEN_ROWS_5_16" = "0" ]; then
  step_ok "no open quest rows today — quest action pins skipped (rotation all-done)"
else
REPLACED_IDS="$(playwright-cli --raw eval "JSON.stringify([...document.querySelectorAll('#quests-card .quest-row')].map(r => r.dataset.questId).sort())" 2>&1 | tr -d '"')"
playwright-cli --raw eval "document.querySelector('#quests-card .quest-row[data-status=\"open\"] [data-action=\"replace\"]').click()" >/dev/null 2>&1
sleep 1
ROWS_AFTER_REPLACE="$(playwright-cli --raw eval "document.querySelectorAll('#quests-card .quest-row').length" 2>&1 | tr -d '"')"
AFTER_IDS="$(playwright-cli --raw eval "JSON.stringify([...document.querySelectorAll('#quests-card .quest-row')].map(r => r.dataset.questId).sort())" 2>&1 | tr -d '"')"
if [ "$ROWS_AFTER_REPLACE" = "3" ] && [ "$AFTER_IDS" != "$REPLACED_IDS" ]; then
  step_ok "replace swaps in a fresh quest (still 3 rows)"
else
  step_fail "replace swaps in a fresh quest (rows='$ROWS_AFTER_REPLACE', ids changed=$([ "$AFTER_IDS" != "$REPLACED_IDS" ] && echo yes || echo no))"
fi
ERROR_HIDDEN_AFTER_REPLACE="$(playwright-cli --raw eval "document.querySelector('#quests-error').hidden" 2>&1 | tr -d '"')"
if [ "$ERROR_HIDDEN_AFTER_REPLACE" = "true" ]; then
  step_ok "successful replace leaves the error region hidden"
else
  step_fail "successful replace leaves the error region hidden (hidden='$ERROR_HIDDEN_AFTER_REPLACE')"
fi

PRE_409_IDS="$(playwright-cli --raw eval "JSON.stringify([...document.querySelectorAll('#quests-card .quest-row')].map(r => r.dataset.questId).sort())" 2>&1 | tr -d '"')"
playwright-cli --raw eval "document.querySelector('#quests-card .quest-row[data-status=\"open\"] [data-action=\"replace\"]').click()" >/dev/null 2>&1
sleep 1
ERROR_VISIBLE="$(playwright-cli --raw eval "!document.querySelector('#quests-error').hidden" 2>&1 | tr -d '"')"
POST_409_IDS="$(playwright-cli --raw eval "JSON.stringify([...document.querySelectorAll('#quests-card .quest-row')].map(r => r.dataset.questId).sort())" 2>&1 | tr -d '"')"
ROWS_AFTER_409="$(playwright-cli --raw eval "document.querySelectorAll('#quests-card .quest-row').length" 2>&1 | tr -d '"')"
if [ "$ERROR_VISIBLE" = "true" ] && [ "$POST_409_IDS" = "$PRE_409_IDS" ] && [ "$ROWS_AFTER_409" = "3" ]; then
  step_ok "replacement cap 409 shows error and keeps the assignment"
else
  step_fail "replacement cap 409 shows error and keeps the assignment (error='$ERROR_VISIBLE', rows='$ROWS_AFTER_409', ids same=$([ "$POST_409_IDS" = "$PRE_409_IDS" ] && echo yes || echo no))"
fi

OPEN_BEFORE_COMPLETE="$(playwright-cli --raw eval "document.querySelectorAll('#quests-card .quest-row[data-status=\"open\"]').length" 2>&1 | tr -d '"')"
ROW_XP="$(playwright-cli --raw eval "Number(document.querySelector('#quests-card .quest-row[data-status=\"open\"] .quest-xp').textContent.replace(/[^0-9]/g, ''))" 2>&1 | tr -d '"')"
CHIP_BEFORE="$(playwright-cli --raw eval "Number(document.querySelector('.xp-chip-total').textContent.replace(/[^0-9]/g, ''))" 2>&1 | tr -d '"')"
playwright-cli --raw eval "document.querySelector('#quests-card .quest-row[data-status=\"open\"] [data-action=\"complete\"]').click()" >/dev/null 2>&1
sleep 1
OPEN_AFTER_COMPLETE="$(playwright-cli --raw eval "document.querySelectorAll('#quests-card .quest-row[data-status=\"open\"]').length" 2>&1 | tr -d '"')"
CHIP_AFTER="$(playwright-cli --raw eval "Number(document.querySelector('.xp-chip-total').textContent.replace(/[^0-9]/g, ''))" 2>&1 | tr -d '"')"
EXPECTED_CHIP=$((CHIP_BEFORE + ROW_XP))
if [ "$OPEN_AFTER_COMPLETE" = "$((OPEN_BEFORE_COMPLETE - 1))" ] && [ "$CHIP_AFTER" = "$EXPECTED_CHIP" ]; then
  step_ok "complete refreshes the row to done and adds XP to the chip ($CHIP_AFTER)"
else
  step_fail "complete refreshes the row to done and adds XP to the chip (open $OPEN_BEFORE_COMPLETE -> $OPEN_AFTER_COMPLETE, chip $CHIP_BEFORE + $ROW_XP = $EXPECTED_CHIP, got $CHIP_AFTER)"
fi
close_rewards
fi

# ---- 5.17 journey progress cards: XP / momentum / quest history (S4b) ----

# The three progression cards render on the Journey tab: #xp-card (level,
# title, total, progress), #momentum-card (today tier + successful/21), and
# #quest-history-card (date, label, status, awarded XP; non-done = 0; explicit
# empty state). The smoke account has completed one quest on the Today tab,
# so XP > 0 and the history card shows its empty state (no past-day rows).
echo "-- journey progress cards"
playwright-cli click "[data-tab=journey]" >/dev/null 2>&1
assert_visibility "journey panel visible for progress cards" "#tab-journey" "visible"

XP_CARD_TITLE="$(playwright-cli --raw eval "document.querySelector('#xp-card .journey-xp-title')?.textContent.trim()" 2>&1 | tr -d '"')"
if [ -n "$XP_CARD_TITLE" ]; then
  step_ok "xp card renders the level title ($XP_CARD_TITLE)"
else
  step_fail "xp card renders the level title (got '$XP_CARD_TITLE')"
fi

XP_CARD_LEVEL="$(playwright-cli --raw eval "document.querySelector('#xp-card .journey-xp-level')?.textContent.trim()" 2>&1 | tr -d '"')"
case "$XP_CARD_LEVEL" in
  "Level "*) step_ok "xp card shows level and total ($XP_CARD_LEVEL)" ;;
  *) step_fail "xp card shows level and total (got '$XP_CARD_LEVEL')" ;;
esac

MOMENTUM_TIER="$(playwright-cli --raw eval "document.querySelector('#momentum-card .momentum-tier')?.textContent.trim()" 2>&1 | tr -d '"')"
if [ -n "$MOMENTUM_TIER" ]; then
  step_ok "momentum card renders today's tier ($MOMENTUM_TIER)"
else
  step_fail "momentum card renders today's tier (got '$MOMENTUM_TIER')"
fi

MOMENTUM_COUNT="$(playwright-cli --raw eval "document.querySelector('#momentum-card .momentum-count')?.textContent.trim()" 2>&1 | tr -d '"')"
case "$MOMENTUM_COUNT" in
  *"in the last 21"*) step_ok "momentum card shows successful days out of 21 ($MOMENTUM_COUNT)" ;;
  *) step_fail "momentum card shows successful days out of 21 (got '$MOMENTUM_COUNT')" ;;
esac

# Quest history: the smoke account has completed a quest today but has no
# past-day rows, so the explicit empty state must render (XP/momentum above
# stay visible — the empty state never hides the other cards).
HISTORY_ROWS="$(playwright-cli --raw eval "document.querySelectorAll('#quest-history-card .quest-history-row').length" 2>&1 | tr -d '"')"
HISTORY_EMPTY="$(playwright-cli --raw eval "document.querySelector('#quest-history-card .hint')?.textContent.trim()" 2>&1 | tr -d '"')"
if [ "$HISTORY_ROWS" = "0" ] && [ -n "$HISTORY_EMPTY" ]; then
  step_ok "quest history renders the explicit empty state ($HISTORY_EMPTY)"
else
  step_fail "quest history renders the explicit empty state (rows='$HISTORY_ROWS', empty='$HISTORY_EMPTY')"
fi

# Achievements card (r2-achievements S3): renders all six catalogue rows
# (earned with an unlock date or locked with no partial progress) and sits
# immediately after momentum. The smoke account has exactly one earned
# achievement at this point — Getting Started from the streak_alive quest the
# wizard weight entry auto-completed — so five stay locked.
ACH_CARD_ORDER="$(playwright-cli --raw eval "(() => { const sections = [...document.querySelectorAll('#tab-journey section')]; const idx = ['momentum-card','achievements-card','quest-history-card'].map(id => sections.findIndex(s => s.id === id)); return String(idx[0] !== -1 && idx[0] < idx[1] && idx[1] < idx[2]); })()" 2>&1 | tr -d '"')"
if [ "$ACH_CARD_ORDER" = "true" ]; then
  step_ok "achievements card renders after momentum, before quest history"
else
  step_fail "achievements card renders after momentum, before quest history (got '$ACH_CARD_ORDER')"
fi

ACH_ROWS="$(playwright-cli --raw eval "document.querySelectorAll('#achievements-card .achievement-row').length" 2>&1 | tr -d '"')"
if [ "$ACH_ROWS" = "6" ]; then
  step_ok "achievements card renders all six catalogue rows ($ACH_ROWS)"
else
  step_fail "achievements card renders all six catalogue rows (count='$ACH_ROWS')"
fi

ACH_EARNED="$(playwright-cli --raw eval "document.querySelectorAll('#achievements-card .achievement-row[data-state=\"earned\"]').length" 2>&1 | tr -d '"')"
if [ "$ACH_EARNED" = "1" ]; then
  step_ok "achievements card shows exactly one earned row ($ACH_EARNED)"
else
  step_fail "achievements card shows exactly one earned row (count='$ACH_EARNED')"
fi

ACH_LOCKED="$(playwright-cli --raw eval "document.querySelectorAll('#achievements-card .achievement-row[data-state=\"locked\"]').length" 2>&1 | tr -d '"')"
if [ "$ACH_LOCKED" = "5" ]; then
  step_ok "achievements card shows five locked rows ($ACH_LOCKED)"
else
  step_fail "achievements card shows five locked rows (count='$ACH_LOCKED')"
fi

ACH_EARNED_STATE="$(playwright-cli --raw eval "document.querySelector('#achievements-card .achievement-row[data-state=\"earned\"] .achievement-state')?.textContent.trim()" 2>&1 | tr -d '"')"
case "$ACH_EARNED_STATE" in
  "Unlocked "*) step_ok "earned row shows an unlock date ($ACH_EARNED_STATE)" ;;
  *) step_fail "earned row shows an unlock date (got '$ACH_EARNED_STATE')" ;;
esac

ACH_PROGRESS="$(playwright-cli --raw eval "document.querySelectorAll('#achievements-card .achievement-progress').length" 2>&1 | tr -d '"')"
if [ "$ACH_PROGRESS" = "0" ]; then
  step_ok "achievements card shows no partial progress"
else
  step_fail "achievements card shows no partial progress (count='$ACH_PROGRESS')"
fi

# ---- 5.18 weekly objectives (r2-completion S3) --------------------------
# Mock /api/weekly for deterministic exemption + mixed met payloads; assert
# Today rows (met + unmet), exempt countdown, Journey exempt override +
# newest-first history, no XP award copy, signal seam, both themes; unroute
# afterwards so later steps keep the real API.
echo "-- weekly objectives (mocked /api/weekly)"
mkdir -p artifacts/r2-completion-s3
DOW="$(date +%u)"  # 1=Mon .. 7=Sun
WEEK_MONDAY="$(date -d "today -$((DOW - 1)) days" +%F 2>/dev/null || date -v-"$((DOW - 1))d" +%F)"
LAST_WEEK_MONDAY="$(date -d "today -$((DOW - 1 + 7)) days" +%F 2>/dev/null || date -v-"$((DOW - 1 + 7))d" +%F)"
TWO_WEEKS_MONDAY="$(date -d "today -$((DOW - 1 + 14)) days" +%F 2>/dev/null || date -v-"$((DOW - 1 + 14))d" +%F)"
WEEKLY_MOCK='{"activation":"2026-01-01 09:00:00","current":{"week_start":"'"$WEEK_MONDAY"'","exempt":true,"goals":[{"goal":"quests","current":10,"target":10,"met":true,"awarded":true},{"goal":"good_days","current":1,"target":3,"met":false,"awarded":false}]},"history":[{"week_start":"'"$LAST_WEEK_MONDAY"'","exempt":false,"goals":[{"goal":"quests","current":10,"target":10,"met":true,"awarded":true},{"goal":"good_days","current":3,"target":3,"met":true,"awarded":true}]},{"week_start":"'"$TWO_WEEKS_MONDAY"'","exempt":true,"goals":[{"goal":"quests","current":2,"target":10,"met":false,"awarded":false},{"goal":"good_days","current":0,"target":3,"met":false,"awarded":false}]}],"met_flips":["quests"]}'
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=look]" >/dev/null 2>&1
playwright-cli click 'input[name="appearance"][value="light"]' >/dev/null 2>&1
sleep 1
playwright-cli route "**/api/weekly" --body="$WEEKLY_MOCK" >/dev/null 2>&1
playwright-cli route "**/api/weekly-summary" --body='{"summary":{"week_start":"2026-12-28","text":"You had 4 good days."}}' --content-type=application/json >/dev/null 2>&1
playwright-cli reload >/dev/null 2>&1
sleep 1
WEEKLY_SEAM="$(playwright-cli --raw eval "weeklyMetSignals.length + '|' + (document.querySelector('.toast.is-visible')?.textContent.trim() ?? '')" 2>&1 | tr -d '"')"
[ "${WEEKLY_SEAM%%|*}" = "0" ] && printf '%s' "$WEEKLY_SEAM" | grep -q 'Weekly quests met' && step_ok "weekly met_flips consumed once into a toast" || step_fail "weekly met_flips consumed once into a toast (got '$WEEKLY_SEAM')"
WEEKLY_ROWS="$(playwright-cli --raw eval "document.querySelectorAll('#weekly-card .weekly-progress-row').length" 2>&1 | tr -d '"')"
[ "$WEEKLY_ROWS" = "2" ] && step_ok "weekly Today card renders two progress rows" || step_fail "weekly Today card renders two progress rows (count='$WEEKLY_ROWS')"
WEEKLY_QUESTS_STATUS="$(playwright-cli --raw eval "document.querySelector('#weekly-card .weekly-progress-row[data-goal=\"quests\"] .weekly-progress-status')?.textContent.trim()" 2>&1 | tr -d '"')"
[ "$WEEKLY_QUESTS_STATUS" = "Met" ] && step_ok "weekly quests row shows Met" || step_fail "weekly quests row shows Met (got '$WEEKLY_QUESTS_STATUS')"
WEEKLY_GOOD_STATUS="$(playwright-cli --raw eval "document.querySelector('#weekly-card .weekly-progress-row[data-goal=\"good_days\"] .weekly-progress-status')?.textContent.trim()" 2>&1 | tr -d '"')"
[ "$WEEKLY_GOOD_STATUS" = "1 / 3" ] && step_ok "weekly good-days row shows the unmet count/target" || step_fail "weekly good-days row shows the unmet count/target (got '$WEEKLY_GOOD_STATUS')"
WEEKLY_EXEMPT="$(playwright-cli --raw eval "document.querySelector('#weekly-exempt')?.textContent.trim()" 2>&1 | tr -d '"')"
printf '%s' "$WEEKLY_EXEMPT" | grep -Eq '^Exempt this week - starts Monday in [1-7] days?$' && step_ok "weekly exemption countdown renders ($WEEKLY_EXEMPT)" || step_fail "weekly exemption countdown renders (got '$WEEKLY_EXEMPT')"
WEEKLY_TODAY_COPY="$(playwright-cli --raw eval "document.querySelector('#weekly-card')?.textContent" 2>&1 | tr -d '"')"
printf '%s' "$WEEKLY_TODAY_COPY" | grep -Eq 'XP' && step_fail "weekly Today scope has no XP award copy" || step_ok "weekly Today scope has no XP award copy"
playwright-cli screenshot --filename="artifacts/r2-completion-s3/weekly-light.png" --full-page >/dev/null 2>&1
playwright-cli click "[data-tab=journey]" >/dev/null 2>&1
WEEK_SUMMARY="$(playwright-cli --raw eval "(() => { const c = document.querySelector('#week-summary'); return c.offsetHeight > 0 ? c.innerText.replace(/\\s+/g, ' ').trim() : 'hidden'; })()" 2>&1 | tr -d '"')"
[ "$WEEK_SUMMARY" = "Your week, 28 December to 3 January You had 4 good days." ] && step_ok "journey shows the weekly summary" || step_fail "journey shows the weekly summary (got '$WEEK_SUMMARY')"
playwright-cli screenshot --filename="artifacts/week-summary.png" >/dev/null 2>&1
playwright-cli unroute "**/api/weekly-summary" >/dev/null 2>&1
playwright-cli click "[data-view=streaks]" >/dev/null 2>&1
sleep 1
WEEKLY_JOURNEY_STATES="$(playwright-cli --raw eval "[...document.querySelectorAll('#weekly-current-status .weekly-status-state')].map(e => e.textContent.trim()).join('|')" 2>&1)"
printf '%s' "$WEEKLY_JOURNEY_STATES" | grep -Eq '^"?Exempt\|Exempt"?$' && step_ok "journey current status overrides both goals to Exempt" || step_fail "journey current status overrides both goals to Exempt (got '$WEEKLY_JOURNEY_STATES')"
WEEKLY_HISTORY="$(playwright-cli --raw eval "[...document.querySelectorAll('#weekly-history .weekly-history-goals')].map(e => e.textContent.trim()).join('|')" 2>&1)"
printf '%s' "$WEEKLY_HISTORY" | grep -Eq '^"?Quests: Met · Good days: Met\|Exempt"?$' && step_ok "journey history stays newest-first with the exempt override" || step_fail "journey history stays newest-first with the exempt override (got '$WEEKLY_HISTORY')"
WEEKLY_JOURNEY_COPY="$(playwright-cli --raw eval "document.querySelector('#weekly-journey-card')?.textContent" 2>&1 | tr -d '"')"
printf '%s' "$WEEKLY_JOURNEY_COPY" | grep -Eq 'XP' && step_fail "weekly Journey scope has no XP award copy" || step_ok "weekly Journey scope has no XP award copy"
playwright-cli screenshot --filename="artifacts/r2-completion-s3/weekly-journey-light.png" --full-page >/dev/null 2>&1
set_theme dark
sleep 1
DARK_THEME="$(playwright-cli --raw eval 'document.documentElement.dataset.theme' 2>&1 | tr -d '"')"
[ "$DARK_THEME" = "dark" ] && step_ok "dark theme applied for weekly assertions" || step_fail "dark theme applied for weekly assertions (got '$DARK_THEME')"
playwright-cli click "[data-tab=today]" >/dev/null 2>&1
sleep 1
WEEKLY_DARK_STATUS="$(playwright-cli --raw eval "document.querySelector('#weekly-card .weekly-progress-row[data-goal=\"quests\"] .weekly-progress-status')?.textContent.trim()" 2>&1 | tr -d '"')"
[ "$WEEKLY_DARK_STATUS" = "Met" ] && step_ok "weekly Today card renders met state in dark theme" || step_fail "weekly Today card renders met state in dark theme (got '$WEEKLY_DARK_STATUS')"
playwright-cli resize 390 844 >/dev/null 2>&1 && playwright-cli screenshot --filename="artifacts/r2-completion-s3/weekly-dark-mobile.png" --full-page >/dev/null 2>&1 && playwright-cli resize 1920 1080 >/dev/null 2>&1
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=look]" >/dev/null 2>&1
playwright-cli click 'input[name="appearance"][value="system"]' >/dev/null 2>&1 && playwright-cli click 'input[name="appearance"][value="light"]' >/dev/null 2>&1
sleep 1
BACK_THEME="$(playwright-cli --raw eval 'document.documentElement.dataset.theme' 2>&1 | tr -d '"')"
[ "$BACK_THEME" = "light" ] && step_ok "theme restored after weekly assertions" || step_fail "theme restored after weekly assertions (got '$BACK_THEME')"
playwright-cli unroute "**/api/weekly" >/dev/null 2>&1

# ---- 5.19 collectibles shelf + World plants (r2-completion S5 / r2a Unit 2) ---
# Mock /api/collectibles for the deterministic 16-entry catalogue (same keys
# as constants.COLLECTIBLE_CATALOG); assert exact row order, earned plant
# SVGs + DD/MM/YY dates, locked silhouettes, the World island plant
# layer (current stage's spots rendered; mocked getting_started/moving_forward
# earned, the rest locked silhouettes), all-locked clear, failure-scoped shelf
# preservation, the first-earn signal seam consumed once into a toast (S6),
# no confetti; unroute.
echo "-- collectibles (mocked /api/collectibles)"
mkdir -p artifacts/r2-completion-s5
COLLECTIBLE_KEYS=(
  "getting_started|Getting Started|05/08/26"
  "moving_forward|Moving Forward|31/07/26"
  "consistency|Consistency|"
  "comeback|Comeback|"
  "explorer|Explorer|"
  "personal_best|Personal Best|"
  "checkpoint_10|10% Checkpoint|"
  "checkpoint_25|25% Checkpoint|"
  "checkpoint_50|50% Checkpoint|"
  "checkpoint_75|75% Checkpoint|"
  "checkpoint_100|100% Checkpoint|"
  "meal_7|7-Day Meal Streak|"
  "meal_30|30-Day Meal Streak|"
  "meal_100|100-Day Meal Streak|"
  "weekly_quests|Weekly Quests|"
  "weekly_good_days|Weekly Good Days|"
)
# Mock builders: earned keysets gs+mf (mock), none (empty), +consistency (new);
# 05/08/26 (latest) sits FIRST in the catalogue over 31/07/26 — accent by date.
collectible_items() {
  local variant="$1" entry key title date e
  COLLECTIBLE_ITEMS=()
  for entry in "${COLLECTIBLE_KEYS[@]}"; do
    IFS='|' read -r key title date <<< "$entry"
    e=false
    case "$key" in
      getting_started|moving_forward) [ "$variant" != "empty" ] && e=true ;;
      consistency) [ "$variant" = "new" ] && e=true ;;
    esac
    if [ "$e" = "true" ] && [ "$key" = "consistency" ]; then
      COLLECTIBLE_ITEMS+=("{\"key\":\"$key\",\"title\":\"$title\",\"how\":\"How to earn it\",\"earned\":true,\"unlocked_at\":\"10/08/26\"}")
    elif [ "$e" = "true" ]; then
      COLLECTIBLE_ITEMS+=("{\"key\":\"$key\",\"title\":\"$title\",\"how\":\"How to earn it\",\"earned\":true,\"unlocked_at\":\"$date\"}")
    else
      COLLECTIBLE_ITEMS+=("{\"key\":\"$key\",\"title\":\"$title\",\"how\":\"How to earn it\",\"earned\":false,\"unlocked_at\":null}")
    fi
  done
  printf '{"collectibles":[%s]}' "$(IFS=,; printf '%s' "${COLLECTIBLE_ITEMS[*]}")"
}
COLLECTIBLE_MOCK="$(collectible_items mock)"
COLLECTIBLE_EMPTY_MOCK="$(collectible_items empty)"
COLLECTIBLE_NEW_MOCK="$(collectible_items new)"
COLLECTIBLE_EXPECTED=""
for entry in "${COLLECTIBLE_KEYS[@]}"; do
  COLLECTIBLE_EXPECTED+="${entry%%|*}|"
done
COLLECTIBLE_EXPECTED="${COLLECTIBLE_EXPECTED%|}"

playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=look]" >/dev/null 2>&1
playwright-cli click 'input[name="appearance"][value="light"]' >/dev/null 2>&1
sleep 1
playwright-cli route "**/api/collectibles" --body="$COLLECTIBLE_MOCK" --content-type=application/json >/dev/null 2>&1
playwright-cli reload >/dev/null 2>&1
sleep 1
# First fulfilled read must not emit a first-earn signal.
COLLECTIBLE_SIGNALS0="$(playwright-cli --raw eval "collectibleSignals.length" 2>&1 | tr -d '"')"
[ "$COLLECTIBLE_SIGNALS0" = "0" ] && step_ok "first fulfilled collectibles read emits no signal" || step_fail "first fulfilled collectibles read emits no signal (got '$COLLECTIBLE_SIGNALS0')"
playwright-cli click "[data-tab=journey]" >/dev/null 2>&1
playwright-cli click "[data-view=awards]" >/dev/null 2>&1
sleep 1
COLLECTIBLE_ORDER="$(playwright-cli --raw eval "[...document.querySelectorAll('#collectibles-card .collectible-row')].map(r => r.dataset.key).join('|')" 2>&1 | tr -d '"')"
[ "$COLLECTIBLE_ORDER" = "$COLLECTIBLE_EXPECTED" ] && step_ok "collectibles shelf renders the exact 16-row catalogue order" || step_fail "collectibles shelf renders the exact 16-row catalogue order (got '$COLLECTIBLE_ORDER')"
COLLECTIBLE_STATES="$(playwright-cli --raw eval "document.querySelectorAll('#collectibles-card .collectible-row[data-state=\"earned\"]').length + '|' + document.querySelectorAll('#collectibles-card .collectible-row[data-state=\"locked\"]').length" 2>&1 | tr -d '"')"
[ "$COLLECTIBLE_STATES" = "2|14" ] && step_ok "collectibles shows two earned + fourteen locked rows ($COLLECTIBLE_STATES)" || step_fail "collectibles shows two earned + fourteen locked rows (got '$COLLECTIBLE_STATES')"
COLLECTIBLE_STATE_TEXT="$(playwright-cli --raw eval "document.querySelector('#collectibles-card .collectible-row[data-key=\"getting_started\"] .collectible-state')?.textContent.trim() + '|' + document.querySelector('#collectibles-card .collectible-row[data-key=\"consistency\"] .collectible-state')?.textContent.trim()" 2>&1 | tr -d '"')"
[ "$COLLECTIBLE_STATE_TEXT" = "Unlocked 05/08/26|Locked" ] && step_ok "earned row shows exact Unlocked DD/MM/YY, locked row reads Locked" || step_fail "earned row shows exact Unlocked DD/MM/YY, locked row reads Locked (got '$COLLECTIBLE_STATE_TEXT')"
COLLECTIBLE_ART_DIFFERS="$(playwright-cli --raw eval "(() => { const e = document.querySelector('#collectibles-card .collectible-row[data-key=\"getting_started\"] .collectible-art'); const l = document.querySelector('#collectibles-card .collectible-row[data-key=\"consistency\"] .collectible-art'); const eSvg = e && e.querySelector('svg[viewBox=\"0 0 20 28\"]'); const lSvg = l && l.querySelector('svg[viewBox=\"0 0 20 28\"]'); const eKey = eSvg && eSvg.querySelector('[data-plant-key]')?.getAttribute('data-plant-key'); const lKey = lSvg && lSvg.querySelector('[data-plant-key]')?.getAttribute('data-plant-key'); const shape = '[class^=\"ip-\"]:not(.ip-stem):not(.ip-ground):not(.ip-eye)'; const eLeaf = eSvg && eSvg.querySelector(shape); const lLeaf = lSvg && lSvg.querySelector(shape); const eFill = eLeaf ? getComputedStyle(eLeaf).fill : ''; const lFill = lLeaf ? getComputedStyle(lLeaf).fill : ''; return String(!!e && !!l && e.getAttribute('aria-hidden') === 'true' && l.getAttribute('aria-hidden') === 'true' && !!eSvg && !!lSvg && eKey === 'getting_started' && lKey === 'consistency' && eSvg.querySelectorAll('*').length > 0 && lSvg.querySelectorAll('*').length > 0 && e.textContent.trim() === '' && eFill !== '' && lFill !== '' && eFill !== lFill && getComputedStyle(e, '::after').content === 'none' && getComputedStyle(l, '::after').content === 'none'); })()" 2>&1 | tr -d '"')"
[ "$COLLECTIBLE_ART_DIFFERS" = "true" ] && step_ok "earned/locked art: keyed SVG plants, aria-hidden, distinct fills, no ::after" || step_fail "earned/locked art: keyed SVG plants, aria-hidden, distinct fills, no ::after (got '$COLLECTIBLE_ART_DIFFERS')"
playwright-cli screenshot --filename="artifacts/r2-completion-s5/collectibles-journey-light.png" --full-page >/dev/null 2>&1
# World island plants: the current stage's ordered set renders in the plant
# layer (5/8/12/14/16 spots); mocked getting_started + moving_forward are
# earned (coloured fills), the rest locked (silhouette fill), all visible.
playwright-cli click "[data-tab=world]" >/dev/null 2>&1
sleep 1
WORLD_STAGE_AT="$(playwright-cli --raw eval "Number(document.querySelector('#world-island')?.dataset.currentStage ?? 1)" 2>&1 | tr -d '"')"
case "$WORLD_STAGE_AT" in
  1) PLANT_SET_COUNT=5;;
  2) PLANT_SET_COUNT=8;;
  3) PLANT_SET_COUNT=12;;
  4) PLANT_SET_COUNT=14;;
  5) PLANT_SET_COUNT=16;;
  *) PLANT_SET_COUNT=-1;;
esac
PLANT_LOCKED_COUNT=$((PLANT_SET_COUNT - 2))
WORLD_PLANTS="$(playwright-cli --raw eval "(() => { const plants = [...document.querySelectorAll('#island-plants .island-plant')]; const earned = plants.filter(p => p.dataset.earned === 'true').map(p => p.dataset.plantKey).join('|'); const locked = plants.filter(p => p.dataset.earned === 'false').length; const visible = plants.length > 0 && plants.every(p => getComputedStyle(p).display !== 'none'); const eLeaf = plants.find(p => p.dataset.earned === 'true')?.querySelector('.ip-green-deep'); const lLeaf = plants.find(p => p.dataset.earned === 'false')?.querySelector('.ip-green-deep'); const fillsDiffer = !!eLeaf && !!lLeaf && getComputedStyle(eLeaf).fill !== getComputedStyle(lLeaf).fill; return String(plants.length) + '|' + earned + '|' + locked + '|' + String(visible && fillsDiffer); })()" 2>&1 | tr -d '"')"
[ "$WORLD_PLANTS" = "$PLANT_SET_COUNT|getting_started|moving_forward|$PLANT_LOCKED_COUNT|true" ] && step_ok "world plants: current-stage spots rendered, gs+mf earned, rest locked (stage $WORLD_STAGE_AT: $WORLD_PLANTS)" || step_fail "world plants: current-stage spots rendered, gs+mf earned, rest locked (got '$WORLD_PLANTS')"
# Signal seam + queue: swap mock C + loadData() WITHOUT reload (prev set survives).
playwright-cli route "**/api/collectibles" --body="$COLLECTIBLE_NEW_MOCK" --content-type=application/json >/dev/null 2>&1
playwright-cli --raw eval "loadData()" >/dev/null 2>&1
sleep 1
# Consistency is a plant of stage 2 or later: the full-screen reward shows it, and
# it grows on the island at any stage. A tap opens its row in the list.
COLLECTIBLE_SEAM="$(playwright-cli --raw eval "(async () => { const shown = [collectibleSignals.length, document.querySelector('#reward').open, document.querySelector('#reward-title').textContent, document.querySelector('#reward-text').textContent, document.querySelectorAll('#reward-plants > g').length]; document.querySelector('#reward-next').click(); const plant = document.querySelector('#island-plants [data-plant-key=consistency]'); shown.push(plant.dataset.earned, 'fresh' in plant.dataset); for (let i = 0; i < 40 && 'fresh' in plant.dataset; i += 1) await wait(100); shown.push('fresh' in plant.dataset); plant.dispatchEvent(new MouseEvent('click', { bubbles: true })); const row = document.querySelector('.collectible-row[data-marked]'); const box = row.getBoundingClientRect(); shown.push(row.dataset.key, box.height > 0 && box.top >= 0 && box.bottom <= innerHeight); return shown.join('|'); })()" 2>&1 | tr -d '"')"
[ "$COLLECTIBLE_SEAM" = "0|true|New collectible!|Consistency. It grows on your island now.|1|true|true|false|consistency|true" ] && step_ok "a new collectible: reward with its plant, it grows on the island, and a tap opens its row" || step_fail "a new collectible: reward with its plant, it grows on the island, and a tap opens its row (got '$COLLECTIBLE_SEAM')"
# Failed read: card-scoped error surfaces while the 16 shelf rows stay intact
# (loadData without reload — no reload before the failure), and the consumed
# seam never re-signals (drained once, failed read adds nothing).
playwright-cli route "**/api/collectibles" --status=500 --body='{"detail":"boom"}' >/dev/null 2>&1
playwright-cli --raw eval "loadData()" >/dev/null 2>&1
sleep 1
COLLECTIBLE_FAIL="$(playwright-cli --raw eval "document.querySelectorAll('#collectibles-card .collectible-row').length + '|' + (!document.querySelector('#collectibles-error').hidden) + '|' + collectibleSignals.length" 2>&1 | tr -d '"')"
[ "$COLLECTIBLE_FAIL" = "16|true|0" ] && step_ok "failed read preserves 16 rows, shows error, does not re-signal ($COLLECTIBLE_FAIL)" || step_fail "failed read preserves 16 rows, shows error, does not re-signal (got '$COLLECTIBLE_FAIL')"
# All-locked fulfilled payload: 16 locked rows, current-stage plants all locked.
playwright-cli route "**/api/collectibles" --body="$COLLECTIBLE_EMPTY_MOCK" --content-type=application/json >/dev/null 2>&1
playwright-cli --raw eval "loadData()" >/dev/null 2>&1
sleep 1
COLLECTIBLE_LOCKED_ALL="$(playwright-cli --raw eval "document.querySelectorAll('#collectibles-card .collectible-row[data-state=\"locked\"]').length + '|' + [...document.querySelectorAll('#island-plants .island-plant')].filter(p => p.dataset.earned === 'true').length + '|' + [...document.querySelectorAll('#island-plants .island-plant')].filter(p => p.dataset.earned === 'false').length" 2>&1 | tr -d '"')"
[ "$COLLECTIBLE_LOCKED_ALL" = "16|0|$PLANT_SET_COUNT" ] && step_ok "all-locked payload renders 16 locked rows and current-stage plants all locked ($COLLECTIBLE_LOCKED_ALL)" || step_fail "all-locked payload renders 16 locked rows and current-stage plants all locked (got '$COLLECTIBLE_LOCKED_ALL')"
# Dark theme: reload the 2-earned mock, then flip the toggle so the same DOM
# re-themes through the dark tokens (no reload — the pref save is debounced).
playwright-cli route "**/api/collectibles" --body="$COLLECTIBLE_MOCK" --content-type=application/json >/dev/null 2>&1
playwright-cli reload >/dev/null 2>&1
sleep 1
set_theme dark
sleep 1
DARK_THEME="$(playwright-cli --raw eval 'document.documentElement.dataset.theme' 2>&1 | tr -d '"')"
[ "$DARK_THEME" = "dark" ] && step_ok "dark theme applied for collectibles assertions" || step_fail "dark theme applied for collectibles assertions (got '$DARK_THEME')"
COLLECTIBLE_DARK="$(playwright-cli --raw eval "document.querySelectorAll('#collectibles-card .collectible-row').length + '|' + document.querySelectorAll('#collectibles-card .collectible-row[data-state=\"earned\"]').length" 2>&1 | tr -d '"')"
[ "$COLLECTIBLE_DARK" = "16|2" ] && step_ok "collectibles renders 16 rows with 2 earned in dark theme ($COLLECTIBLE_DARK)" || step_fail "collectibles renders 16 rows with 2 earned in dark theme (got '$COLLECTIBLE_DARK')"
playwright-cli click "[data-tab=world]" >/dev/null 2>&1
sleep 1
WORLD_PLANTS_DARK="$(playwright-cli --raw eval "(() => { const plants = [...document.querySelectorAll('#island-plants .island-plant')]; return String(plants.length) + '|' + plants.filter(p => p.dataset.earned === 'true').length + '|' + plants.filter(p => p.dataset.earned === 'false').length; })()" 2>&1 | tr -d '"')"
[ "$WORLD_PLANTS_DARK" = "$PLANT_SET_COUNT|2|$PLANT_LOCKED_COUNT" ] && step_ok "world plants keep the 2-earned split in dark theme ($WORLD_PLANTS_DARK)" || step_fail "world plants keep the 2-earned split in dark theme (got '$WORLD_PLANTS_DARK')"
playwright-cli resize 390 844 >/dev/null 2>&1 && playwright-cli screenshot --filename="artifacts/r2-completion-s5/plants-world-dark-mobile.png" --full-page >/dev/null 2>&1 && playwright-cli resize 1920 1080 >/dev/null 2>&1
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=look]" >/dev/null 2>&1
playwright-cli click 'input[name="appearance"][value="system"]' >/dev/null 2>&1 && playwright-cli click 'input[name="appearance"][value="light"]' >/dev/null 2>&1
sleep 1
BACK_THEME="$(playwright-cli --raw eval 'document.documentElement.dataset.theme' 2>&1 | tr -d '"')"
[ "$BACK_THEME" = "light" ] && step_ok "theme restored after collectibles assertions" || step_fail "theme restored after collectibles assertions (got '$BACK_THEME')"
# Top stage (mocked XP): every plant shows, with the 2-earned split intact.
playwright-cli route "**/api/xp" --body='{"level":50,"title":"Legend","total_xp":122500,"xp_into_next":0,"next_level_at":127500,"recent_completions":[]}' --content-type=application/json >/dev/null 2>&1
playwright-cli reload >/dev/null 2>&1
sleep 1
playwright-cli click "[data-tab=world]" >/dev/null 2>&1
sleep 1
WORLD_TOP="$(playwright-cli --raw eval "(() => { const plants = [...document.querySelectorAll('#island-plants .island-plant')]; const vis = [...document.querySelectorAll('#world-island .island-stage')].filter(s => getComputedStyle(s).display !== 'none'); return document.querySelector('#world-island').dataset.currentStage + '|' + plants.length + '|' + plants.filter(p => p.dataset.earned === 'true').length + '|' + (vis.length === 1 && vis[0].querySelector('.island-fox') !== null); })()" 2>&1 | tr -d '"')"
[ "$WORLD_TOP" = "5|16|2|true" ] && step_ok "top island stage shows all 16 plants, 2 earned, with the fox" || step_fail "top island stage shows all 16 plants, 2 earned, with the fox (got '$WORLD_TOP')"
playwright-cli unroute "**/api/xp" >/dev/null 2>&1
playwright-cli unroute "**/api/collectibles" >/dev/null 2>&1
# Drop the mocked level 50 from page state: the level reward below compares
# against the last level the page saw.
playwright-cli reload >/dev/null 2>&1
sleep 1

# ---- 5.20 celebration queue (S6): level-up reward -> achievement toast in
# R18 order, once each, no reload replay; reduced-motion shows the reward
# statically with zero confetti (R17). One poll loop proves the handoff.
echo "-- celebration queue (mocked level crossing)"; mkdir -p artifacts/r2-completion-s6
XP_MOCK='{"level":3,"title":"Trailblazer","total_xp":300,"xp_into_next":50,"next_level_at":450,"recent_completions":[]}'
TODAY_DMY="$(date +%d/%m/%y)"
ACH_MOCK='{"achievements":[{"key":"getting_started","title":"Getting Started","earned":true,"unlocked_at":"'"$TODAY_DMY"'"},{"key":"moving_forward","title":"Moving Forward","earned":true,"unlocked_at":"'"$TODAY_DMY"'"},{"key":"consistency","title":"Consistency","earned":false,"unlocked_at":null},{"key":"comeback","title":"Comeback","earned":false,"unlocked_at":null},{"key":"explorer","title":"Explorer","earned":false,"unlocked_at":null},{"key":"personal_best","title":"Personal Best","earned":false,"unlocked_at":null}]}'
playwright-cli route "**/api/xp" --body="$XP_MOCK" --content-type=application/json >/dev/null 2>&1
playwright-cli route "**/api/achievements" --body="$ACH_MOCK" --content-type=application/json >/dev/null 2>&1
playwright-cli click "[data-tab=today]" >/dev/null 2>&1; sleep 1
# Trigger the mocked level crossing. Prefer the real mutation path (complete
# an open quest) when one exists; fall back to a plain loadData refresh when
# the check-in/quest sections already completed every row (rotation-dependent
# — streak_alive auto-completes from the wizard entry, mood/habit from the
# check-in card) — the reward shows from the mocked level diff either way.
playwright-cli --raw eval "(async () => { const row = document.querySelector('#quests-card .quest-row[data-status=\"open\"]'); if (row) { await mutateQuest(Number(row.dataset.questId), 'complete'); } else { await loadData(); } })()" >/dev/null 2>&1
sleep 1
playwright-cli screenshot --filename="artifacts/r2-completion-s6/reward-light.png" >/dev/null 2>&1
S6_WAIT="$(playwright-cli --raw eval "document.querySelector('.toast.is-visible')?.textContent.trim() ?? ''" 2>&1 | tr -d '"')"
close_rewards; S6_TOAST=""
for i in 1 2 3 4 5; do
  S6_TOAST="$(playwright-cli --raw eval "document.querySelector('.toast.is-visible')?.textContent.trim() ?? ''" 2>&1 | tr -d '"')"
  printf '%s' "$S6_TOAST" | grep -q 'Moving Forward' && break
  sleep 1
done
printf '%s' "$REWARDS" | grep -Eq '^((Quest complete|Great Day)!\|)?Level 3!\|$' && ! printf '%s' "$S6_WAIT" | grep -q 'Moving Forward' && printf '%s' "$S6_TOAST" | grep -q 'Moving Forward' && step_ok "quest and level rewards, then the achievement toast ($REWARDS)" || step_fail "quest and level rewards, then the achievement toast (rewards '$REWARDS', early '$S6_WAIT', toast '$S6_TOAST')"
playwright-cli reload >/dev/null 2>&1; sleep 1
S6_NO="$(playwright-cli --raw eval "!document.querySelector('#reward').open + '|' + document.querySelectorAll('.toast.is-visible').length" 2>&1 | tr -d '"')"
[ "$S6_NO" = "true|0" ] && step_ok "reload does not replay the level reward or achievement toast" || step_fail "reload does not replay the level reward or achievement toast (got '$S6_NO')"
# Reduced motion: level-3 read (prevLevel 2 still live) -> static reward, zero confetti.
XP_MOCK3='{"level":4,"title":"Trailblazer","total_xp":500,"xp_into_next":50,"next_level_at":700,"recent_completions":[]}'
playwright-cli run-code "async page => await page.emulateMedia({ reducedMotion: 'reduce' })" >/dev/null 2>&1
playwright-cli route "**/api/xp" --body="$XP_MOCK3" --content-type=application/json >/dev/null 2>&1
playwright-cli --raw eval "(async () => { await loadData(); })()" >/dev/null 2>&1
for i in 1 2 3 4 5 6 7 8; do
  sleep 1
  RM="$(playwright-cli --raw eval "(() => { const d = document.querySelector('#reward'); return (d.open ? document.querySelector('#reward-title').textContent + ' ' + document.querySelector('#reward-text').textContent : '') + '|' + document.querySelectorAll('.confetti-piece').length; })()" 2>&1 | tr -d '"')"
  [ -n "${RM%%|*}" ] && break
done
printf '%s' "$RM" | grep -Eq '^Level 4! Your title is Trailblazer\.\|0$' && step_ok "reduced-motion reward static, zero confetti" || step_fail "reduced-motion reward static, zero confetti (got '$RM')"
playwright-cli run-code "async page => await page.emulateMedia({ reducedMotion: 'no-preference' })" >/dev/null 2>&1
playwright-cli unroute "**/api/xp" >/dev/null 2>&1; playwright-cli unroute "**/api/achievements" >/dev/null 2>&1
playwright-cli reload >/dev/null 2>&1; sleep 1

# ---- 5.21 today's plant: the last bud opens after the reward is closed -------

echo "-- today's plant (mocked quests)"
plant_quests() { echo '{"date":"'"$TEST_DATE"'","quests":['"$(for i in 1 2 3; do printf '%s{"id":%s,"key":"log_meal","domain":"nutrition","title":"Quest %s","description":"d","xp_value":20,"status":"%s","difficulty":"small","source":"rules"}' "$([ $i -gt 1 ] && echo ,)" "$i" "$i" "$([ $i -ne 2 ] && echo done || echo "$1")"; done)"'],"history":[],"levels":{},"day":{"quiet":false,"reason":null,"too_hard":false}}'; }
plant_state() { playwright-cli --raw eval "[document.querySelector('#plant-root').dataset.state, document.querySelectorAll('#plant-buds .garden-tap:not([data-fresh]) .bud-petals').length, document.querySelector('#reward').open, document.querySelector('#garden-fox').dataset.mood].join('|')" 2>&1 | tr -d '"'; }
playwright-cli route "**/api/quests" --body="$(plant_quests open)" --content-type=application/json >/dev/null 2>&1
playwright-cli reload >/dev/null 2>&1; sleep 1
PLANT="$(plant_state)"
playwright-cli screenshot --filename="artifacts/r2-completion-s6/plant-growing.png" >/dev/null 2>&1
playwright-cli route "**/api/quests" --body="$(plant_quests done)" --content-type=application/json >/dev/null 2>&1
playwright-cli --raw eval "loadData()" >/dev/null 2>&1; sleep 1
PLANT="$PLANT $(plant_state)"
# The fox does one garden task, and then the bud opens. The page itself watches,
# because the task can end before the next command of this script.
playwright-cli --raw eval "(() => { window.tended = 'never'; const fox = document.querySelector('#garden-fox'); const timer = setInterval(() => { if (!(fox.dataset.task in TENDING) || !tending) return; window.tended = [true, document.querySelectorAll('#plant-buds [data-fresh]').length, document.querySelector('#garden-say').textContent === TENDING[fox.dataset.task].say].join('|'); clearInterval(timer); }, 50); })()" >/dev/null 2>&1
close_rewards; sleep 1.5
TEND="$(playwright-cli --raw eval "(async () => { for (let i = 0; i < 50 && window.tended === 'never'; i += 1) await wait(100); return window.tended; })()" 2>&1 | tr -d '"')"
[ "$TEND" = "true|1|true" ] && step_ok "the fox tends the plant before the bud opens" || step_fail "the fox tends the plant before the bud opens (got '$TEND')"
sleep 4
PLANT="$PLANT $REWARDS$(plant_state)"
playwright-cli screenshot --filename="artifacts/r2-completion-s6/plant-bloom.png" >/dev/null 2>&1
playwright-cli --raw eval "onGardenTap(document.querySelector('#plant-root'))" >/dev/null 2>&1
PLANT="$PLANT $(playwright-cli --raw eval "document.querySelector('#reward-stats').textContent" 2>&1 | tr -d '"' | cut -c1-23)"
close_rewards; PLANT="$PLANT|$REWARDS"
[ "$PLANT" = "growing|2|false|thumb growing|2|true|cheer Great Day!|bloom|3|false|cheer Quest XP+60Quests3 of 3|Great Day!|" ] && step_ok "the last bud opens after the Great Day reward, and a tap on the plant shows it again" || step_fail "the last bud opens after the Great Day reward, and a tap on the plant shows it again (got '$PLANT')"

# After an update, a page that stayed open loads the new version, but not under an open dialog.
refresh_eval() { playwright-cli --raw eval "$1" 2>&1 | tr -d '"'; }
refresh_eval "window.oldPage = true" >/dev/null
refresh_eval "(async () => { await refreshOldPage(); await wait(500); })()" >/dev/null
REFRESH="$(refresh_eval "window.oldPage === true")"
playwright-cli route "**/version" --body="new" --content-type=text/plain >/dev/null 2>&1
refresh_eval "(async () => { document.querySelector('#add-sheet').showModal(); await refreshOldPage(); await wait(500); })()" >/dev/null
REFRESH="$REFRESH|$(refresh_eval "window.oldPage === true")"
refresh_eval "(() => { document.querySelector('#add-sheet').close(); document.activeElement.blur(); document.dispatchEvent(new Event('visibilitychange')); })()" >/dev/null
sleep 2
REFRESH="$REFRESH|$(refresh_eval "window.oldPage === true")"
playwright-cli unroute "**/version" >/dev/null 2>&1
[ "$REFRESH" = "true|true|false" ] && step_ok "an old page loads the new version, but not under an open dialog" || step_fail "an old page loads the new version, but not under an open dialog (got '$REFRESH')"

# The island shows one plant for each Great Day that the server sends.
playwright-cli route "**/api/garden" --body='{"plants":[{"date":"'"$TEST_DATE"'","spot":2,"quests":[{"domain":"nutrition","title":"Log a meal"},{"domain":"wellbeing","title":"Mood check-in"},{"domain":"movement","title":"Take a walk"}]}]}' --content-type=application/json >/dev/null 2>&1
playwright-cli --raw eval "loadData()" >/dev/null 2>&1; sleep 1
GARDEN="$(playwright-cli --raw eval "[document.querySelectorAll('.garden-plant').length, document.querySelectorAll('.garden-heart').length, document.querySelector('#garden-note').textContent].join('|')" 2>&1 | tr -d '"')"
DAY="$(playwright-cli --raw eval "(() => { const plant = document.querySelector('.garden-plant'); const list = () => [...document.querySelectorAll('#garden-day li')].map(li => li.textContent).join(', '); plant.dispatchEvent(new MouseEvent('click', { bubbles: true })); const open = list() + '|' + plant.getAttribute('aria-pressed'); plant.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); return open + '|' + list() + '|' + plant.getAttribute('aria-pressed'); })()" 2>&1 | tr -d '"')"
[ "$DAY" = "Log a meal, Mood check-in, Take a walk|true||false" ] && step_ok "an island plant lists the quests of its day, and a second press closes the list" || step_fail "an island plant lists the quests of its day (got '$DAY')"
playwright-cli resize 440 650 >/dev/null 2>&1; sleep 0.3
CLEAR="$(playwright-cli --raw eval "(() => { document.querySelector('.garden-plant').dispatchEvent(new MouseEvent('click', { bubbles: true })); return document.querySelector('#garden-day').getBoundingClientRect().bottom <= document.querySelector('.tabbar').getBoundingClientRect().top; })()" 2>&1 | tr -d '"')"
[ "$CLEAR" = "true" ] && step_ok "the quest list of a day is clear of the bottom bar on a short screen" || step_fail "the quest list of a day is clear of the bottom bar on a short screen (got '$CLEAR')"
playwright-cli resize 1920 1080 >/dev/null 2>&1
# `tending` stops the timer that sends the fox to a random plant and ends this task.
ROAM="$(playwright-cli --raw eval "(async () => { switchTab('world'); tending = true; const el = [...document.querySelectorAll('#world-island .fox-walker')].find(f => f.getBoundingClientRect().width); const home = el.getBoundingClientRect().x; const done = islandFox().tend({ x: 192, y: 130 }, 'water'); let art = 0; for (let i = 0; i < 150 && !art; i += 1) { await wait(100); art = el.querySelectorAll('.fox-tool .tool-fall').length; } const moved = Math.abs(el.getBoundingClientRect().x - home) > 5; const ended = await done; tending = false; return [art, moved, ended, el.querySelector('.fox-tool').childElementCount].join('|'); })()" 2>&1 | tr -d '"')"
[ "$ROAM" = "4|true|true|0" ] && step_ok "the island fox walks to a plant and waters it" || step_fail "the island fox walks to a plant and waters it (got '$ROAM')"
playwright-cli unroute "**/api/garden" >/dev/null 2>&1

# The valley: the server's levels choose the drawings, a tap opens a place, a
# new level gets one message, and the fox does what the levels permit.
valley_body() { printf '{"last":"pond","places":[{"key":"lookout","name":"Lookout","domains":["movement","exercise","strength"],"done":50,"level":4,"next_at":null},{"key":"garden","name":"Kitchen garden","domains":["nutrition"],"done":0,"level":0,"next_at":3},{"key":"cabin","name":"Cabin","domains":["sleep","recovery"],"done":4,"level":1,"next_at":10},{"key":"pond","name":"Pond","domains":["wellbeing"],"done":%s,"level":%s,"next_at":%s},{"key":"harbour","name":"Harbour","domains":["routine"],"done":30,"level":3,"next_at":50}],"visitor":%s,"album":[{"key":"frog","name":"Frog","place":"pond","seen_on":%s},{"key":"owl","name":"Owl","place":"cabin","seen_on":null}]}' "$@"; }
playwright-cli route "**/api/valley" --body="$(valley_body 9 1 10 null null)" --content-type=application/json >/dev/null 2>&1
playwright-cli --raw eval "loadData()" >/dev/null 2>&1; sleep 1
VALLEY="$(playwright-cli --raw eval "(async () => { switchTab('world'); const el = document.querySelector('[data-place=pond]'); const shown = [...document.querySelectorAll('.valley-place')].map(p => [...p.querySelectorAll(':scope > [data-at]')].filter(g => getComputedStyle(g).display !== 'none').length).join(); el.dispatchEvent(new MouseEvent('click', { bubbles: true })); await wait(500); const dialog = document.querySelector('#place'); const scene = document.querySelector('#place-scene').getBoundingClientRect(); const text = document.querySelector('#place-text').textContent; const full = dialog.open && scene.width > 200 && document.querySelector('#place-nav').getBoundingClientRect().bottom <= innerHeight; document.querySelector('#place-nav [data-step=\"1\"]').click(); const next = document.querySelector('#place-title').textContent; let tool = 0; for (let i = 0; i < 80 && !tool; i += 1) { await wait(100); tool = Number(document.querySelectorAll('#place-fox .fox-tool > g').length > 0); } document.querySelector('#place-close').click(); return [shown, text, full, next, tool, dialog.open].join('|'); })()" 2>&1 | tr -d '"')"
[ "$VALLEY" = "4,1,1,1,3|Pond, level 1. It grows from wellbeing quests. 1 more quest until level 2.|true|Harbour|1|false" ] && step_ok "the valley draws each place at its level, and a tap opens its large picture with the fox" || step_fail "the valley draws each place at its level, and a tap opens its large picture with the fox (got '$VALLEY')"
playwright-cli unroute "**/api/valley" >/dev/null 2>&1
playwright-cli route "**/api/valley" --body="$(valley_body 10 2 25 '"frog"' '"2027-01-05"')" --content-type=application/json >/dev/null 2>&1
GROWN="$(playwright-cli --raw eval "(async () => { await loadData(); const toastEl = document.querySelector('#toast'); for (let i = 0; i < 150 && !toastEl.textContent.includes('Pond, level 2'); i += 1) await wait(100); return toastEl.textContent; })()" 2>&1 | tr -d '"')"
[ "$GROWN" = "Your valley grows: Pond, level 2" ] && step_ok "a new level of a place gets one message" || step_fail "a new level of a place gets one message (got '$GROWN')"
VISITOR="$(playwright-cli --raw eval "(async () => { const toastEl = document.querySelector('#toast'); for (let i = 0; i < 100 && !toastEl.textContent.includes('Frog'); i += 1) await wait(100); document.querySelector('#valley').scrollIntoView({ block: 'center' }); const art = document.querySelector('.valley-visitor-art').getBoundingClientRect(); const pond = document.querySelector('[data-place=pond] .valley-hit').getBoundingClientRect(); const inPond = art.width > 0 && art.x > pond.x && art.right < pond.right; const album = [...document.querySelectorAll('#album-list li')].map(li => [...li.querySelectorAll('b, small')].map(el => el.textContent).join(' ')).join(); return [toastEl.textContent, document.querySelector('#valley-note').textContent.endsWith('Frog visits today.'), inPond, album].join('|'); })()" 2>&1 | tr -d '"')"
[ "$VISITOR" = "A new animal in your valley: Frog|true|true|Frog 05/01/27,Not seen yet Cabin" ] && step_ok "an animal visits its place and goes in the album" || step_fail "an animal visits its place and goes in the album (got '$VISITOR')"
VFOX="$(playwright-cli --raw eval "(async () => { tending = true; document.querySelector('#valley').scrollIntoView({ block: 'center' }); const el = document.querySelector('#valley-fox'); const open = Object.keys(PLAY).filter(name => PLAY[name].level <= valleyPlaces.find(p => p.key === PLAY[name].place).level).length; valleyPlaces = valleyPlaces.filter(p => p.key === 'pond').map(p => ({ ...p, level: 1 })); valleyPlay = null; document.querySelector('#world-island').style.display = 'none'; document.querySelector('#valley').scrollIntoView({ block: 'center' }); const random = Math.random; Math.random = () => 0.99; const { fox: worker, spots, task } = islandJob(); Math.random = random; document.querySelector('#world-island').style.display = ''; const done = worker.tend(spots[0], task); let art = 0; for (let i = 0; i < 150 && !art; i += 1) { await wait(100); art = el.querySelectorAll('.tool-hop').length; } const fox = el.getBoundingClientRect(); const pond = document.querySelector('[data-place=pond] .valley-hit').getBoundingClientRect(); const near = Math.abs(fox.x + fox.width / 2 - pond.x) < pond.width / 2; const ended = await done; tending = false; return [open, task, art, near, ended].join('|'); })()" 2>&1 | tr -d '"')"
[ "$VFOX" = "10|skim|3|true|true" ] && step_ok "the valley fox does what the levels of the places permit" || step_fail "the valley fox does what the levels of the places permit (got '$VFOX')"
NIGHT="$(playwright-cli --raw eval "(async () => { switchTab('world'); const real = Date.now; const noon = Date.parse(todayLocal() + 'T12:00Z'); Date.now = () => noon; drawNight(); const valley = document.querySelector('#valley'); const seen = () => [valley.style.getPropertyValue('--dark'), valley.hasAttribute('data-asleep'), document.querySelector('#wake-fox').hidden, valley.hasAttribute('data-sun'), valley.hasAttribute('data-dark'), getComputedStyle(document.querySelector('#valley-fox')).getPropertyValue('--fox-shut').trim() || 'none'].join(); document.querySelector('#fox-bed').click(); const night = seen(); const say = document.querySelector('#garden-say').textContent; await wait(20); document.querySelector('#valley-fox use').dispatchEvent(new MouseEvent('click', { bubbles: true })); const day = seen(); const button = document.querySelector('#fox-bed').textContent; Date.now = () => noon + 11 * 3600000; drawNight(); const late = seen(); Date.now = real; drawNight(); return [night, say, day, button, late].join('|'); })()" 2>&1 | tr -d '"')"
[ "$NIGHT" = "100.0%,true,false,false,true,inline|Shh, the fox is asleep.|0.0%,false,true,true,false,none|Put the fox to bed|100.0%,false,true,false,true,none" ] && step_ok "the sky follows the time, the user puts the fox to bed, and a tap wakes it" || step_fail "the sky follows the time, the user puts the fox to bed, and a tap wakes it (got '$NIGHT')"
playwright-cli unroute "**/api/valley" >/dev/null 2>&1
# A new sky comes slowly: 2 s after the change it is between the two, and then the old one is gone.
SLOW="$(playwright-cli --raw eval "(async () => { switchTab('world'); const valley = document.querySelector('#valley'); valley.scrollIntoView({ block: 'center' }); const real = Date.now; const noon = Date.parse(todayLocal() + 'T12:00Z'); const css = (el, name) => getComputedStyle(el).getPropertyValue(name); const shown = (c) => css(valley.querySelector(c), 'visibility'); const part = (n) => (n <= 0.01 ? 'none' : n >= 0.99 ? 'all' : 'part'); const dark = () => part(parseFloat(css(valley, '--dark')) / 100); const rain = () => { const layer = valley.querySelector('.weather-layer'); return layer ? part(Number(css(layer, 'opacity'))) : 'gone'; }; const seen = () => [dark(), rain(), shown('.scene-sun'), shown('.night-only')].join(); Date.now = () => noon; showSky(null); await wait(6500); const day = seen(); Date.now = () => noon + 11 * 3600000; showSky({ place: null, weather: { sky: 'rain', wind_kmh: 5 } }); await wait(2500); const dusk = seen(); await wait(4500); const night = seen(); Date.now = () => noon; showSky(null); await wait(2500); const dawn = seen(); await wait(4500); const back = seen(); Date.now = real; drawNight(); return [day, dusk, night, dawn, back].join('|'); })()" 2>&1 | tr -d '"')"
[ "$SLOW" = "none,gone,visible,hidden|part,part,visible,visible|all,all,hidden,visible|part,part,visible,visible|none,gone,visible,hidden" ] && step_ok "the night and the rain come and go slowly" || step_fail "the night and the rain come and go slowly (got '$SLOW')"

# The sounds: off and silent until the user says yes, and the message shows one time.
SOUND="$(playwright-cli --raw eval "(async () => { switchTab('world'); const news = document.querySelector('#sound-news'); const seen = () => [news.hidden, document.querySelector('#sound-effects').checked].join(); const before = seen(); playSound('save'); const silent = soundBox === null; document.querySelector('#sound-news-yes').click(); const after = seen(); const heard = []; const { play } = soundBox.sounds; soundBox.sounds.play = (name) => { heard.push(name); play(name); }; setFoxAsleep(true); setFoxAsleep(false); await showCelebration({ type: 'valley_visitor', key: 'frog', name: 'Frog' }); await showCelebration({ type: 'new_record', label: 'Steps', value: '1' }); const state = soundBox.ctx.state; const box = document.querySelector('#sound-effects'); box.click(); playSound('save'); return [before, silent, after, heard.join(' '), state, localStorage.getItem('sound-effects'), seen()].join('|'); })()" 2>&1 | tr -d '"')"
[ "$SOUND" = "false,false|true|true,true|bed wake frog|running|0|true,false" ] && step_ok "sounds play only after a yes, and stop after a no" || step_fail "sounds play only after a yes, and stop after a no (got '$SOUND')"

# The background of the island: it follows the sky and the open place, and it is quiet
# while the microphone is on and when the user does not see the island.
LAYERS="$(playwright-cli --raw eval "(async () => { const box = document.querySelector('#sound-island'); const on = () => [...layersOn.keys()].sort().join('+') || 'none'; const real = Date.now; const noon = Date.parse(todayLocal() + 'T12:00Z'); Date.now = () => noon; switchTab('world'); showSky(null); if (box.checked) box.click(); const off = on(); box.click(); const island = on(); openPlace('pond'); const pond = on(); document.querySelector('#place').close(); await wait(50); showSky({ place: null, weather: { sky: 'rain', wind_kmh: 40 } }); const rain = on(); speech = { name: 'tell' }; mixIsland(); const talk = on(); speech = null; mixIsland(); const sizes = await Promise.all(['birds', 'waves', 'rain', 'fire', ...Sounds.RECORDED.map((name) => 'call-' + name)].map(async (f) => { const { duration } = await soundBox.ctx.decodeAudioData(await (await fetch('/static/sounds/' + f + '.mp3')).arrayBuffer()); return f.startsWith('call-') ? duration > 0.5 && duration < 5 : duration > 25; })); switchTab('today'); const away = on(); switchTab('world'); box.click(); const end = on(); Date.now = real; showSky(null); for (const old of document.querySelectorAll('.weather-layer[data-gone]')) old.remove(); return [off, island, pond, rain, talk, sizes.every(Boolean), away, end].join('|'); })()" 2>&1 | tr -d '"')"
[ "$LAYERS" = "none|birds 1+harbour 0.5|birds 1+pond 1|harbour 0.5+rain 1+wind 1|none|true|none|none" ] && step_ok "the background follows the sky and the place, and stops away from the island" || step_fail "the background follows the sky and the place, and stops away from the island (got '$LAYERS')"

# The weather: a search gives towns, a tap on one changes the sky, and the town can go.
playwright-cli route "**/api/sky/towns" --body='{"towns":[{"name":"Kinver","area":"Staffordshire","lat":52.4,"lon":-2.2}]}' --content-type=application/json >/dev/null 2>&1
playwright-cli route "**/api/sky/place" --body='{"place":{"name":"Kinver","lat":52.4,"lon":-2.2},"weather":{"sky":"rain","wind_kmh":16}}' --content-type=application/json >/dev/null 2>&1
SKY="$(playwright-cli --raw eval "(async () => { switchTab('me'); document.querySelector('#sky-town').value = 'Kinver'; document.querySelector('#sky-form').requestSubmit(); let town = null; for (let i = 0; i < 50 && !town; i += 1) { await wait(100); town = document.querySelector('#sky-towns button'); } const name = town?.textContent; town?.click(); const valley = document.querySelector('#valley'); for (let i = 0; i < 50 && valley.dataset.weather !== 'rain'; i += 1) await wait(100); return [name, document.querySelector('#sky-now').textContent, valley.querySelectorAll('.weather-rain').length, document.querySelector('#sky-forget').hidden].join('|'); })()" 2>&1 | tr -d '"')"
[ "$SKY" = "Kinver, Staffordshire|Kinver: rain.|3|false" ] && step_ok "the user finds a town, and its rain falls on the island" || step_fail "the user finds a town, and its rain falls on the island (got '$SKY')"
playwright-cli unroute "**/api/sky/towns" >/dev/null 2>&1
playwright-cli unroute "**/api/sky/place" >/dev/null 2>&1
DRY="$(playwright-cli --raw eval "(async () => { document.querySelector('#sky-forget').click(); const valley = document.querySelector('#valley'); for (let i = 0; i < 100 && valley.querySelector('.weather-rain'); i += 1) await wait(100); switchTab('world'); return [valley.querySelectorAll('.weather-rain').length, document.querySelector('#sky-forget').hidden].join('|'); })()" 2>&1 | tr -d '"')"
[ "$DRY" = "0|true" ] && step_ok "the sky is plain again without the town" || step_fail "the sky is plain again without the town (got '$DRY')"
# The moments of the fox: in the rain it has something for the rain, and it visits the animal of today.
MOMENT="$(playwright-cli --raw eval "(async () => { switchTab('world'); tending = true; showSky({ place: null, weather: { sky: 'rain', wind_kmh: 5 } }); const rain = []; for (let i = 0; i < 60; i += 1) { const { task } = nextMoment([], [{ x: 100, y: 200 }]); rain.push(MOMENTS[task]); } const wet = rain.some((m) => m.weather?.includes('rain')) && rain.every((m) => !m.weather || m.weather.includes('rain')) && rain.every((m) => !m.target); const el = document.querySelector('#valley-visitor'); const done = doMoment(valleyFox, { task: 'frogleap', spot: { x: 270, y: 234 }, el }); const fox = document.querySelector('#valley-fox'); let move = ''; for (let i = 0; i < 150 && !move; i += 1) { await wait(100); move = fox.dataset.move ?? ''; } const glad = el.hasAttribute('data-glad'); const ended = await done; showSky(null); tending = false; return [wet, move, glad, ended, el.hasAttribute('data-glad'), fox.dataset.move ?? 'none'].join('|'); })()" 2>&1 | tr -d '"')"
[ "$MOMENT" = "true|jump|true|true|false|none" ] && step_ok "the fox does things for the weather, and jumps with the frog" || step_fail "the fox does things for the weather, and jumps with the frog (got '$MOMENT')"
# The shop: nobody sees it before the owner opens it. A price asks one time, then
# the fox wears the thing, and a thing for the valley is in the picture.
CLOSED="$(playwright-cli --raw eval "document.querySelector('#shop-card').hidden" 2>&1 | tr -d '"')"
[ "$CLOSED" = "true" ] && step_ok "a closed shop is not on the page" || step_fail "a closed shop is not on the page (got '$CLOSED')"
shop_body() { printf '{"open":true,"acorns":%s,"items":[{"key":"scarf","name":"Scarf","slot":"neck","price":10,"owned":%s,"in_use":%s},{"key":"sunhat","name":"Sun hat","slot":"head","price":20,"owned":false,"in_use":false},{"key":"bench","name":"Bench","slot":"valley","price":30,"owned":true,"in_use":true}]}' "$@"; }
playwright-cli route "**/api/shop" --body="$(shop_body 12 false false)" --content-type=application/json >/dev/null 2>&1
playwright-cli route "**/api/shop/scarf" --body="$(shop_body 2 true true)" --content-type=application/json >/dev/null 2>&1
SHOP="$(playwright-cli --raw eval "(async () => { await loadData(); const btn = (key) => document.querySelector('#shop-list [data-item=' + key + ']'); const worn = () => getComputedStyle(document.querySelector('#garden-fox')).getPropertyValue('--wear-scarf').trim(); const seen = [btn('scarf').textContent, btn('sunhat').textContent, btn('sunhat').disabled, worn()]; btn('scarf').click(); seen.push(btn('scarf').textContent); btn('scarf').click(); for (let i = 0; i < 50 && worn() !== 'inline'; i += 1) await wait(100); const bench = document.querySelector('[data-thing=bench]').getBoundingClientRect().width > 0; const kite = document.querySelector('[data-thing=kite]').getBoundingClientRect().width > 0; return [...seen, btn('scarf').textContent, worn(), document.querySelector('#shop-acorns').textContent.trim(), bench, kite].join('|'); })()" 2>&1 | tr -d '"')"
[ "$SHOP" = "Buy for 10|8 more acorns|true|none|Yes, buy for 10|Take off|inline|2 acorns|true|false" ] && step_ok "the shop sells a scarf, and the fox wears it" || step_fail "the shop sells a scarf, and the fox wears it (got '$SHOP')"
playwright-cli unroute "**/api/shop" >/dev/null 2>&1
playwright-cli unroute "**/api/shop/scarf" >/dev/null 2>&1
[ "$GARDEN" = "1|3|The flowers at the front are from your last Great Day. Tap one to see what you did." ] && step_ok "the plant of a Great Day grows on the island" || step_fail "the plant of a Great Day grows on the island (got '$GARDEN')"
playwright-cli unroute "**/api/quests" >/dev/null 2>&1
playwright-cli reload >/dev/null 2>&1; sleep 1
# ---- 5.22 notifications: an expired subscription is renewed on load ----------

echo "-- notification renewal (mocked push service)"
RENEW="$(playwright-cli --raw eval "(async () => {
  let sub = null; const posts = [];
  const made = { endpoint: 'https://push.example.com/new', getKey: () => new Uint8Array([1]).buffer };
  PushManager.prototype.getSubscription = async () => sub;
  PushManager.prototype.subscribe = async () => (sub = made);
  Object.defineProperty(Notification, 'permission', { configurable: true, get: () => 'granted' });
  const real = window.fetch;
  window.fetch = (url, opts) => { if (String(url).includes('/api/push/subscribe')) { posts.push(JSON.parse(opts.body).endpoint); return Promise.resolve(new Response('{}', { status: 201 })); } return real(url, opts); };
  const run = async (owner) => { sub = null; posts.length = 0; owner ? localStorage.setItem('push-user', owner) : localStorage.removeItem('push-user'); await restorePushUi('me'); return posts.length + String(!document.querySelector('#disable-push').hidden); };
  const out = [await run('me'), await run('other'), await run(null)].join('|');
  localStorage.removeItem('push-user'); window.fetch = real; return out;
})()" 2>&1 | tr -d '"')"
[ "$RENEW" = "1true|0false|0false" ] && step_ok "an expired subscription is renewed, only for the user who turned notifications on" || step_fail "an expired subscription is renewed, only for the user who turned notifications on (got '$RENEW')"
playwright-cli reload >/dev/null 2>&1; sleep 1

# ---- 5.25 weight-display radio toggle (auto-save, no Save button) -----------

echo "-- weight-display radio toggle"
# The display preference is a radio group that saves itself on change — no
# "Save settings" click. Toggling to st-lb must re-render the Journey history
# list immediately (and persist via the debounced settings PUT).
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=look]" >/dev/null 2>&1
playwright-cli click 'input[name="weight-display"][value="st-lb"]' >/dev/null 2>&1
sleep 1
playwright-cli click "[data-tab=journey]" >/dev/null 2>&1
playwright-cli click "[data-view=weight]" >/dev/null 2>&1
# The 12 st 4 lb entry (172 lb) renders as stones+pounds once st-lb is chosen;
# "12 st" only appears in this mode, so this proves the toggle took effect
# without any Save click.
assert_find "st-lb display after radio toggle (no Save)" "12 st 4"

# ---- 5.5 journey tab: charts draw on visibility ---------------------------

echo "-- journey tab (charts)"
playwright-cli click "[data-tab=journey]" >/dev/null 2>&1
assert_visibility "journey panel visible" "#tab-journey" "visible"
assert_visibility "today panel hidden on journey tab" "#tab-today" "hidden"

# Journey is one short page of small cards, and its figures are the entries of
# this run. A card opens its view; the arrow and the browser's Back close it.
TILES="$(playwright-cli --raw eval "(() => { const text = v => document.querySelector('.tile[data-view=' + v + '] strong').textContent; return [[...document.querySelectorAll('.tile')].filter(t => t.checkVisibility()).length, /^[0-9.]+ kg$/.test(text('weight')), text('exercise'), text('level').startsWith('Level '), document.querySelectorAll('.tile[data-view=weight] polyline').length, document.documentElement.scrollWidth <= innerWidth].join('|'); })()" 2>&1 | tr -d '"')"
[ "$TILES" = "8|true|0 min|true|1|true" ] && step_ok "Journey shows eight small cards" || step_fail "Journey shows eight small cards (got '$TILES')"
view_state() { playwright-cli --raw eval "[[...document.querySelectorAll('.view')].filter(v => v.checkVisibility()).map(v => v.id).join(), document.querySelector('#tab-journey .view-menu').checkVisibility(), document.activeElement.dataset.view ?? document.activeElement.textContent].join('|')" 2>&1 | tr -d '"'; }
playwright-cli click "[data-view=exercise]" >/dev/null 2>&1
VIEW="$(view_state)"
playwright-cli click "#tab-journey .view-back" >/dev/null 2>&1; sleep 0.3
VIEW="$VIEW $(view_state)"
playwright-cli click "[data-view=meals]" >/dev/null 2>&1
playwright-cli go-back >/dev/null 2>&1; sleep 0.3
VIEW="$VIEW $(view_state)"
[ "$VIEW" = "view-exercise|false|Exercise |true|exercise |true|meals" ] && step_ok "a card opens its view, the arrow and Back return to it" || step_fail "a card opens its view, the arrow and Back return to it (got '$VIEW')"

# The canvases have zero width while their view is hidden; a non-zero
# clientWidth proves each chart was redrawn when its view opened.
open_view() { playwright-cli click "[data-tab=$1]" >/dev/null 2>&1; playwright-cli click "[data-view=$2]" >/dev/null 2>&1; }
open_view journey weight
CHART_W="$(playwright-cli --raw eval "!!document.querySelector('#chart').clientWidth" 2>&1 | tr -d '"')"
if [ "$CHART_W" = "true" ]; then
  step_ok "weight chart draws on journey tab"
else
  step_fail "weight chart draws on journey tab (clientWidth=$CHART_W)"
fi

open_view journey exercise
EXERCISE_CHART_W="$(playwright-cli --raw eval "!!document.querySelector('#chart-exercise').clientWidth" 2>&1 | tr -d '"')"
if [ "$EXERCISE_CHART_W" = "true" ]; then
  step_ok "exercise chart draws on journey tab"
else
  step_fail "exercise chart draws on journey tab (clientWidth=$EXERCISE_CHART_W)"
fi

open_view journey meals
MEALS_CHART_W="$(playwright-cli --raw eval "!!document.querySelector('#chart-meals').clientWidth" 2>&1 | tr -d '"')"
if [ "$MEALS_CHART_W" = "true" ]; then
  step_ok "meals chart draws on journey tab"
else
  step_fail "meals chart draws on journey tab (clientWidth=$MEALS_CHART_W)"
fi

# ---- 5.6 world tab: island still renders after live updates -----------------

echo "-- world tab (island)"
playwright-cli click "[data-tab=world]" >/dev/null 2>&1
# The inline SVG must still render visibly here (post-quest-complete, XP > 0).
# Fresh-account stage pins (Sprout Isle, 0 / 100, one visible stage) and
# placeholder absence are asserted in section 2.75 — not duplicated here.
# NB: SVG elements expose no offsetWidth/clientWidth (HTMLElement-only), so
# measure via getBoundingClientRect.
ISLAND_VIS="$(playwright-cli --raw eval "!!document.querySelector('#world-island') && document.querySelector('#world-island').getBoundingClientRect().width > 0" 2>&1 | tr -d '"')"
if [ "$ISLAND_VIS" = "true" ]; then
  step_ok "world island svg visible"
else
  step_fail "world island svg visible (got '$ISLAND_VIS')"
fi

# ---- 5.75 theme toggle + Appearance radio (selector-only, no text pins) ----

echo "-- theme toggle"
# The Appearance radios are the control after login. The theme pref defaults to
# "system", which in the headless browser resolves to light — so first pin the
# pref to Light via the Settings Appearance radio (deterministic), then the
# toggle cycle system->light->dark->system gives exactly: dark, then back to
# the system-resolved theme. All assertions are selector-only.
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=look]" >/dev/null 2>&1
playwright-cli click 'input[name="appearance"][value="light"]' >/dev/null 2>&1
sleep 1
RADIO_THEME="$(playwright-cli --raw eval 'document.documentElement.dataset.theme' 2>&1 | tr -d '"')"
if [ "$RADIO_THEME" = "light" ]; then
  step_ok "Appearance radio (light) applies data-theme=light"
else
  step_fail "Appearance radio (light) applies data-theme=light (got '$RADIO_THEME')"
fi
set_theme dark
sleep 1
TOGGLE_THEME="$(playwright-cli --raw eval 'document.documentElement.dataset.theme' 2>&1 | tr -d '"')"
if [ "$TOGGLE_THEME" = "dark" ]; then
  step_ok "Appearance radio (dark) flips data-theme to dark"
else
  step_fail "Appearance radio (dark) flips data-theme to dark (got '$TOGGLE_THEME')"
fi
# Second click: dark -> system, which must resolve to the OS scheme the
# browser reports (live system-follow without reload, design D5).
set_theme system
sleep 1
SYSTEM_RESOLVED="$(playwright-cli --raw eval "matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'" 2>&1 | tr -d '"')"
TOGGLE_BACK="$(playwright-cli --raw eval 'document.documentElement.dataset.theme' 2>&1 | tr -d '"')"
if [ "$TOGGLE_BACK" = "$SYSTEM_RESOLVED" ]; then
  step_ok "Appearance radio (system) returns to system-resolved theme ($SYSTEM_RESOLVED)"
else
  step_fail "Appearance radio (system) returns to system-resolved theme (got '$TOGGLE_BACK', system '$SYSTEM_RESOLVED')"
fi

# Accent selection is immediate, stays active across every tab, and remains
# token-driven in both concrete themes. A fresh account starts on default green
# with no data-accent attribute.
DEFAULT_ACCENT="$(playwright-cli --raw eval "document.documentElement.hasAttribute('data-accent') ? document.documentElement.dataset.accent : 'none'" 2>&1 | tr -d '"')"
if [ "$DEFAULT_ACCENT" = "none" ]; then
  step_ok "default account has no data-accent attribute"
else
  step_fail "default account has no data-accent attribute (got '$DEFAULT_ACCENT')"
fi

playwright-cli click 'input[name="appearance"][value="light"]' >/dev/null 2>&1
playwright-cli click 'input[name="accent"][value="purple"]' >/dev/null 2>&1
sleep 1
# The attribute alone proves nothing about the CSS: assert the resolved token
# actually changed from the brand green (a wrong hex in the purple block would
# pass every static pin), and that the server persisted the choice (the
# debounced save path is invisible to attribute checks).
ACCENT_TOKEN="$(playwright-cli --raw eval "getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()" 2>&1 | tr -d '"')"
if [ "$ACCENT_TOKEN" != "#2f7d54" ] && [ -n "$ACCENT_TOKEN" ]; then
  step_ok "purple resolves a non-brand --accent token ($ACCENT_TOKEN)"
else
  step_fail "purple resolves a non-brand --accent token (got '$ACCENT_TOKEN')"
fi
THEME_COLOR="$(playwright-cli --raw eval "document.querySelector('meta[name=\"theme-color\"]').content" 2>&1 | tr -d '"')"
if [ "$THEME_COLOR" = "$ACCENT_TOKEN" ]; then
  step_ok "browser theme-color follows the accent ($THEME_COLOR)"
else
  step_fail "browser theme-color follows the accent (got '$THEME_COLOR', want '$ACCENT_TOKEN')"
fi
SETTINGS_ACCENT="$(playwright-cli --raw eval "(() => { const x = new XMLHttpRequest(); x.open('GET', '/api/settings', false); x.send(); return String(JSON.parse(x.responseText).accent); })()" 2>&1 | tr -d '"')"
if [ "$SETTINGS_ACCENT" = "purple" ]; then
  step_ok "server persisted the accent choice ($SETTINGS_ACCENT)"
else
  step_fail "server persisted the accent choice (got '$SETTINGS_ACCENT')"
fi
mkdir -p artifacts/accent-colour
for tab in today journey world me; do
  playwright-cli click "[data-tab=$tab]" >/dev/null 2>&1
  ACCENT_STATE="$(playwright-cli --raw eval "document.documentElement.dataset.accent + '|' + document.documentElement.dataset.theme + '|' + !document.querySelector('#tab-$tab').hidden" 2>&1 | tr -d '"')"
  if [ "$ACCENT_STATE" = "purple|light|true" ]; then
    step_ok "purple accent applies on $tab in light theme"
  else
    step_fail "purple accent applies on $tab in light theme (got '$ACCENT_STATE')"
  fi
  playwright-cli screenshot --filename="artifacts/accent-colour/purple-light-$tab.png" >/dev/null 2>&1
done

playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=look]" >/dev/null 2>&1
playwright-cli click 'input[name="appearance"][value="dark"]' >/dev/null 2>&1
sleep 1
for tab in today journey world me; do
  playwright-cli click "[data-tab=$tab]" >/dev/null 2>&1
  ACCENT_STATE="$(playwright-cli --raw eval "document.documentElement.dataset.accent + '|' + document.documentElement.dataset.theme + '|' + !document.querySelector('#tab-$tab').hidden" 2>&1 | tr -d '"')"
  if [ "$ACCENT_STATE" = "purple|dark|true" ]; then
    step_ok "purple accent applies on $tab in dark theme"
  else
    step_fail "purple accent applies on $tab in dark theme (got '$ACCENT_STATE')"
  fi
  playwright-cli screenshot --filename="artifacts/accent-colour/purple-dark-$tab.png" >/dev/null 2>&1
done

# ---- 6. rewards + screenshot -----------------------------------------------

echo "-- rewards / capture"
# Checkpoints live on the Today tab; switch back before asserting.
playwright-cli click "[data-tab=today]" >/dev/null 2>&1
assert_find "checkpoints section visible" "Checkpoints"
# milestone strip (UI refinement): achieved milestones render as one-line dots;
# pending ones are hidden; the next milestone is text-only. At this point the
# smoke account (wizard 88.8 kg + 12 st 4 lb yesterday) has 0 earned checkpoints
# (current 88.8 > baseline 78.0), so the EMPTY state shows only the .milestone-next
# line — no dots, no strip container. Text pin: prefix match, never the exact
# parenthetical (display-unit dependent).
MILESTONE_DOTS="$(playwright-cli --raw eval "document.querySelectorAll('.milestone-dot').length" 2>&1 | tr -d '"')"
if [ "$MILESTONE_DOTS" = "0" ]; then
  step_ok "milestone strip empty state: no earned dots ($MILESTONE_DOTS)"
else
  step_fail "milestone strip empty state: no earned dots (count='$MILESTONE_DOTS')"
fi
MILESTONE_STRIP_PRESENT="$(playwright-cli --raw eval "!!document.querySelector('#milestone-strip')" 2>&1 | tr -d '"')"
if [ "$MILESTONE_STRIP_PRESENT" = "false" ]; then
  step_ok "milestone strip container absent in empty state"
else
  step_fail "milestone strip container absent in empty state (got '$MILESTONE_STRIP_PRESENT')"
fi
MILESTONE_NEXT="$(playwright-cli --raw eval "document.querySelector('.milestone-next')?.textContent.trim()" 2>&1 | tr -d '"')"
case "$MILESTONE_NEXT" in
  "Next: 10%"*) step_ok "milestone-next names the next checkpoint ($MILESTONE_NEXT)" ;;
  *) step_fail "milestone-next names the next checkpoint (got '$MILESTONE_NEXT')" ;;
esac
playwright-cli screenshot --filename="smoke-ui.png" >/dev/null 2>&1
[ -f smoke-ui.png ] && step_ok "screenshot saved (smoke-ui.png)" || step_fail "screenshot saved"

# ---- 6.9 phone health data (R4) ---------------------------------------------
# Make a key on Me, send data as a phone does, and see the charts on Journey.
# Runs last because the steps change which quests can appear.
echo "-- phone health data"
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=import]" >/dev/null 2>&1
playwright-cli click "#import-create" >/dev/null 2>&1; sleep 1
IMPORT_HEADER="$(playwright-cli --raw eval "document.querySelector('#import-header').value" 2>&1 | tr -d '"')"
IMPORT_URL="$(playwright-cli --raw eval "document.querySelector('#import-url').value" 2>&1 | tr -d '"')"
IMPORT_REPLY="$(curl -s -X POST "$IMPORT_URL" -H "Authorization: $IMPORT_HEADER" -H 'Content-Type: application/json' \
  -d "{\"steps\":[{\"date\":\"$ST_DATE\",\"count\":4200},{\"date\":\"$TEST_DATE\",\"count\":6100}],\"sleep\":[{\"session_end_time\":\"${ST_DATE}T07:00:00+00:00\",\"duration_seconds\":27000}]}")"
case "$IMPORT_REPLY" in
  *'"steps":2,"sleep":1'*) step_ok "import accepts data with the key from Me" ;;
  *) step_fail "import accepts data with the key from Me (got '$IMPORT_REPLY')" ;;
esac
playwright-cli reload >/dev/null 2>&1; sleep 2
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=import]" >/dev/null 2>&1
IMPORT_STATE="$(playwright-cli --raw eval "document.querySelector('#import-key-new').hidden + '|' + document.querySelector('#import-header').value + '|' + document.querySelector('#import-status').textContent.startsWith('Last data received') + '|' + document.querySelector('#import-create').textContent" 2>&1 | tr -d '"')"
[ "$IMPORT_STATE" = "true||true|Replace key" ] && step_ok "import key is shown once and its use is reported" || step_fail "import key is shown once and its use is reported (got '$IMPORT_STATE')"
HEALTH_CHARTS=""
for n in steps sleep; do
  open_view journey "$n"; sleep 0.5
  HEALTH_CHARTS="$HEALTH_CHARTS$(playwright-cli --raw eval "(() => { const c = document.querySelector('#chart-$n'); return c.checkVisibility() && c.width > 0 && c.getContext('2d').getImageData(0, 0, c.width, c.height).data.some((v) => v > 0) && document.querySelector('.tile[data-view=$n] strong').textContent; })()" 2>&1 | tr -d '"')|"
done
[ "$HEALTH_CHARTS" = "6,100|7 h 30 min|" ] && step_ok "steps and sleep have a card and a chart" || step_fail "steps and sleep have a card and a chart (got '$HEALTH_CHARTS')"

# A better day beats the record that this browser saw on the last load.
RECORD_ROW="$(playwright-cli --raw eval "document.querySelector('[data-record=most_steps] .record-value')?.textContent + '|' + document.querySelectorAll('.active-week').length" 2>&1 | tr -d '"')"
[ "$RECORD_ROW" = "6,100 steps|4" ] && step_ok "records card shows the best day and four weeks" || step_fail "records card shows the best day and four weeks (got '$RECORD_ROW')"
curl -s -o /dev/null -X POST "$IMPORT_URL" -H "Authorization: $IMPORT_HEADER" -H 'Content-Type: application/json' \
  -d "{\"steps\":[{\"date\":\"$ST_DATE\",\"count\":9300}]}"
playwright-cli reload >/dev/null 2>&1
RECORD_TOAST=""
for _ in $(seq 20); do
  RECORD_TOAST="$(playwright-cli --raw eval "document.querySelector('#toast').textContent" 2>&1 | tr -d '"')"
  case "$RECORD_TOAST" in "New record"*) break ;; esac
  sleep 0.5
done
[ "$RECORD_TOAST" = "New record: most steps in a day, 9,300 steps" ] && step_ok "a new record shows a message" || step_fail "a new record shows a message (got '$RECORD_TOAST')"
playwright-cli click "[data-tab=journey]" >/dev/null 2>&1; sleep 1

# ---- 6.94 the coach (R6) -------------------------------------------------------
echo
echo "-- the coach"
coach_eval() { playwright-cli --raw eval "$1" 2>&1 | tr -d '"'; }
coach_ask() {
  playwright-cli click "#coach-open" >/dev/null 2>&1; sleep 1
  playwright-cli fill "#coach-text" "$1" >/dev/null 2>&1
  playwright-cli click "#coach-read" >/dev/null 2>&1; sleep 1
}
COACH_SHOWN="['#coach-help', '#coach-change', '#coach-wishes', '#coach-yes', '#coach-undo', '#coach-emergency'].map(s => Number(document.querySelector(s).checkVisibility())).join('')"
close_rewards
coach_eval "switchTab('today')" >/dev/null
coach_ask "I have chest pain when I walk"
COACH="$(coach_eval "[$COACH_SHOWN, document.querySelector('#coach-reply').textContent.includes('call 999'), document.querySelector('#quiet-today').dataset.quiet].join('|')")"
[ "$COACH" = "100011|true|true" ] && step_ok "coach: a worrying message shows the help numbers and a quiet day" || step_fail "coach: a worrying message shows the help numbers and a quiet day (got '$COACH')"
playwright-cli click "#coach-undo" >/dev/null 2>&1; sleep 1
COACH="$(coach_eval "[document.querySelector('#log-flow').open, document.querySelector('#quiet-today').dataset.quiet, document.querySelector('#coach-text').value === ''].join('|')")"
[ "$COACH" = "false|false|true" ] && step_ok "coach: the quiet day can be undone" || step_fail "coach: the quiet day can be undone (got '$COACH')"
coach_ask "I am tired"
COACH="$(coach_eval "$COACH_SHOWN")"
playwright-cli route "**/api/coach/wish" --body='{"kind":"none","reply":"Would this suit you?","offer":{"kind":"swap","quest_id":1,"old_title":"A","title":"B","key":"real_break","level":null},"quiet_started":false,"help":false}' --content-type=application/json >/dev/null 2>&1
playwright-cli click "#coach-wishes [data-want=easier]" >/dev/null 2>&1; sleep 1
COACH="$COACH|$(coach_eval "$COACH_SHOWN + '|' + document.querySelector('#coach-change').textContent")"
playwright-cli unroute "**/api/coach/wish" >/dev/null 2>&1
playwright-cli click "#coach-yes" >/dev/null 2>&1; sleep 1
COACH="$COACH|$(coach_eval "document.querySelector('#log-flow').open + '|' + document.querySelector('#log-error').textContent.startsWith('Could not change the day')")"
[ "$COACH" = "101001|110101|A → B|true|true" ] && step_ok "coach: without the model, the numbers, the buttons and one offer show" || step_fail "coach: without the model, the numbers, the buttons and one offer show (got '$COACH')"
playwright-cli press Escape >/dev/null 2>&1

# ---- 6.95 tell the fox (R5) --------------------------------------------------
# The model is faked: one URL gives the state (GET) and the proposals (POST).
echo "-- tell the fox"
tell_eval() { playwright-cli --raw eval "$1" 2>&1 | tr -d '"'; }
tell_route() { playwright-cli route "**/api/log/parse" "$@" --content-type=application/json >/dev/null 2>&1; }
TELL_TILE="$(tell_eval "document.querySelector('[data-add=tell]').hidden")"
[ "$TELL_TILE" = "true" ] && step_ok "the tell tile is hidden when the server has no model" || step_fail "the tell tile is hidden when the server has no model (got '$TELL_TILE')"

TELL_WALK='{"kind":"exercise","date":"'"$TEST_DATE"'","exercise_type":"walk","duration_min":20}'
TELL_GYM='{"kind":"exercise","date":"'"$TEST_DATE"'","exercise_type":"gym","duration_min":null}'
TELL_MEAL='{"kind":"meal","date":"'"$TEST_DATE"'","calories":350,"calories_estimated":true,"description":"cheese <b>sandwich</b>"}'
tell_route --body='{"enabled":true,"entries":['"$TELL_WALK,$TELL_MEAL,$TELL_GYM"']}'
tell_eval "loadData()" >/dev/null; sleep 1
open_log tell
playwright-cli fill "#tell-text" "20 minute walk, a cheese sandwich and the gym" >/dev/null 2>&1
playwright-cli press Enter >/dev/null 2>&1
sleep 1
TELL_CARDS="$(tell_eval "[document.querySelector('#log-question').textContent, ...[...document.querySelectorAll('.tell-card')].map(c => c.dataset.kind + ':' + (c.querySelector('[type=number]').value || 'empty')), document.querySelector('.tell-estimate') !== null, document.querySelector('.tell-card [data-field=description]').value, document.querySelector('#tell-save').textContent].join('|')")"
[ "$TELL_CARDS" = "Is this right?|exercise:20|meal:350|exercise:empty|true|cheese <b>sandwich</b>|Save all 3" ] && step_ok "one sentence gives three cards to check" || step_fail "one sentence gives three cards to check (got '$TELL_CARDS')"

# A missing number stops the save. Then: correct the meal, fill in the gym, and refuse the meal once.
playwright-cli click "#tell-save" >/dev/null 2>&1
TELL_BLOCKED="$(tell_eval "document.querySelectorAll('.tell-card').length + '|' + document.activeElement.dataset.field")"
playwright-cli click '.tell-card[data-kind="meal"] [data-by="50"]' >/dev/null 2>&1
playwright-cli click '.tell-card [data-set][data-value="45"]' >/dev/null 2>&1
playwright-cli route "**/api/meals" --status=422 --body='{"detail":"bad meal"}' --content-type=application/json >/dev/null 2>&1
playwright-cli click "#tell-save" >/dev/null 2>&1
sleep 1
TELL_FAILED="$(tell_eval "[document.querySelectorAll('.tell-card').length, document.querySelector('.tell-card .error').textContent, document.querySelector('#log-error').textContent, document.querySelector('.tell-estimate') !== null, document.querySelector('#reward').open].join('|')")"
playwright-cli unroute "**/api/meals" >/dev/null 2>&1
[ "$TELL_BLOCKED $TELL_FAILED" = "3|duration_min 1|Save failed: 422: bad meal|2 saved, 1 not saved. Try again.|false|false" ] && step_ok "a missing number stops the save, and a refused entry stays with its error" || step_fail "a missing number stops the save, and a refused entry stays with its error (got '$TELL_BLOCKED $TELL_FAILED')"
playwright-cli click "#tell-save" >/dev/null 2>&1
sleep 2
TELL_SAVED="$(tell_eval "(async () => { const walks = (await fetchJson('/api/exercise')).entries.filter(e => e.duration_min === 20 || e.duration_min === 45).map(e => e.exercise_type).sort(); const meal = [...document.querySelectorAll('#meal-list .entry-row')].find(r => r.querySelector('.entry-description')); return [document.querySelector('#log-flow').open, walks.join(), meal.querySelector('.entry-calories').textContent, meal.querySelector('.entry-description').textContent].join('|'); })()")"
[ "$TELL_SAVED" = "false|gym,walk|400.0 kcal|cheese <b>sandwich</b>" ] && step_ok "the second save sends only the failed entry, and the history shows the food" || step_fail "the second save sends only the failed entry, and the history shows the food (got '$TELL_SAVED')"

# A meal can be kept by its name. It is then a button, and the fox knows it.
open_log meal
playwright-cli click "#meal-keep" >/dev/null 2>&1
playwright-cli click '#meal-form [type=submit]' >/dev/null 2>&1
KEEP_BLOCKED="$(tell_eval "document.querySelector('#log-flow').open + '|' + document.activeElement.id")"
playwright-cli fill "#meal-name" "Breakfast <i>" >/dev/null 2>&1
playwright-cli fill "#meal-calories" "420" >/dev/null 2>&1
playwright-cli click '#meal-form [type=submit]' >/dev/null 2>&1
sleep 2
open_log meal
playwright-cli click '#saved-meal-picks button' >/dev/null 2>&1
KEPT="$(tell_eval "[document.querySelector('#meal-calories').value, document.querySelector('#meal-name').value, document.querySelector('#saved-meal-picks').textContent, document.querySelector('#saved-meal-list').textContent].join('|')")"
playwright-cli press Escape >/dev/null 2>&1
[ "$KEEP_BLOCKED $KEPT" = "true|meal-name 420|Breakfast <i>|Breakfast <i>, 420 kcal|Breakfast <i>, 420 kcal×" ] && step_ok "a kept meal needs a name, and is then a button and a row" || step_fail "a kept meal needs a name, and is then a button and a row (got '$KEEP_BLOCKED $KEPT')"

playwright-cli unroute "**/api/log/parse" >/dev/null 2>&1
tell_route --body='{"enabled":true,"entries":[{"kind":"meal","date":"'"$TEST_DATE"'","calories":420,"calories_estimated":false,"description":"Breakfast","saved_meal":"Breakfast"}]}'
open_log tell
playwright-cli fill "#tell-text" "had breakfast" >/dev/null 2>&1
playwright-cli click "#tell-read" >/dev/null 2>&1
sleep 1
TELL_KEPT="$(tell_eval "document.querySelector('.tell-card [data-field=calories]').value + '|' + document.querySelector('.tell-estimate').textContent")"
playwright-cli click "#tell-save" >/dev/null 2>&1
sleep 2
TELL_KEPT="$TELL_KEPT|$(tell_eval "document.querySelector('#meal-list .entry-calories').textContent + '|' + document.querySelector('#meal-list .entry-description').textContent")"
[ "$TELL_KEPT" = "420|The calories are from your saved meal.|420.0 kcal|Breakfast" ] && step_ok "one sentence logs a saved meal" || step_fail "one sentence logs a saved meal (got '$TELL_KEPT')"

# A tap on the fox opens the sentence, from the island and from a place, and the
# words go to the coach. A fox that sleeps only wakes. Without the model, the coach opens.
# The night step above left a bedtime that can be in the future.
close_rewards
FOX_TAP="$(tell_eval "(async () => { tending = true; const flow = document.querySelector('#log-flow'); const open = () => [...document.querySelectorAll('.log-kind')].filter(k => flow.open && !k.hidden).map(k => k.id).join() || 'none'; const tap = async (id) => { const el = document.querySelector(id); el.scrollIntoView({ block: 'center' }); await wait(200); const b = el.querySelector('.fox-hit').getBoundingClientRect(); const top = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2); top.dispatchEvent(new MouseEvent('click', { bubbles: true })); await wait(100); return open() + (top.closest('.fox-walker') ? '' : ' under ' + (top.id || top.tagName)); }; const out = []; localStorage.removeItem('fox-slept-at'); setFoxAsleep(false); switchTab('today'); out.push(await tap('#garden-fox')); document.querySelector('#tell-text').value = 'I am tired'; document.querySelector('#tell-feel').click(); await wait(100); out.push(open(), document.querySelector('#coach-text').value); flow.close(); await wait(100); switchTab('world'); out.push(await tap('#valley-fox')); flow.close(); setFoxAsleep(true); out.push(await tap('#valley-fox'), foxSleeps); valleyPlaces = valleyPlaces.map(p => ({ ...p, level: 1 })); openPlace('pond'); out.push(await tap('#place-fox'), document.querySelector('#place').open); flow.close(); document.querySelector('[data-add=tell]').hidden = true; switchTab('today'); out.push(await tap('#garden-fox')); flow.close(); document.querySelector('[data-add=tell]').hidden = false; tending = false; return out.join('|'); })()")"
[ "$FOX_TAP" = "log-tell|log-coach|I am tired|log-tell|none|false|log-tell|false|log-coach" ] && step_ok "a tap on the fox opens the sentence or the coach" || step_fail "a tap on the fox opens the sentence or the coach (got '$FOX_TAP')"

# On a narrow phone, each edit form stays inside its card.
playwright-cli resize 360 740 >/dev/null 2>&1
EDIT_FIT=""
for EDIT in "weight entry-list" "exercise exercise-list" "meals meal-list"; do
  read -r EDIT_VIEW EDIT_LIST <<<"$EDIT"
  open_view journey "$EDIT_VIEW"
  EDIT_FIT="$EDIT_FIT$(tell_eval "(() => { const list = document.querySelector('#$EDIT_LIST'); list.querySelector('.entry-edit-btn').click(); const card = list.closest('.card').getBoundingClientRect(); const parts = [...list.querySelectorAll('.entry-edit > *')].filter(e => e.checkVisibility()); return parts.length > 4 && parts.every(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.left >= card.left && r.right <= card.right; }) && document.documentElement.scrollWidth <= innerWidth; })()") "
  tell_eval "[...document.querySelectorAll('#$EDIT_LIST .entry-edit button')].find(b => b.textContent === 'Cancel').click()" >/dev/null
done
playwright-cli resize 1920 1080 >/dev/null 2>&1
[ "$EDIT_FIT" = "true true true " ] && step_ok "the edit forms fit in their cards on a phone" || step_fail "the edit forms fit in their cards on a phone (got '$EDIT_FIT')"

# A recipe photo: the server reads it in the background, and the user continues.
# The page must not ask the server while no fake answer is set.
recipe_route() { tell_eval "clearTimeout(recipeTimer)" >/dev/null; playwright-cli unroute "**/api/recipe/read*" >/dev/null 2>&1; playwright-cli route "**/api/recipe/read*" --body='{"job":{"id":"r1","date":"'"$ST_DATE"'","time":"18:30",'"$1"'}}' --content-type=application/json >/dev/null 2>&1; tell_eval "(() => { if (recipeJob?.state === 'reading') recipeTimer = setTimeout(checkRecipe, 500); })()" >/dev/null; }
photo_pick() { tell_eval "(async () => { const c = document.createElement('canvas'); c.width = 3200; c.height = 800; c.getContext('2d').fillRect(0, 0, 9, 9); const blob = await new Promise((r) => c.toBlob(r, 'image/png')); const files = new DataTransfer(); files.items.add(new File([$1], 'r.png', { type: 'image/png' })); const real = window.fetch; window.fetch = async (url, o) => { if (url === '/api/plate/read') { const sent = JSON.parse(o.body); window.sentPlate = [atob(sent.photo).slice(0, 2) === '\\u00ff\\u00d8', sent.name, sent.weight_g].join(); } if (url.startsWith('/api/recipe/read?date=')) { const b = await createImageBitmap(o.body); window.sentPhoto = [o.body.type, b.width, b.height].join(); } return real(url, o); }; const input = document.querySelector('${2:-#recipe-file}'); input.files = files.files; input.dispatchEvent(new Event('change')); for (let i = 0; i < 100 && document.querySelector('#log-flow').getAttribute('aria-busy') === 'true'; i += 1) await wait(100); await wait(300); window.fetch = real; })()" >/dev/null; }
recipe_row() { tell_eval "['#recipe-job', '#recipe-job-open'].map(id => document.querySelector(id).checkVisibility()).join('|') + '|' + document.querySelector('#recipe-job-text').textContent"; }
recipe_sum() { tell_eval "[document.querySelector('#meal-calories').value, document.querySelector('#meal-form').checkValidity()].join('|')"; }
RECIPE_FIELDS='"title":"Chilli <b>","servings":4,"other_servings":null,"other_printed_kcal":null,"left_out":[],"unused":0,"read_twice":true'
RECIPE_FOODS='"ingredients":[{"text":"1 1/4kg beef <i>","other":"11/4kg beef <i>","ask":true,"food":{"name":"beef","grams":500,"kcal":870,"nutrients":{"protein":100,"carbs":0,"sugar":0,"fat":40,"saturates":8,"fibre":0,"salt":2}},"other_food":{"name":"beef","grams":1100,"kcal":1870,"nutrients":{"protein":200,"carbs":0,"sugar":0,"fat":40,"saturates":8,"fibre":0,"salt":2}}},{"text":"1 tbsp oil","other":null,"ask":false,"food":{"name":"oil","grams":15,"kcal":130,"nutrients":{"protein":0,"carbs":0,"sugar":0,"fat":40,"saturates":8,"fibre":0,"salt":2}},"other_food":null},{"text":"rice","other":null,"ask":false,"food":{"name":"rice","grams":0,"kcal":0},"other_food":null}]'
recipe_route '"state":"reading","recipe":null'
# The fox is at the back of the scene, where the card of the recipe comes.
tell_eval "(async () => { tending = true; await todayFox.tend({ x: 155, y: 240 }, 'water'); tending = false; })()" >/dev/null
open_log meal
photo_pick blob
RECIPE_WAIT="$(tell_eval "[window.sentPhoto, document.querySelector('#log-flow').open].join('|')")|$(recipe_row)"
RECIPE_FOX="$(tell_eval "(async () => { for (let i = 0; i < 80 && todayFox.busy; i += 1) await wait(100); const fox = document.querySelector('#garden-fox'); return [fox.dataset.mood, fox.dataset.pose, fox.getBoundingClientRect().top > document.querySelector('#recipe-job').getBoundingClientRect().bottom].join('|'); })()")"
[ "$RECIPE_WAIT" = "image/jpeg,3000,750|false|true|false|I am reading your recipe. I will tell you when it is ready." ] && step_ok "the user continues while the server reads a recipe photo" || step_fail "the user continues while the server reads a recipe photo (got '$RECIPE_WAIT')"
recipe_route '"state":"ready","recipe":{"printed_kcal":null,'"$RECIPE_FIELDS,$RECIPE_FOODS"'}'
sleep 6
RECIPE_READY="$(recipe_row)"
RECIPE_FOX="$RECIPE_FOX|$(tell_eval "[document.querySelector('#garden-fox').dataset.mood !== 'read', document.querySelector('#log-fox').dataset.pose].join('|')")"
[ "$RECIPE_FOX" = "read|read|true|true|think" ] && step_ok "the fox comes to the front and holds a book only while the server reads a recipe" || step_fail "the fox comes to the front and holds a book only while the server reads a recipe (got '$RECIPE_FOX')"
[ "$RECIPE_READY" = "true|true|Your recipe is ready." ] && step_ok "Today says when the recipe is ready" || step_fail "Today says when the recipe is ready (got '$RECIPE_READY')"
close_rewards
playwright-cli click "#recipe-job-open" >/dev/null 2>&1
sleep 1
RECIPE_ASK="$(recipe_sum)|$(tell_eval "[document.querySelector('#recipe-questions').textContent, document.querySelector('#meal-name').value, document.querySelector('#meal-date').value === '$ST_DATE', document.querySelector('#meal-time').value, document.querySelector('#photo-note').textContent.includes('no amount: rice.')].join('|')")"
[ "$RECIPE_ASK" = "250|false|Which is correct?1 1/4kg beef <i> (870 kcal)11/4kg beef <i> (1870 kcal)|Chilli <b>|true|18:30|true" ] && step_ok "a doubtful amount is a question that stops the save" || step_fail "a doubtful amount is a question that stops the save (got '$RECIPE_ASK')"
playwright-cli click "#recipe-questions label:last-of-type input" >/dev/null 2>&1
RECIPE_SUM="$(recipe_sum)"
playwright-cli click "#recipe-questions label:first-of-type input" >/dev/null 2>&1
RECIPE_SUM="$RECIPE_SUM|$(recipe_sum)"
playwright-cli fill "#recipe-makes" "5" >/dev/null 2>&1
playwright-cli fill "#recipe-eaten" "1.5" >/dev/null 2>&1
RECIPE_SUM="$RECIPE_SUM|$(recipe_sum)|$(tell_eval "document.querySelector('#photo-foods').textContent")"
RECIPE_NUTRIENTS="$(tell_eval "[document.querySelector('#recipe-nutrients').textContent, mealSource.calories, mealSource.nutrients.protein].join('|')")"
[ "$RECIPE_NUTRIENTS" = "Rough estimate: Protein 30.0 g, fibre 0.0 g, carbohydrate 0.0 g, sugar 0.0 g, fat 24.0 g, saturated fat 4.8 g, salt 1.2 g.|300|30" ] && step_ok "a recipe photo gives a rough estimate of the nutrients" || step_fail "a recipe photo gives a rough estimate of the nutrients (got '$RECIPE_NUTRIENTS')"
[ "$RECIPE_SUM" = "500|true|250|true|300|true|1 1/4kg beef <i>, 500 g: 870 kcal1 tbsp oil, 15 g: 130 kcal" ] && step_ok "the answer and the portions change the calories" || step_fail "the answer and the portions change the calories (got '$RECIPE_SUM')"
playwright-cli fill "#recipe-makes" "0" >/dev/null 2>&1
RECIPE_HIDDEN="$(tell_eval "(() => { const form = document.querySelector('#meal-form'); const before = form.checkValidity(); document.querySelector('#saved-meal-picks button').click(); return before + '|' + form.checkValidity(); })()")"
[ "$RECIPE_HIDDEN" = "false|true" ] && step_ok "a saved meal can be logged after a recipe with a wrong number" || step_fail "a saved meal can be logged after a recipe with a wrong number (got '$RECIPE_HIDDEN')"
photo_pick "'not a photo'"
RECIPE_BAD="$(tell_eval "[document.querySelector('#log-error').textContent, document.querySelector('#photo-result').checkVisibility(), document.querySelector('#meal-form [type=submit]').disabled].join('|')")"
[ "$RECIPE_BAD" = "I cannot open this photo. Try a different one.|false|false" ] && step_ok "a broken photo says so" || step_fail "a broken photo says so (got '$RECIPE_BAD')"
playwright-cli press Escape >/dev/null 2>&1
recipe_route '"state":"ready","recipe":{"printed_kcal":380,'"$RECIPE_FIELDS,$RECIPE_FOODS"'}'
tell_eval "checkRecipe()" >/dev/null
playwright-cli click "#recipe-job-open" >/dev/null 2>&1
sleep 1
RECIPE_PRINTED="$(recipe_sum)|$(tell_eval "[document.querySelector('#recipe-makes-label').checkVisibility(), document.querySelector('#photo-note').textContent, document.querySelector('#recipe-questions').childElementCount, mealSource.nutrients.protein].join('|')")"
[ "$RECIPE_PRINTED" = "380|true|false|The recipe says 380 kcal for one portion.|0|25" ] && step_ok "printed calories win" || step_fail "printed calories win (got '$RECIPE_PRINTED')"
playwright-cli click "#meal-form [type=submit]" >/dev/null 2>&1
sleep 2
playwright-cli unroute "**/api/recipe/read*" >/dev/null 2>&1
RECIPE_SAVED="$(recipe_row)|$(tell_eval "localStorage.getItem('recipe-job')")"
close_rewards
tell_eval "(async () => { localStorage.setItem('recipe-job', 'gone'); await checkRecipe(); })()" >/dev/null
RECIPE_SAVED="$RECIPE_SAVED|$(recipe_row)"
playwright-cli click "#recipe-job-drop" >/dev/null 2>&1
RECIPE_SAVED="$RECIPE_SAVED|$(recipe_row | cut -d'|' -f1)"
echo "recipe after the save: $RECIPE_SAVED"
case "$RECIPE_SAVED" in "false|false|"*"|null|true|true|I no longer have your recipe. Please send the photo again.|false") step_ok "a saved recipe leaves Today, and a lost one says so" ;; *) step_fail "a saved recipe leaves Today, and a lost one says so (got '$RECIPE_SAVED')" ;; esac
PLATE='"foods":[{"name":"eggs <b>","grams":120,"kcal":180},{"name":"toast","grams":80,"kcal":200}]'
playwright-cli route "**/api/plate/read" --body='{"plate":{"weighed":true,'"$PLATE"'}}' --content-type=application/json >/dev/null 2>&1
open_log meal
playwright-cli click "#plate-pick" >/dev/null 2>&1
playwright-cli fill "#plate-name" "Eggs on toast" >/dev/null 2>&1
playwright-cli fill "#plate-weight" "200" >/dev/null 2>&1
photo_pick blob "#plate-file"
PLATE_SEEN="$(tell_eval "[window.sentPlate, document.querySelector('#meal-calories').value, document.querySelector('#meal-name').value, document.querySelector('#photo-foods').textContent, document.querySelector('#recipe-portions').checkVisibility(), document.querySelector('#photo-note').textContent.includes('your weight')].join('|')")"
photo_pick "'not a photo'" "#plate-file"
playwright-cli fill "#plate-weight" "9000" >/dev/null 2>&1
playwright-cli click "#plate-pick" >/dev/null 2>&1
PLATE_BAD="$(tell_eval "[document.querySelector('#meal-calories').value, document.querySelector('#meal-name').value, document.querySelector('#plate-weight').checkValidity()].join('|')")"
[ "$PLATE_BAD" = "||true" ] && step_ok "a broken new photo clears the last estimate, and closed boxes do not stop the form" || step_fail "a broken new photo clears the last estimate, and closed boxes do not stop the form (got '$PLATE_BAD')"
playwright-cli press Escape >/dev/null 2>&1
playwright-cli unroute "**/api/plate/read" >/dev/null 2>&1
[ "$PLATE_SEEN" = "true,Eggs on toast,200|380|Eggs on toast|eggs <b>, 120 g: 180 kcaltoast, 80 g: 200 kcal|false|true" ] && step_ok "a plate photo is sent with its name and weight, and fills the calories" || step_fail "a plate photo is sent with its name and weight, and fills the calories (got '$PLATE_SEEN')"

# A drawn barcode stands in for the camera, and the real reader reads it.
playwright-cli route "**/api/packet" --body='{"enabled":true,"food":{"name":"Baked Beans <b>","brand":"Heinz","unit":"g","pack":415,"serving":207.5,"kcal":81,"protein":4.8,"carbs":null,"sugar":4.3,"fat":0.4,"saturates":0.1,"fibre":3.9,"salt":0.6,"doubtful":false}}' --content-type=application/json >/dev/null 2>&1
tell_eval "(() => { window.realMedia = navigator.mediaDevices.getUserMedia; navigator.mediaDevices.getUserMedia = async () => { const c = document.createElement('canvas'); c.width = 1280; c.height = 720; const g = c.getContext('2d'); const L = ['0001101', '0011001', '0010011', '0111101', '0100011', '0110001', '0101111', '0111011', '0110111', '0001011']; const flip = (s) => [...s].map((b) => 1 - b).join(''); const code = '5000157024671'; const odd = 'LGGLLG'; const bits = '101' + [...code.slice(1, 7)].map((d, i) => (odd[i] === 'L' ? L[d] : [...flip(L[d])].reverse().join(''))).join('') + '01010' + [...code.slice(7)].map((d) => flip(L[d])).join('') + '101'; const draw = () => { g.fillStyle = '#fff'; g.fillRect(0, 0, 1280, 720); g.fillStyle = '#000'; [...bits].forEach((b, i) => { if (b === '1') g.fillRect(260 + i * 8, 200, 8, 300); }); }; draw(); setInterval(draw, 100); const s = c.captureStream(10); window.packetTrack = s.getTracks()[0]; return s; }; })()" >/dev/null
tell_eval "loadPackets()" >/dev/null; sleep 1
open_log meal
playwright-cli click "#packet-pick" >/dev/null 2>&1
PACKET="$(tell_eval "(async () => { for (let i = 0; i < 100 && document.querySelector('#packet-result').hidden; i += 1) await wait(100); return [document.querySelector('#packet-name').textContent, document.querySelector('#meal-calories').value, window.packetTrack.readyState, document.querySelector('#packet-scan').hidden, performance.getEntriesByType('resource').some((r) => !r.name.startsWith(location.origin) && !r.name.startsWith('blob:') && !r.name.startsWith('data:'))].join('|'); })()")"
[ "$PACKET" = "Heinz Baked Beans <b>|168|ended|true|false" ] && step_ok "the camera reads a barcode, stops, and nothing comes from another website" || step_fail "the camera reads a barcode, stops, and nothing comes from another website (got '$PACKET')"
playwright-cli fill "#packet-eaten" "100" >/dev/null 2>&1
PACKET="$(tell_eval "[document.querySelector('#meal-calories').value, document.querySelector('#packet-nutrients').textContent.startsWith('Protein 4.8 g, fibre 3.9 g'), document.querySelector('#meal-name').value].join('|')")"
playwright-cli click "#packet-pick" >/dev/null 2>&1; sleep 1
playwright-cli press Escape >/dev/null 2>&1; sleep 1
PACKET="$PACKET|$(tell_eval "[window.packetTrack.readyState, document.querySelector('#packet-eaten').value].join('|')")"
[ "$PACKET" = "81|true|Heinz Baked Beans <b>|ended|" ] && step_ok "the amount changes the calories, and the camera stops when the steps close" || step_fail "the amount changes the calories, and the camera stops when the steps close (got '$PACKET')"
tell_eval "navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('no', 'NotAllowedError'); }" >/dev/null
open_log meal
playwright-cli click "#packet-pick" >/dev/null 2>&1; sleep 1
PACKET="$(tell_eval "document.querySelector('#packet-hint').textContent.startsWith('I need the camera.')")"
playwright-cli fill "#packet-code" "5000157024672" >/dev/null 2>&1
playwright-cli press Enter >/dev/null 2>&1; sleep 1
PACKET="$PACKET|$(tell_eval "document.querySelector('#packet-hint').textContent.includes('one digit is wrong')")"
playwright-cli unroute "**/api/packet" >/dev/null 2>&1
playwright-cli route "**/api/packet" --body='{"food":null}' --content-type=application/json >/dev/null 2>&1
playwright-cli fill "#packet-code" "5000157024671" >/dev/null 2>&1
playwright-cli click "#packet-find" >/dev/null 2>&1; sleep 1
PACKET="$PACKET|$(tell_eval "[document.querySelector('#packet-hint').textContent.startsWith('I do not know packet 5000157024671.'), document.querySelector('#log-flow').open, document.querySelector('#meal-form').checkValidity()].join('|')")"
playwright-cli press Escape >/dev/null 2>&1
playwright-cli unroute "**/api/packet" >/dev/null 2>&1
tell_eval "navigator.mediaDevices.getUserMedia = window.realMedia" >/dev/null
[ "$PACKET" = "true|true|true|true|true" ] && step_ok "without a camera the user types the number, and an unknown packet says so" || step_fail "without a camera the user types the number, and an unknown packet says so (got '$PACKET')"

# A saved packet keeps its nutrients, and a different amount in Journey changes them.
playwright-cli route "**/api/packet" --body='{"food":{"name":"Smoke beans","brand":"","unit":"g","pack":400,"serving":200,"kcal":80,"protein":5,"carbs":null,"sugar":null,"fat":null,"saturates":null,"fibre":4,"salt":0.5,"doubtful":false}}' --content-type=application/json >/dev/null 2>&1
open_log meal
tell_eval "(async () => { document.querySelector('#packet').hidden = false; await findPacket('5000157024671'); document.querySelector('#meal-form').requestSubmit(); })()" >/dev/null
sleep 2
close_rewards
playwright-cli unroute "**/api/packet" >/dev/null 2>&1
MEAL_NUTRIENTS="(() => { const row = [...document.querySelectorAll('#meal-list li')].find((li) => li.textContent.includes('Smoke beans')); return [document.querySelector('#day-nutrients-title').textContent, document.querySelector('#day-nutrients').hidden, /^Protein\\d+ gfrom \\d+ of \\d+ meals?Fibre\\d+ g/.test(document.querySelector('#day-nutrients-list').textContent), row.querySelector('.entry-nutrients p').textContent].join('|'); })()"
NUTRIENTS="$(tell_eval "$MEAL_NUTRIENTS")"
tell_eval "(async () => { const meal = chartData.mealEntries.find((entry) => entry.description === 'Smoke beans'); await saveMeal(meal.id, { date: meal.date, time: null, calories: 80, description: 'Smoke beans' }); })()" >/dev/null
sleep 1
NUTRIENTS="$NUTRIENTS / $(tell_eval "$MEAL_NUTRIENTS" | sed 's/.*|//')"
tell_eval "deleteMeal(chartData.mealEntries.find((entry) => entry.description === 'Smoke beans').id)" >/dev/null
sleep 1
close_rewards
[ "$NUTRIENTS" = "Protein and fibre today|false|true|Protein 10.0 g, fibre 8.0 g, salt 1.0 g. / Protein 5.0 g, fibre 4.0 g, salt 0.5 g." ] && step_ok "a packet gives its nutrients to the meal and the day, and they follow the amount" || step_fail "a packet gives its nutrients to the meal and the day, and they follow the amount (got '$NUTRIENTS')"

# A tone stands in for the microphone; the server answer is fixed.
playwright-cli unroute "**/api/log/parse" >/dev/null 2>&1
tell_route --body='{"enabled":true,"dictation":true,"entries":[]}'
playwright-cli route "**/api/dictate" --body='{"text":"and a banana"}' --content-type=application/json >/dev/null 2>&1
tell_eval "navigator.mediaDevices.getUserMedia = async () => { const c = new AudioContext(); const o = c.createOscillator(); const d = c.createMediaStreamDestination(); o.connect(d); o.start(); window.micTrack = d.stream.getTracks()[0]; return d.stream; }" >/dev/null
tell_eval "loadTell()" >/dev/null; sleep 1
open_log tell
FOX_GAP="$(tell_eval "(() => { const s = document.querySelector('#tell-speak').getBoundingClientRect(); const r = document.querySelector('#tell-read').getBoundingClientRect(); return s.width >= 48 && s.width < 60 && s.height >= 48 && r.left - s.right >= 80; })()")"
[ "$FOX_GAP" = "true" ] && step_ok "Speak is a small button far from Read it" || step_fail "Speak is a small button far from Read it (got '$FOX_GAP')"
playwright-cli fill "#tell-text" "toast" >/dev/null 2>&1
playwright-cli click "#tell-speak" >/dev/null 2>&1; sleep 1
SPOKEN="$(tell_eval "document.querySelector('#tell-speak').textContent + '|' + document.querySelector('#tell-read').disabled")"
playwright-cli click "#tell-speak" >/dev/null 2>&1; sleep 1
SPOKEN="$SPOKEN|$(tell_eval "[document.querySelector('#tell-text').value, document.querySelector('#tell-speak').textContent, document.querySelector('#tell-read').disabled, window.micTrack.readyState, document.querySelector('#log-error').textContent].join('|')")"
playwright-cli click "#tell-speak" >/dev/null 2>&1; sleep 1
SPOKEN="$SPOKEN|$(tell_eval "window.micTrack.readyState")"
playwright-cli press Escape >/dev/null 2>&1; sleep 1
SPOKEN="$SPOKEN|$(tell_eval "window.micTrack.readyState")"
playwright-cli unroute "**/api/dictate" >/dev/null 2>&1
[ "$SPOKEN" = "Stop|true|toast and a banana|Speak|false|ended||live|ended" ] && step_ok "spoken words go after the typed words, and the microphone stops" || step_fail "spoken words go after the typed words, and the microphone stops (got '$SPOKEN')"

playwright-cli unroute "**/api/log/parse" >/dev/null 2>&1
tell_route --status=503 --body='{"detail":"not available"}'
open_log tell
playwright-cli fill "#tell-text" "a banana" >/dev/null 2>&1
playwright-cli click "#tell-read" >/dev/null 2>&1
sleep 1
TELL_OFF="$(tell_eval "[document.querySelector('#log-error').textContent, document.querySelector('#tell-text').value, document.querySelector('#tell-read').disabled].join('|')")"
playwright-cli click "#tell-manual" >/dev/null 2>&1
TELL_OFF="$TELL_OFF|$(tell_eval "document.querySelector('#log-flow').open + '|' + document.querySelector('#add-sheet').open")"
playwright-cli press Escape >/dev/null 2>&1
playwright-cli unroute "**/api/log/parse" >/dev/null 2>&1
[ "$TELL_OFF" = "I cannot read sentences at the moment.|a banana|false|false|true" ] && step_ok "without the model the fox says so and offers the normal buttons" || step_fail "without the model the fox says so and offers the normal buttons (got '$TELL_OFF')"

# ---- 6.9 friends (R10): the other person is a second account over the API ----

echo "-- friends"
FRIEND_JAR="$(mktemp)"
FRIEND_NAME="pal$(date +%s)"
friend_api() { # method, path, body
  curl -s -b "$FRIEND_JAR" -c "$FRIEND_JAR" -X "$1" -H "Content-Type: application/json" -d "${3:-{\}}" "$BASE_URL$2"
}
friend_eval() { playwright-cli --raw eval "$1" 2>&1 | tr -d '"'; }
friend_api POST /api/auth/register "{\"username\":\"$FRIEND_NAME\",\"password\":\"$TEST_PASSWORD\",\"email\":\"$FRIEND_NAME@example.com\",\"invite_code\":\"$TEST_INVITE\"}" >/dev/null
FRIEND_CODE="$(friend_api POST /api/friends/code | sed -E 's/.*"code":"([A-Z0-9]+)".*/\1/')"
playwright-cli click "[data-tab=world]" >/dev/null 2>&1; sleep 1
ALONE="$(friend_eval "document.querySelector('#friends-card').hidden")"
[ "$ALONE" = "true" ] && step_ok "the Island page has no friends card without a friend" || step_fail "the Island page has no friends card without a friend (got '$ALONE')"
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=friends]" >/dev/null 2>&1
playwright-cli fill "#friend-code-in" "WRONGONE" >/dev/null 2>&1
playwright-cli click "#friend-form button" >/dev/null 2>&1; sleep 1
CONNECTED="$(friend_eval "document.querySelector('#friend-error').textContent")"
playwright-cli fill "#friend-code-in" "${FRIEND_CODE,,}" >/dev/null 2>&1
playwright-cli click "#friend-form button" >/dev/null 2>&1; sleep 1
CONNECTED="$CONNECTED|$(friend_eval "document.querySelector('#friend-confirm-text').textContent.includes('$FRIEND_NAME') + '|' + document.querySelector('#friend-choices-card').hidden")"
playwright-cli click "#friend-connect" >/dev/null 2>&1; sleep 1
CONNECTED="$CONNECTED|$(friend_eval "document.querySelector('#friend-choices legend').textContent === '$FRIEND_NAME'")"
[ "$CONNECTED" = "this code does not work, ask for a new one|true|true|true" ] && step_ok "a friend code shows the name first, then connects" || step_fail "a friend code shows the name first, then connects (got '$CONNECTED')"

playwright-cli click "#friend-choices [data-choice=share_activity]" >/dev/null 2>&1; sleep 1
SHARED="$(friend_eval "document.querySelector('#friend-choices [data-choice=share_activity]').checked + '|' + document.activeElement.dataset.choice")|$(friend_api GET /api/friends | grep -c '"activity":{')"
playwright-cli click "#friend-choices [data-choice=paused]" >/dev/null 2>&1; sleep 1
SHARED="$SHARED|$(friend_api GET /api/friends | grep -c '"progress":null,"plant":null')"
playwright-cli click "#friend-choices [data-choice=paused]" >/dev/null 2>&1; sleep 1
[ "$SHARED" = "true|share_activity|1|1" ] && step_ok "the choices of the user decide what the friend gets" || step_fail "the choices of the user decide what the friend gets (got '$SHARED')"

playwright-cli click "#friend-code-make" >/dev/null 2>&1; sleep 1
MADE="$(friend_eval "/^[A-Z2-9]{4}-[A-Z2-9]{4}$/.test(document.querySelector('#friend-code').textContent)")"
playwright-cli click "#friend-code-stop" >/dev/null 2>&1; sleep 1
MADE="$MADE|$(friend_eval "document.querySelector('#friend-code-new').hidden + '|' + document.querySelector('#friend-code').textContent")"
[ "$MADE" = "true|true|" ] && step_ok "Me makes a friend code and stops it" || step_fail "Me makes a friend code and stops it (got '$MADE')"

SMOKE_ID="$(friend_api GET /api/friends | sed -E 's/.*"friends":\[\{"id":([0-9]+).*/\1/')"
friend_api POST "/api/friends/$SMOKE_ID/cheer" '{"key":"proud"}' >/dev/null
playwright-cli click "[data-tab=world]" >/dev/null 2>&1; sleep 1
CHEERED="$(friend_eval "document.querySelector('.friend-cheer').textContent.endsWith('I am proud of you!') + '|' + !!document.querySelector('.shared-plant .shared-stem') + '|' + document.querySelector('.friend-cheers').hidden")"
playwright-cli resize 390 844 >/dev/null 2>&1
playwright-cli click "[data-garden]" >/dev/null 2>&1; sleep 1
GARDEN="$(friend_eval "[document.querySelector('#friend-garden').open, document.querySelector('#pair-title').textContent === 'You and $FRIEND_NAME', !!document.querySelector('#pair-plant .shared-stem'), document.querySelectorAll('#pair-friend .bud-leaf').length, document.querySelectorAll('#pair-friend .bud-petals').length, /until the next stage|starts on Monday/.test(document.querySelector('#pair-plant-text').textContent), document.querySelector('#friend-garden').scrollWidth <= innerWidth].join('|')")"
playwright-cli screenshot --filename="artifacts/r2-completion-s6/friend-garden.png" >/dev/null 2>&1
[ "$GARDEN" = "true|true|true|3|0|true|true" ] && step_ok "the garden shows the shared plant and the friend's plant" || step_fail "the garden shows the shared plant and the friend's plant (got '$GARDEN')"
playwright-cli click "[id^=pair-open]" >/dev/null 2>&1
playwright-cli click "#pair-actions [data-cheer=great]" >/dev/null 2>&1; sleep 1
CHEERED="$CHEERED|$(friend_eval "document.querySelectorAll('[data-cheer]').length + '|' + document.querySelector('#pair-actions .hint').textContent")|$(friend_api GET /api/friends | grep -c '"cheer":"Great work today!"')"
[ "$CHEERED" = "true|true|true|0|You sent a cheer today.|1" ] && step_ok "cheers go both ways, and the shared plant grows" || step_fail "cheers go both ways, and the shared plant grows (got '$CHEERED')"
playwright-cli press Escape >/dev/null 2>&1
playwright-cli resize 1920 1080 >/dev/null 2>&1

# A meal that two friends ate together: the friend sends one, and the user sends one back.
PAL_MEAL="$(friend_api POST /api/meals "{\"date\":\"$TEST_DATE\",\"calories\":900,\"description\":\"Chilli <b>\"}" | sed -E 's/.*"id":([0-9]+).*/\1/')"
friend_api POST "/api/friends/$SMOKE_ID/meal" "{\"meal_id\":$PAL_MEAL,\"portions\":1.5}" >/dev/null
playwright-cli click "[data-tab=today]" >/dev/null 2>&1
friend_eval "loadSharedMeals()" >/dev/null
TOGETHER="$(friend_eval "document.querySelector('#shared-meal').checkVisibility() + '|' + document.querySelector('#shared-meal-text').textContent.replace('$FRIEND_NAME', 'pal')")"
playwright-cli resize 390 800 >/dev/null 2>&1
playwright-cli screenshot --filename="artifacts/r2-completion-s6/shared-meal.png" >/dev/null 2>&1
playwright-cli click "#shared-meal-add" >/dev/null 2>&1
playwright-cli fill "#shared-eaten" "0.5" >/dev/null 2>&1
playwright-cli screenshot --filename="artifacts/r2-completion-s6/shared-meal-form.png" >/dev/null 2>&1
TOGETHER="$TOGETHER|$(friend_eval "[document.querySelector('#meal-calories').value, document.querySelector('#meal-name').value, document.querySelector('#meal-together').hidden].join('|')")"
playwright-cli click "#meal-form .log-save" >/dev/null 2>&1; sleep 2
close_rewards
TOGETHER="$TOGETHER|$(friend_eval "(async () => [document.querySelector('#shared-meal').hidden, (await fetchJson('/api/meal-shares')).shares.length, (await fetchJson('/api/meals')).entries.filter(m => m.description === 'Chilli <b>' && m.calories === 300).length].join('|'))()")"
[ "$TOGETHER" = "true|pal shared a meal: Chilli <b>. One portion is about 600 kcal.|300|Chilli <b>|true|true|0|1" ] && step_ok "a meal from a friend is logged only after the user saves it" || step_fail "a meal from a friend is logged only after the user saves it (got '$TOGETHER')"
open_log meal
playwright-cli fill "#meal-name" "Soup" >/dev/null 2>&1
playwright-cli click "#meal-share" >/dev/null 2>&1
playwright-cli screenshot --filename="artifacts/r2-completion-s6/meal-together.png" >/dev/null 2>&1
SENT="$(friend_eval "document.querySelector('#meal-share-with').selectedOptions[0].textContent === '$FRIEND_NAME'")"
playwright-cli click "#meal-form .log-save" >/dev/null 2>&1; sleep 2
close_rewards
SENT="$SENT|$(friend_api GET /api/meal-shares | grep -c '"name":"Soup","calories":500')"
playwright-cli resize 1920 1080 >/dev/null 2>&1
open_view journey meals
SENT="$SENT|$(friend_eval "(async () => { const row = [...document.querySelectorAll('#meal-list li')].find(li => li.textContent.includes('Chilli <b>')); row.querySelector('.entry-edit-btn').click(); const send = [...row.querySelectorAll('button')].find(b => b.textContent === 'Send to $FRIEND_NAME'); send.click(); await wait(1000); return send.disabled; })()")|$(friend_api GET /api/meal-shares | grep -o '"id"' | wc -l)"
[ "$SENT" = "true|1|true|2" ] && step_ok "the user sends a new meal and a logged meal to a friend" || step_fail "the user sends a new meal and a logged meal to a friend (got '$SENT')"

playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=friends]" >/dev/null 2>&1; sleep 1
friend_eval "window.confirm = () => true" >/dev/null
playwright-cli click "#friend-choices button" >/dev/null 2>&1; sleep 1
REMOVED="$(friend_eval "document.querySelector('#friend-choices-card').hidden + '|' + document.querySelector('#friends-card').hidden")|$(friend_api GET /api/friends | grep -c '"friends":\[\]')"
rm -f "$FRIEND_JAR"
[ "$REMOVED" = "true|true|1" ] && step_ok "remove ends the friendship for both" || step_fail "remove ends the friendship for both (got '$REMOVED')"

# ---- 7. logout returns to the gate -----------------------------------------

echo "-- logout"
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=account]" >/dev/null 2>&1
change_password() { # current, new, confirm -> the last toast
  playwright-cli fill "#password-current" "$1" >/dev/null 2>&1; playwright-cli fill "#password-new" "$2" >/dev/null 2>&1; playwright-cli fill "#password-confirm" "$3" >/dev/null 2>&1
  playwright-cli click "#password-form button" >/dev/null 2>&1; sleep 1
  playwright-cli --raw eval "[...document.querySelectorAll('.toast')].at(-1)?.textContent" 2>&1 | tr -d '"'
}
CHANGED="$(change_password "$TEST_PASSWORD" "${TEST_PASSWORD}4" "${TEST_PASSWORD}5")|$(change_password wrong-one "${TEST_PASSWORD}4" "${TEST_PASSWORD}4")|$(change_password "$TEST_PASSWORD" "${TEST_PASSWORD}4" "${TEST_PASSWORD}4")"
CHANGED="$CHANGED|$(playwright-cli --raw eval "[...document.querySelectorAll('#password-form [type=password]')].every(f => f.value === '')" 2>&1 | tr -d '"')"
[ "$CHANGED" = "Passwords do not match|Password not changed: the current password is wrong|Password changed|true" ] && step_ok "Account changes the password after a check of the current one" || step_fail "Account changes the password after a check of the current one (got '$CHANGED')"
playwright-cli click "#logout-btn" >/dev/null 2>&1
sleep 1

FORGOTTEN="$(playwright-cli --raw eval "[prevEarned, prevLevel, prevQuestStatus, prevAchievementKeys, prevCollectibleKeys, prevWorldStage].every(v => v === null)" 2>&1 | tr -d '"')"
[ "$FORGOTTEN" = "true" ] && step_ok "logout forgets the progress of the user" || step_fail "logout forgets the progress of the user (got '$FORGOTTEN')"
assert_visibility "tracker hidden after logout" "#tracker" "hidden"
assert_visibility "auth screen shown after logout" "#auth-screen" "visible"
assert_find "auth screen shows login again" "Log in"
playwright-cli click "#theme-toggle" >/dev/null 2>&1
LOGIN_FRAME="$(playwright-cli --raw eval "String(document.querySelector('#theme-toggle').offsetParent !== null) + '|' + document.querySelector('#topbar').hidden" 2>&1 | tr -d '"')"
[ "$LOGIN_FRAME" = "true|true" ] && step_ok "login screen shows the theme toggle and no progress bar" || step_fail "login screen shows the theme toggle and no progress bar (got '$LOGIN_FRAME')"

# ---- 8. delete the account -------------------------------------------------

echo "-- delete account"
login_again() {
  playwright-cli fill "#auth-username" "$TEST_USER" >/dev/null 2>&1
  playwright-cli fill "#auth-password" "${TEST_PASSWORD}4" >/dev/null 2>&1
  playwright-cli click "#auth-form button[type=submit]" >/dev/null 2>&1; sleep 2
}
login_again
playwright-cli click "[data-tab=me]" >/dev/null 2>&1
playwright-cli click "[data-view=account]" >/dev/null 2>&1
playwright-cli --raw eval "window.confirm = () => true" >/dev/null 2>&1
DELETED=""
for password in wrong-one "${TEST_PASSWORD}4"; do
  playwright-cli fill "#delete-password" "$password" >/dev/null 2>&1
  playwright-cli click "#delete-form button" >/dev/null 2>&1; sleep 1
  DELETED="$DELETED$(playwright-cli --raw eval "document.querySelector('.toast').textContent + '|' + document.querySelector('#auth-screen').hidden" 2>&1 | tr -d '"')|"
done
login_again
DELETED="$DELETED$(playwright-cli --raw eval "document.querySelector('#auth-screen').hidden" 2>&1 | tr -d '"')"
[ "$DELETED" = "Account not deleted: the password is wrong|true|Your account is deleted|false|false" ] && step_ok "Account deletes the account after a check of the password" || step_fail "Account deletes the account after a check of the password (got '$DELETED')"

echo ""
echo "== Result: $PASS passed, $FAIL failed"
if [ "$FAIL" -gt 0 ]; then
  printf '   failed steps: %s\n' "${FAILED_STEPS[*]}"
  exit 1
fi
echo "   UI smoke test PASSED"
