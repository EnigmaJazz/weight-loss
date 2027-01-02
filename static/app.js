/* Thrivefox — vanilla JS SPA.
 * Formats the API's raw values (kg + lb + stone + BMI) for display.
 * Rounding to one decimal is done here, never in the API. */
"use strict";

const $ = (id) => document.getElementById(id);
const toastEl = $("toast");

/* Exercise-type allowlist mirroring constants.EXERCISE_TYPES (the drift guard
 * test pins this literal to the server constant). Drives the exercise buttons
 * in the logging steps; the server validates against the same allowlist. */
const EXERCISE_TYPES = ["walk", "run", "gym", "cycling", "swim", "other"];

/* Habit-type allowlist mirroring constants.HABIT_TYPES (the drift guard test
 * pins this literal to the server constant, same as EXERCISE_TYPES). The habit
 * check-in UI that consumes it ships with the Today surface (S4a); until then
 * the literal only pins the catalogue so UI and server cannot drift. */
const HABIT_TYPES = ["water", "fruit_veg", "home_cooked", "sleep_routine"];

/* Accent-colour allowlist mirroring constants.ACCENT_COLORS (the drift guard
 * test pins this literal to the server constant). Drives the accent radio
 * group in Me; the server validates against the same allowlist. */
const ACCENT_COLORS = ["purple", "teal", "blue", "green", "orange"];

/* ---- formatting -------------------------------------------------------- */
/* fmt1/weightLabel/summaryLabel live in static/format.js (index.html loads it
 * before app.js) so node:test can pin the exact display contract. */
const { foxAsleep, fmt1, islandPlants, valleyText, newValleyLevels, newVisitors, shopAction, weekTitle, weightLabel, weightImperial, stoneLbToKg, ftInToCm, formatDate, unitPref, chronological, exerciseMinutesPerWeek, caloriesPerDay, weightKgFromBmi, bmiFromKg, healthyRange, classifyBmi, targetRangeHint, goalProgress, checkpointThresholds, kgToImperial, milestoneNextLabel, newAchievementKeys, shouldCelebrate, resolveTheme, resolveAccent, thresholdForLevel, levelFromXp, xpIntoNext, worldStage, stageChanged, iconForDomain, questReward, rewardScreen, weeklyMetDiff, collectibleKeysetDiff, enqueueCelebrations, habitLabel, validateMood, recentCheckins, RECORD_LABELS, recordValue, newRecords, plantState, questStatusChanged, stepValue, stoneAndLb, dailyTotals, minutesThisWeek, miniBars, miniLine, weightChange, fitWithin, barcodeDigits, packetTitle, packetAmounts, packetCalories, packetNutrients, nutrientsText, keptNutrients, dayNutrients, recipeCalories, recipeNutrients, recipeFood, recipeText, recipeNotes, recipeJobRow, samplesToPcm, joinSpeech, tellRequest, coachOfferText, coachRequest, MOOD_LABELS, friendLines, sharedMealText, mealFriends, sharedPlantText, sharedPlantNext, sharedPlantArt } = globalThis.WeightFormat;
const { TENDING, PLAY, drawTask, drawPlay, createGardener } = globalThis.Gardener;
const { MOMENTS, WINDY_KMH, drawMoment } = globalThis.Moments;
const { drawPlace, foxScale, PLACE_SPOTS, THING_STANDS } = globalThis.Places;
const { NIGHT, skyAt, timeOf, weatherLook, weatherArt } = globalThis.Sky;
const { createSounds, layersNow } = globalThis.Sounds;
const {
  normalizeUsername,
  validateUsername,
  validatePassword,
  normalizeEmail,
  validateEmail,
} = globalThis.AuthForm;

/* Which imperial form follows kg in every weight label: "lb" (total pounds)
 * or "st-lb" (stones + pounds). Set from the persisted settings on each
 * loadData(); the default is lb mode. */
let displayUnit = "lb";

function bmiLabel(bmi) {
  return bmi == null ? "—" : fmt1(bmi);
}

function reducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/* `onTap` runs when the user taps the message. */
function toast(msg, onTap = null) {
  toastEl.textContent = msg;
  toastEl.onclick = onTap;
  toastEl.hidden = false;
  // Class-swap reveal: paint the base state first so the .is-visible
  // opacity/transform transition actually animates (no @starting-style).
  if (reducedMotion()) toastEl.classList.add("is-visible");
  else requestAnimationFrame(() => toastEl.classList.add("is-visible"));
  clearTimeout(toast._t);
  toast._t = setTimeout(() => {
    toastEl.classList.remove("is-visible");
    toastEl.hidden = true;
  }, 3000);
}

/* ---- the sounds (sounds.js) ---- */

/* Off until the user turns them on. null: the user did not answer yet. */
const soundChoice = () => localStorage.getItem("sound-effects");
const islandSounds = () => localStorage.getItem("sound-island") === "1";
const soundVolume = () => Number(localStorage.getItem("sound-volume") ?? 70);
const SOUND_IDLE_MS = 10_000;
let soundBox = null; // { ctx, out, sounds, idle }

/* A browser permits sound only after a tap, so each tap wakes it. It rests
 * again when no sound plays, to save the battery. */
function wakeSounds() {
  if (soundChoice() !== "1" && !islandSounds()) return;
  if (!soundBox) {
    if (navigator.audioSession) navigator.audioSession.type = "ambient"; // the music of another app goes on
    const ctx = new AudioContext();
    const out = ctx.createGain();
    out.connect(ctx.destination);
    soundBox = { ctx, out, sounds: createSounds(ctx, out), idle: null };
  }
  const { ctx, out } = soundBox;
  out.gain.value = (soundVolume() / 100) ** 2 * 1.6; // the ear hears equal steps
  if (ctx.state !== "running") ctx.resume().catch(() => {}); // the next tap tries again
  restSounds();
}

function restSounds() {
  clearTimeout(soundBox.idle);
  soundBox.idle = setTimeout(() => { if (!layersOn.size) void soundBox.ctx.suspend(); }, SOUND_IDLE_MS);
}

function playSound(name) {
  if (soundChoice() !== "1" || document.hidden) return;
  wakeSounds();
  soundBox.sounds.play(name);
}

/* The background of the island: what plays now, as "name level" and how to stop
 * it. It plays only while the user sees the island, and never while the
 * microphone is on. */
const layersOn = new Map();
const LAYER_TURN_S = 3;

function mixIsland() {
  const plays = islandSounds() && !document.hidden && !trackerEl.hidden && !$("tab-world").hidden && !speech;
  const { sky: weather, wind_kmh: wind = 0 } = skyNow?.weather ?? {};
  const night = foxSleeps || skyAt(Date.now(), skyNow?.place ?? undefined).night > 0.5;
  const wanted = plays ? layersNow({ night, weather, windy: wind >= WINDY_KMH, place: placeKey }) : {};
  const keys = Object.entries(wanted).map((layer) => layer.join(" "));
  for (const [key, stop] of layersOn) {
    if (keys.includes(key)) continue;
    stop(plays ? LAYER_TURN_S : 0.4);
    layersOn.delete(key);
    restSounds();
  }
  if (plays) wakeSounds();
  for (const key of keys) {
    const [name, level] = key.split(" ");
    if (!layersOn.has(key)) layersOn.set(key, soundBox.sounds.startLayer(name, { fade: LAYER_TURN_S, level: Number(level) }));
  }
}

function renderSounds() {
  $("sound-effects").checked = soundChoice() === "1";
  $("sound-volume").value = soundVolume();
  $("sound-island").checked = islandSounds();
  $("sound-volume").disabled = soundChoice() !== "1" && !islandSounds();
  $("sound-news").hidden = soundChoice() !== null;
}

function chooseSounds(on) {
  localStorage.setItem("sound-effects", on ? "1" : "0");
  renderSounds();
  playSound("quest");
}

function chooseIslandSounds(on) {
  localStorage.setItem("sound-island", on ? "1" : "0");
  renderSounds();
  mixIsland();
}

/* The sound of each celebration. The others are quiet. */
const celebrationSound = (ev) => ({ quest_done: "quest", level_up: "level", collectible_first_earn: "plant", valley_level: "level", valley_visitor: ev.key })[ev.type];

/* Celebration queue (S6): producers stage, one flush per load plays finished
 * quests > level > collectible > the rest. The first three fill the screen;
 * the others are toasts, so they wait until the screen is closed. */

let celebrationQueue = [];
let celebrationProcessing = false;

function enqueueCelebrationEvents(events) {
  celebrationQueue.push(...(events ?? []));
}

async function flushCelebrationQueue() {
  if (celebrationProcessing) return;
  celebrationProcessing = true;
  try {
    while (celebrationQueue.length) {
      celebrationQueue = enqueueCelebrations(celebrationQueue);
      if (celebrationQueue.length && !fillsScreen(celebrationQueue[0])) openFreshBuds();
      await showCelebration(celebrationQueue.shift());
    }
  } finally {
    openFreshBuds();
    celebrationProcessing = false;
  }
}

const wait = (ms = 3000) => new Promise((resolve) => setTimeout(resolve, ms));

const fillsScreen = (ev) => ["quest_done", "level_up", "collectible_first_earn"].includes(ev.type);

async function showCelebration(ev) {
  const sound = celebrationSound(ev);
  if (sound) playSound(sound);
  if (fillsScreen(ev)) {
    return showReward(rewardScreen(ev, journeyData.records?.current_streak));
  }
  const show = {
    achievement: () => { if (!reducedMotion()) fireConfetti(); toast(`Achievement unlocked: ${ev.title}`); },
    weekly_met: () => toast(ev.goal === "quests" ? "Weekly quests met! +40 XP" : "Good days met! +40 XP"),
    valley_level: () => { if (!reducedMotion()) fireConfetti(); toast(`Your valley grows: ${ev.name}, level ${ev.level}`, () => openPlace(ev.key)); },
    valley_visitor: () => toast(`A new animal in your valley: ${ev.name}`),
    new_record: () => toast(`New record: ${ev.label}, ${ev.value}`),
  }[ev.type];
  if (!show) return;
  show();
  return wait();
}

function drainCelebrationSignals() {
  const events = weeklyMetSignals.splice(0).map((s) => ({ type: "weekly_met", goal: s.goal }));
  for (const s of collectibleSignals.splice(0)) {
    events.push({ type: "collectible_first_earn", keys: s.keys, titles: s.titles ?? [] });
  }
  return events;
}

/* The full-screen reward. The promise resolves when the user closes it with
 * Continue, Escape or the phone's back gesture. */
function showReward({ tone, pose, title, text, stats, plants = [] }) {
  const dialog = $("reward");
  dialog.dataset.tone = tone;
  dialog.dataset.pose = pose;
  // At most three plants fit beside the fox on a phone.
  const art = plants.slice(0, 3).map(plantArt).filter(Boolean);
  art.forEach((plant, i) => plant.setAttribute("transform", `translate(${64 + i * 38} 26) scale(2)`));
  $("reward-plants").replaceChildren(...art);
  dialog.querySelector(".reward-fox").setAttribute("viewBox", `0 0 ${64 + art.length * 38} 82`);
  dialog.dataset.plants = art.length;
  $("reward-title").textContent = title;
  $("reward-text").textContent = text;
  $("reward-stats").replaceChildren(...stats.map(([label, value]) => {
    const stat = document.createElement("div");
    const name = document.createElement("dt");
    name.textContent = label;
    const number = document.createElement("dd");
    number.textContent = value;
    stat.append(name, number);
    return stat;
  }));
  dialog.showModal();
  fireConfetti(dialog);
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => {
      for (const piece of dialog.querySelectorAll(".confetti-piece")) piece.remove();
      resolve();
    }, { once: true });
  });
}

$("reward-next").addEventListener("click", () => $("reward").close());

async function fetchJson(url, options) {
  const res = await fetch(url, options);
  if (res.status === 401) {
    // Session missing/expired/revoked: hide the tracker and return to the
    // gate. Also reached by a wrong-password login, where the gate is already
    // visible — harmless, the caller surfaces the actual error.
    showAuthScreen();
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (body.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch (_) {
      /* keep statusText */
    }
    throw new Error(`${res.status}: ${detail}`);
  }
  return res.json();
}

/* ---- authentication gate ------------------------------------------------ */

const authScreen = $("auth-screen");
const trackerEl = $("tracker");
const onboardingScreen = $("onboarding-screen");
const authForm = $("auth-form");
let authMode = "login";
let resetToken = null;

function setAuthMode(mode) {
  authMode = mode;
  const signup = mode === "signup";
  $("auth-title").textContent = signup ? "Create account" : "Log in";
  $("auth-submit").textContent = signup ? "Create account" : "Log in";
  $("auth-toggle").textContent = signup ? "Log in" : "Create account";
  $("auth-password").autocomplete = signup ? "new-password" : "current-password";
  // The email field belongs to signup (registration requires it); login needs
  // only username + password. Toggle required so the hidden field never blocks
  // submit (a hidden required input makes the browser refuse the form).
  $("auth-email").hidden = !signup;
  $("auth-email-label").hidden = !signup;
  $("auth-email").required = signup;
  $("auth-invite").hidden = !signup;
  $("auth-invite-label").hidden = !signup;
  $("auth-invite").required = signup;
}

function showAuthForm() {
  $("auth-form").hidden = false;
  $("forgot-form").hidden = true;
  $("reset-form").hidden = true;
}

function showForgotForm() {
  setAuthMode("login");
  $("auth-form").hidden = true;
  $("forgot-form").hidden = false;
  $("reset-form").hidden = true;
}

function showResetForm() {
  setAuthMode("login");
  $("auth-form").hidden = true;
  $("forgot-form").hidden = true;
  $("reset-form").hidden = false;
}

/* The brand header is for the login and set-up screens; the tracker shows the
 * progress bar in its place. */
function setSignedInFrame(signedIn) {
  $("brand-header").hidden = signedIn;
  $("topbar").hidden = !signedIn;
  document.querySelector("footer").hidden = signedIn;
}

function showAuthScreen() {
  recipeAccount += 1;
  showRecipeJob(null);
  if (openedShare) $("log-flow").close(); // the meal is for the user who signed out
  resetMealShare();
  $("password-form").reset();
  authScreen.hidden = false;
  onboardingScreen.hidden = true;
  trackerEl.hidden = true;
  mixIsland();
  setSignedInFrame(false);
  forgetProgress();
  showAuthForm();
}

/* The next user of this browser must not get rewards for the difference
 * between two accounts. */
function forgetProgress() {
  celebrationQueue = [];
  freshBuds.clear();
  gardenDay = null;
  prevValley = valleyLast = valleyVisitor = prevAlbum = null;
  $("place").close();
  renderShop({ open: false, acorns: 0, items: [] });
  skyAsked = 0;
  showSky(null);
  localStorage.removeItem("sky-phone");
  $("sky-form").reset();
  $("sky-towns").replaceChildren();
  $("delete-form").reset();
  $("friend-form").reset();
  showFriendCode("");
  askFriend(null);
  showFriendError("");
  renderFriends({ friends: [], cheers: {} });
  showSharedMeals([]);
  prevEarned = prevWorldStage = prevLevel = pendingLevelUp = null;
  prevQuestStatus = prevAchievementKeys = prevCollectibleKeys = null;
  freshPlants.clear();
}

function showTracker() {
  authScreen.hidden = true;
  onboardingScreen.hidden = true;
  trackerEl.hidden = false;
  setSignedInFrame(true);
  refreshSky();
  // A fresh login always lands on the Today tab.
  switchTab("today");
}

async function submitAuth(ev) {
  ev.preventDefault();
  const username = normalizeUsername($("auth-username").value);
  const password = $("auth-password").value;
  const usernameError = validateUsername(username);
  const passwordError = validatePassword(password);
  if (usernameError) {
    toast(usernameError);
    return;
  }
  if (passwordError) {
    toast(passwordError);
    return;
  }
  const body = { username, password };
  if (authMode === "signup") {
    const email = normalizeEmail($("auth-email").value);
    const emailError = validateEmail(email);
    if (emailError) {
      toast(emailError);
      return;
    }
    body.email = email;
    body.invite_code = $("auth-invite").value.trim();
  }
  const endpoint = authMode === "signup" ? "/api/auth/register" : "/api/auth/login";
  try {
    await fetchJson(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    $("auth-password").value = "";
    // A fresh account (or a pre-existing one without an onboarding row) is
    // flagged needs_onboarding and lands in the wizard, not the tracker.
    const me = await fetchJson("/api/auth/me");
    if (enterApp(me)) {
      await loadData();
      await restorePushUi(me.username);
    }
  } catch (err) {
    toast(`${authMode === "signup" ? "Signup" : "Login"} failed: ${err.message}`);
  }
}

async function submitForgot(ev) {
  ev.preventDefault();
  const email = normalizeEmail($("forgot-email").value);
  const emailError = validateEmail(email);
  if (emailError) {
    toast(emailError);
    return;
  }
  try {
    const res = await fetchJson("/api/auth/forgot-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email }),
    });
    // Always the same generic message — the API never reveals whether the
    // email is registered, and neither does the UI.
    $("forgot-email").value = "";
    toast(res.message || "If that email exists, a reset link is on its way");
  } catch (err) {
    toast(`Request failed: ${err.message}`);
  }
}

async function submitReset(ev) {
  ev.preventDefault();
  const password = $("reset-password").value;
  const passwordError = validatePassword(password);
  if (passwordError) {
    toast(passwordError);
    return;
  }
  if (password !== $("reset-confirm").value) {
    toast("Passwords do not match");
    return;
  }
  try {
    await fetchJson("/api/auth/reset-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: resetToken, password }),
    });
    resetToken = null;
    $("reset-password").value = "";
    $("reset-confirm").value = "";
    setAuthMode("login");
    showAuthForm();
    toast("Password reset — log in with your new password");
  } catch (err) {
    toast(`Reset failed: ${err.message}`);
  }
}

async function logout() {
  try {
    await fetchJson("/api/auth/logout", { method: "POST" });
  } catch (_) {
    /* session already gone — the gate still opens below */
  }
  leaveAccount();
}

function leaveAccount() {
  setAuthMode("login");
  $("auth-username").value = "";
  $("auth-password").value = "";
  $("import-header").value = "";
  showAuthScreen();
}

/* ---- onboarding wizard --------------------------------------------------- */

const WIZARD_STEPS = ["height", "weight", "target", "goals-lifestyle", "units", "notifications"];

function showOnboarding() {
  authScreen.hidden = true;
  trackerEl.hidden = true;
  onboardingScreen.hidden = false;
  setSignedInFrame(false);
  showWizardStep("height");
}

function showWizardStep(step) {
  for (const el of document.querySelectorAll(".wizard-step")) {
    el.hidden = el.dataset.step !== step;
  }
  // Sync the dot indicator: the active dot gets .is-current + aria-current
  // (dots are non-text, so the state must be exposed to assistive tech).
  for (const dot of document.querySelectorAll(".wizard-indicator li")) {
    const active = dot.dataset.step === step;
    dot.classList.toggle("is-current", active);
    if (active) dot.setAttribute("aria-current", "step");
    else dot.removeAttribute("aria-current");
  }
  if (step === "target") updateWizardRangeHint();
}

function currentWizardStep() {
  for (const el of document.querySelectorAll(".wizard-step")) {
    if (!el.hidden) return el.dataset.step;
  }
  return null;
}

/* Shared gate for init() and submitAuth: a flagged user gets the wizard and
 * the tracker stays hidden (spec: tracker data MUST stay hidden until
 * completion); everyone else lands on the tracker. Returns true when the
 * tracker was shown. */
function enterApp(me) {
  if (me?.needs_onboarding) {
    showOnboarding();
    return false;
  }
  showTracker();
  return true;
}

/* DOM readers for the wizard payload — the same conversions saveGoal/addEntry
 * use, so the submitted height/weight/target match what the API expects. */
function wizardHeightCm() {
  if (checkedRadio("ob-height-unit") === "ft-in") {
    const ft = $("ob-height-ft").value.trim();
    const inches = $("ob-height-in").value.trim();
    if (ft === "" || inches === "") return null;
    return ftInToCm(Number(ft), Number(inches));
  }
  const raw = $("ob-height-cm").value.trim();
  return raw === "" ? null : Number(raw);
}

function wizardWeightKg() {
  if (checkedRadio("ob-weight-unit") === "st-lb") {
    const stone = $("ob-weight-stone").value.trim();
    const lb = $("ob-weight-lb").value.trim();
    if (stone === "" || lb === "") return null;
    return stoneLbToKg(Number(stone), Number(lb));
  }
  const raw = $("ob-weight-kg").value.trim();
  return raw === "" ? null : Number(raw);
}

function wizardTargetKg() {
  if (checkedRadio("ob-target-mode") === "bmi") return null;
  if (checkedRadio("ob-target-unit") === "st-lb") {
    const stone = $("ob-target-stone").value.trim();
    const lb = $("ob-target-lb").value.trim();
    if (stone === "" || lb === "") return null;
    return stoneLbToKg(Number(stone), Number(lb));
  }
  const raw = $("ob-target-weight").value.trim();
  return raw === "" ? null : Number(raw);
}

/* Optional goals/lifestyle readers (spec user-onboarding): empty values are
 * sent as null / [] so the backend's defaults apply and a re-POST clears. */
function wizardPrimaryGoal() {
  return $("ob-primary-goal").value.trim() || null;
}

function wizardActivityLevel() {
  return $("ob-activity-level").value.trim() || null;
}

/* Values of every checked box in a named group, in DOM order (the backend
 * round-trips JSON lists with order preserved). */
function checkedValues(name) {
  return [...document.querySelectorAll(`input[name="${name}"]:checked`)].map(
    (el) => el.value
  );
}

/* One step at a time: validation runs on advance, so the Finish path (or the
 * form's Enter-to-advance submit) can trust every earlier step passed. */
function validateWizardStep(step) {
  if (step === "height") {
    if (checkedRadio("ob-height-unit") === "ft-in") {
      const ftRaw = $("ob-height-ft").value.trim();
      const inRaw = $("ob-height-in").value.trim();
      if (ftRaw === "" || inRaw === "") return "Enter both feet and inches for your height";
      const ft = Number(ftRaw);
      const inches = Number(inRaw);
      if (!(ft >= 0)) return "Feet must be 0 or more";
      if (!(inches >= 0) || inches >= 12) return "Inches must be at least 0 and less than 12";
    } else if (!(Number($("ob-height-cm").value) > 0)) {
      return "Enter your height in cm";
    }
    return null;
  }
  if (step === "weight") {
    if (checkedRadio("ob-weight-unit") === "st-lb") {
      const stoneRaw = $("ob-weight-stone").value.trim();
      const lbRaw = $("ob-weight-lb").value.trim();
      if (stoneRaw === "" || lbRaw === "") return "Enter both stone and pounds for your current weight";
      const stone = Number(stoneRaw);
      const lb = Number(lbRaw);
      if (!Number.isInteger(stone) || stone < 0) return "Stone must be a whole number, 0 or more";
      if (!(lb >= 0) || lb >= 14) return "Pounds must be at least 0 and less than 14";
      if (stone === 0 && lb === 0) return "Weight must be greater than 0";
    } else if (!(Number($("ob-weight-kg").value) > 0)) {
      return "Enter your current weight in kg";
    }
    return null;
  }
  if (step === "target") {
    if (checkedRadio("ob-target-mode") === "bmi") {
      const bmi = Number($("ob-target-bmi").value);
      if (!(bmi > 10 && bmi <= 40)) return "Target BMI must be greater than 10 and at most 40";
    } else if (checkedRadio("ob-target-unit") === "st-lb") {
      const stoneRaw = $("ob-target-stone").value.trim();
      const lbRaw = $("ob-target-lb").value.trim();
      if (stoneRaw === "" || lbRaw === "") return "Enter both stone and pounds for the target";
      const stone = Number(stoneRaw);
      const lb = Number(lbRaw);
      if (!Number.isInteger(stone) || stone < 0) return "Target stone must be a whole number, 0 or more";
      if (!(lb >= 0) || lb >= 14) return "Target pounds must be at least 0 and less than 14";
      if (stone === 0 && lb === 0) return "Target weight must be greater than 0";
    } else if (!(Number($("ob-target-weight").value) > 0)) {
      return "Enter your target weight in kg";
    }
    return null;
  }
  // units and notifications have no required fields
  return null;
}

function wizardNext() {
  const current = currentWizardStep();
  const idx = WIZARD_STEPS.indexOf(current);
  if (idx === -1 || idx === WIZARD_STEPS.length - 1) return;
  const err = validateWizardStep(current);
  if (err) {
    toast(err);
    return;
  }
  showWizardStep(WIZARD_STEPS[idx + 1]);
}

function wizardBack() {
  const current = currentWizardStep();
  const idx = WIZARD_STEPS.indexOf(current);
  if (idx > 0) showWizardStep(WIZARD_STEPS[idx - 1]);
}

function onWizardFinish() {
  const current = currentWizardStep();
  if (current !== "notifications") return;
  const err = validateWizardStep(current);
  if (err) {
    toast(err);
    return;
  }
  submitOnboarding();
}

function onWizardSubmit(ev) {
  ev.preventDefault();
  // Enter in a step field advances to the next step; on the last step it
  // finishes (mirrors the Continue/Finish buttons).
  if (currentWizardStep() === "notifications") {
    onWizardFinish();
    return;
  }
  wizardNext();
}

/* Unit-mode toggles for the wizard inputs. The hidden-required toggle mirrors
 * the settings forms: a hidden required input makes the browser refuse a
 * submit with a cryptic "not focusable" error. */
function syncWizardHeightUnitUi() {
  const ftIn = checkedRadio("ob-height-unit") === "ft-in";
  $("ob-height-cm").hidden = ftIn;
  $("ob-height-ft-in").hidden = !ftIn;
  $("ob-height-cm").required = !ftIn;
  $("ob-height-ft").required = ftIn;
  $("ob-height-in").required = ftIn;
}

function syncWizardWeightUnitUi() {
  const stLb = checkedRadio("ob-weight-unit") === "st-lb";
  $("ob-weight-kg").hidden = stLb;
  $("ob-weight-st-lb").hidden = !stLb;
  $("ob-weight-kg").required = !stLb;
  $("ob-weight-stone").required = stLb;
  $("ob-weight-lb").required = stLb;
}

function syncWizardTargetUnitUi() {
  const stLb = checkedRadio("ob-target-unit") === "st-lb";
  $("ob-target-weight").hidden = stLb;
  $("ob-target-st-lb").hidden = !stLb;
  $("ob-target-weight").required = !stLb;
  $("ob-target-stone").required = stLb;
  $("ob-target-lb").required = stLb;
}

function syncWizardTargetModeUi() {
  const bmiMode = checkedRadio("ob-target-mode") === "bmi";
  $("ob-target-weight-fields").hidden = bmiMode;
  $("ob-target-bmi-fields").hidden = !bmiMode;
}

/* Live hint on the target step: the derived kg in BMI mode and the
 * under/overweight flag use the SAME arithmetic as the server (format.js
 * mirrors units.py), so what the wizard shows matches the summary's
 * healthy_min_kg/healthy_max_kg/target_status after completion. */
function updateWizardRangeHint() {
  const heightCm = wizardHeightCm();
  const range = healthyRange(heightCm);
  const hintEl = $("ob-range-hint");
  const derivedEl = $("ob-bmi-derived");
  if (range == null) {
    hintEl.hidden = true;
    derivedEl.textContent = "";
    return;
  }
  let targetKg = null;
  let status = null;
  if (checkedRadio("ob-target-mode") === "bmi") {
    const bmiRaw = $("ob-target-bmi").value.trim();
    if (bmiRaw !== "") {
      const bmi = Number(bmiRaw);
      targetKg = weightKgFromBmi(bmi, heightCm);
      status = classifyBmi(bmi);
      derivedEl.textContent = `≈ ${fmt1(targetKg)} kg`;
    } else {
      derivedEl.textContent = "";
    }
  } else {
    targetKg = wizardTargetKg();
    status = targetKg != null ? classifyBmi(bmiFromKg(targetKg, heightCm)) : null;
  }
  const hint = targetRangeHint(targetKg, range[0], range[1], status);
  if (hint) {
    hintEl.textContent = hint.message;
    hintEl.classList.toggle("target-out-of-range", hint.outOfRange);
    hintEl.hidden = false;
  } else {
    hintEl.hidden = true;
  }
}

async function submitOnboarding() {
  const payload = {
    height_cm: wizardHeightCm(),
    weight_kg: wizardWeightKg(),
    weight_unit: unitPref(checkedRadio("ob-weight-unit"), "kg"),
    height_unit: unitPref(checkedRadio("ob-height-unit"), "cm"),
    target_unit: unitPref(checkedRadio("ob-target-unit"), "kg"),
    weight_display: unitPref(checkedRadio("ob-weight-display"), "lb"),
    tip_time: $("ob-tip-time").value.trim(),
    reminder_time: $("ob-reminder-time").value.trim(),
    reminder_weekday: Number($("ob-reminder-weekday").value),
    exercise_time: $("ob-exercise-time").value.trim(),
    primary_goal: wizardPrimaryGoal(),
    secondary_goals: checkedValues("ob-secondary-goals"),
    health_domains: checkedValues("ob-health-domains"),
    activity_level: wizardActivityLevel(),
  };
  if (checkedRadio("ob-target-mode") === "bmi") {
    payload.target_bmi = Number($("ob-target-bmi").value);
  } else {
    payload.target_weight = wizardTargetKg();
  }
  try {
    await fetchJson("/api/onboarding", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    toast("Welcome! Your tracker is set up");
    onboardingScreen.hidden = true;
    showTracker();
    await loadData();
  } catch (err) {
    toast(`Setup failed: ${err.message}`);
  }
}

/* ---- data -------------------------------------------------------------- */

// Cached API payloads the charts redraw from when the Journey tab becomes
// visible (the canvases have zero width while their panel is hidden, so the
// charts are drawn on visibility, not just at load time).
let chartData = { weightEntries: [], weightSummary: null, exerciseEntries: [], mealEntries: [], savedMeals: [], health: { steps: [], sleep: [] }, rewards: null };

// Last earned-checkpoint count seen by loadData. null until the first load
// so the first render is always suppressed (design §Confetti).
let prevEarned = null;

// Last earned-achievement key set from a SUCCESSFUL read. null until the first
// fulfilled /api/achievements response, so the first render never celebrates;
// only re-stored on success, so a failed read cannot reset the diff (design
// §Celebration).
let prevAchievementKeys = null;

// Celebration read-diff state (S6): null until the first successful read.
let prevLevel = null;
let pendingLevelUp = null;
let prevQuestStatus = null;
// Last World island stage from a SUCCESSFUL render. null until the first
// fulfilled /api/xp render, so the first render never celebrates; only
// re-stored after a successful render, so a failed read cannot reset the
// stage-up diff (design §SPA; spec 'Stage-Up Celebration').
let prevWorldStage = null;

// Last earned-collectible key set from a SUCCESSFUL read (null until the
// first fulfilled read); only re-stored on success so a failed read cannot
// reset the first-earn diff (spec 'Collectible First-Earn Signal').
let prevCollectibleKeys = null;

// Collectible first-earn signal seam (spec 'Collectible First-Earn Signal'):
// newly earned keys since the previous successful read queue as minimal
// pending signals for the S6 queue; S5 never consumes or celebrates them.
let collectibleSignals = [];

/* The collectibles of this visit that did not grow on the island yet: each one
 * plays its animation the first time that the user sees the Island. */
const freshPlants = new Set();

async function loadData() {
  const [weight, rewards, settings, me, exercise, meals, streaks, saved] = await Promise.all([
    fetchJson("/api/weight"),
    fetchJson("/api/rewards"),
    fetchJson("/api/settings"),
    fetchJson("/api/auth/me"),
    fetchJson("/api/exercise"),
    fetchJson("/api/meals"),
    fetchJson("/api/streaks"),
    fetchJson("/api/saved-meals"),
  ]);
  chartData.savedMeals = saved.meals;
  chartData.weightEntries = weight.entries;
  chartData.weightSummary = weight.summary;
  chartData.exerciseEntries = exercise.entries;
  chartData.mealEntries = meals.entries;
  chartData.rewards = rewards;
  displayUnit = unitPref(settings.weight_display, "lb");
  // Server theme wins post-login (design §JS Theming Lifecycle): resolve the
  // persisted three-state pref to a concrete theme and apply it — this
  // overwrites any pre-auth localStorage choice from the FOUC bootstrap.
  themePref = unitPref(settings.theme, "system");
  applyTheme(resolveTheme(themePref, systemPref()));
  // Server accent wins post-login — apply it (green = default, no attr).
  accentPref = resolveAccent(settings.accent);
  applyAccent(accentPref);
  renderSummary(weight.summary);
  renderGoalRing(chartData.weightSummary);
  renderHistory(weight.entries);
  drawChart(chartData.weightEntries, chartData.weightSummary);
  drawExerciseChart(chartData.exerciseEntries);
  drawMealChart(chartData.mealEntries);
  renderRewards(rewards);
  // Confetti eligibility: fire only when the earned checkpoint count rose
  // since the previous load; the first render (prevEarned === null) is
  // always suppressed (design §Confetti).
  if (shouldCelebrate(prevEarned, rewards.earned_count) === "fire") {
    fireConfetti();
  }
  prevEarned = rewards.earned_count;
  renderSettings(settings, me);
  recordsStorageKey = `records:${me.username}`;
  renderExerciseHistory(exercise.entries);
  renderMealHistory(meals.entries);
  renderDayNutrients(meals.entries);
  renderSavedMeals(saved.meals);
  renderStreaks(streaks);
  // S4a payloads feed both Today (quests card + chip) and the Journey cards;
  // the journey momentum fetch is separate and failure-scoped (S4b).
  void loadTell();
  void loadPackets();
  void checkRecipe();
  void loadSharedMeals();
  const r1 = await loadQuestsAndXp();
  await loadJourneyCards(r1.quests, r1.xp);
  await loadRestDays();
  await loadHealth();
  await loadImportKey();
  await loadFriends();
}

/* ---- summary ----------------------------------------------------------- */

const SUMMARY_ROWS = [
  ["current", "Current weight"],
  ["baseline", "Starting weight"],
  ["target", "Target weight"],
  ["lost", "Weight lost"],
  ["remaining", "To target"],
];

function renderSummary(s) {
  const grid = $("summary-stats");
  grid.innerHTML = "";
  for (const [key, label] of SUMMARY_ROWS) {
    const stat = document.createElement("div");
    stat.className = "stat";
    const name = document.createElement("div");
    name.className = "stat-label";
    name.textContent = label;
    const value = document.createElement("div");
    value.className = "stat-value";
    // kg only — short enough to stay on one line on a phone, so the heading
    // and the imperial/BMI lines below never force a wrap.
    value.textContent = `${fmt1(s[`${key}_kg`])} kg`;
    stat.append(name, value);
    // Imperial form sits on its own sub-line; only render it when the API
    // supplied an lb value (real stats always do, fresh accounts have null).
    if (s[`${key}_lb`] != null) {
      const imp = document.createElement("div");
      imp.className = "stat-sub";
      imp.textContent = weightImperial(s[`${key}_lb`], s[`${key}_stone`], s[`${key}_stone_lb`], displayUnit);
      stat.append(imp);
    }
    // *_bmi is always present on real weights (baseline/current/target) but
    // null when height is unset; render the line so the spec's "BMI —"
    // shows instead of nothing. Deltas (lost/remaining) never carry a bmi key.
    if (s[`${key}_bmi`] !== undefined) {
      const bmi = document.createElement("div");
      bmi.className = "stat-sub";
      bmi.textContent = `BMI ${bmiLabel(s[`${key}_bmi`])}`;
      stat.append(bmi);
    }
    grid.append(stat);
  }
}

/* ---- history ----------------------------------------------------------- */

/* ---- goal ring --------------------------------------------------------- */

/* Hero goal-progress ring inside #summary-card (design §Ring SVG math; spec
 * 'Goal Progress Ring'): an inline SVG whose progress arc is stroke-dasharray
 * = C = 2πr with stroke-dashoffset = C·(1−pct), so the arc fills pct of the
 * ring (C ≈ 376.991 for r=60). pct comes from the goalProgress mirror helper:
 * null (no loss goal / missing inputs) renders the empty state with helper
 * copy and NO progress circle. The stroke paints url(#goalGrad), whose stops
 * are token-driven in style.css — no chart hex here. The center overlay shows
 * the rounded pct plus the remaining-to-target copy via summary.remaining_*.
 * Empty summaries (fresh accounts) land in the pct==null branch: overlay
 * renders "—" + helper copy, no arc, so the card never breaks. */
function renderGoalRing(summary) {
  const host = $("goal-ring");
  if (!host) return;
  const pct = goalProgress(summary.baseline_kg, summary.current_kg, summary.target_kg);
  const C = 2 * Math.PI * 60; // circumference of the r=60 ring
  const hasGoal = pct != null;
  const arc = hasGoal
    ? `<circle class="goal-ring-progress" cx="70" cy="70" r="60" fill="none" stroke="url(#goalGrad)" stroke-dasharray="${C}" stroke-dashoffset="${C * (1 - pct)}"/>`
    : "";
  const pctText = hasGoal ? `${Math.round(pct * 100)}%` : "—";
  const remainingText = hasGoal
    ? (() => {
        const imp = weightImperial(summary.remaining_lb, summary.remaining_stone, summary.remaining_stone_lb, displayUnit);
        return imp ? `${imp} left` : `${fmt1(summary.remaining_kg)} kg left`;
      })()
    : "Set a target weight to start tracking.";
  host.innerHTML = `
    <svg viewBox="0 0 140 140" class="goal-ring-svg" aria-hidden="true">
      <defs>
        <linearGradient id="goalGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" class="goal-grad-from"/>
          <stop offset="1" class="goal-grad-to"/>
        </linearGradient>
      </defs>
      <circle class="goal-ring-track" cx="70" cy="70" r="60" fill="none"/>
      ${arc}
    </svg>
    <div class="goal-ring-overlay">
      <div class="goal-ring-pct">${pctText}</div>
      <div class="goal-ring-remaining">${remainingText}</div>
    </div>`;
}

function renderHistory(entries) {
  const list = $("entry-list");
  list.innerHTML = "";
  if (!entries.length) {
    const empty = document.createElement("li");
    empty.className = "empty";
    empty.textContent = "No entries yet — log your first weight above.";
    list.append(empty);
    return;
  }
  for (const e of entries) {
    const li = document.createElement("li");
    li.className = "entry-row";
    const date = document.createElement("span");
    date.className = "entry-date";
    date.textContent = formatDate(e.date);
    const weight = document.createElement("span");
    weight.className = "entry-weight";
    weight.textContent = weightLabel(e.weight_kg, e.lb, e.stone, e.stone_lb, displayUnit);
    const bmi = document.createElement("span");
    bmi.className = "entry-bmi";
    bmi.textContent = `BMI ${bmiLabel(e.bmi)}`;
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "entry-edit-btn";
    edit.textContent = "Edit";
    edit.addEventListener("click", () => editWeightRow(li, e));
    const del = document.createElement("button");
    del.type = "button";
    del.className = "entry-delete";
    del.textContent = "×";
    del.title = "Delete entry";
    del.addEventListener("click", () => deleteEntry(e.id));
    li.append(date);
    if (e.time) {
      const time = document.createElement("span");
      time.className = "entry-time";
      time.textContent = e.time;
      li.append(time);
    }
    li.append(weight, bmi, edit, del);
    list.append(li);
  }
}

async function deleteEntry(id) {
  try {
    await fetchJson(`/api/weight/${id}`, { method: "DELETE" });
    toast("Entry deleted");
    await loadData();
  } catch (err) {
    toast(`Delete failed: ${err.message}`);
  }
}

function editWeightRow(li, entry) {
  li.replaceChildren();
  const form = document.createElement("form");
  form.className = "entry-edit";
  const date = document.createElement("input");
  date.type = "date";
  date.value = entry.date;
  const time = document.createElement("input");
  time.type = "time";
  time.value = entry.time || "";
  const unit = document.createElement("select");
  for (const value of ["kg", "st-lb"]) {
    const opt = document.createElement("option");
    opt.value = value;
    opt.textContent = value;
    unit.append(opt);
  }
  unit.value = checkedRadio("weight-unit");
  const kg = document.createElement("input");
  kg.type = "number";
  kg.step = "any";
  kg.value = entry.weight_kg;
  // Prefill from the API's derived stone/lb view; stone is whole, lb may be
  // fractional (the exact remainder), so step="any" keeps the browser from
  // blocking submit on a step mismatch.
  const stone = document.createElement("input");
  stone.type = "number";
  stone.step = "any";
  stone.value = entry.stone;
  const lb = document.createElement("input");
  lb.type = "number";
  lb.step = "any";
  // Prefill with the display-rounded value (fmt1) rather than the raw
  // remainder: the server computes stone_lb as a float (e.g. 82.5 kg ->
  // 1.4999999999999998), and the history list hides that with fmt1.
  lb.value = entry.stone_lb != null ? fmt1(entry.stone_lb) : "";
  const save = document.createElement("button");
  save.type = "submit";
  save.textContent = "Save";
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.textContent = "Cancel";
  cancel.addEventListener("click", () => loadData());
  // Same hidden-field rule as syncWeightUnitUi: toggle required so the hidden
  // input never blocks submit with a "not focusable" validation error.
  const sync = () => {
    const stLb = unit.value === "st-lb";
    kg.hidden = stLb;
    stone.hidden = !stLb;
    lb.hidden = !stLb;
    kg.required = !stLb;
    stone.required = stLb;
    lb.required = stLb;
  };
  unit.addEventListener("change", sync);
  sync();
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    let weightKg;
    if (unit.value === "st-lb") {
      weightKg = stoneLbToKg(Number(stone.value), Number(lb.value));
    } else {
      weightKg = Number(kg.value);
    }
    saveWeight(entry.id, { date: date.value, time: time.value || null, weight_kg: weightKg });
  });
  form.append(date, time, unit, kg, stone, lb, save, cancel);
  li.append(form);
}

async function saveWeight(id, payload) {
  try {
    await fetchJson(`/api/weight/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    toast("Weight updated");
    await loadData();
  } catch (err) {
    toast(`Save failed: ${err.message}`);
  }
}

/* ---- activity: exercise & meals ----------------------------------------- */

function renderExerciseHistory(entries) {
  const list = $("exercise-list");
  list.innerHTML = "";
  if (!entries.length) {
    const empty = document.createElement("li");
    empty.className = "empty";
    empty.textContent = "No exercise logged yet.";
    list.append(empty);
    return;
  }
  for (const e of entries) {
    const li = document.createElement("li");
    li.className = "entry-row";
    const date = document.createElement("span");
    date.className = "entry-date";
    date.textContent = formatDate(e.date);
    if (e.time) {
      const time = document.createElement("span");
      time.className = "entry-time";
      time.textContent = e.time;
      li.append(time);
    }
    const type = document.createElement("span");
    type.className = "entry-type";
    type.textContent = e.exercise_type;
    const duration = document.createElement("span");
    duration.className = "entry-duration";
    duration.textContent = `${e.duration_min} min`;
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "entry-edit-btn";
    edit.textContent = "Edit";
    edit.addEventListener("click", () => editExerciseRow(li, e));
    const del = document.createElement("button");
    del.type = "button";
    del.className = "entry-delete";
    del.textContent = "×";
    del.title = "Delete entry";
    del.addEventListener("click", () => deleteExercise(e.id));
    li.append(date, type, duration, edit, del);
    list.append(li);
  }
}

function editExerciseRow(li, entry) {
  li.replaceChildren();
  const form = document.createElement("form");
  form.className = "entry-edit";
  const date = document.createElement("input");
  date.type = "date";
  date.value = entry.date;
  const time = document.createElement("input");
  time.type = "time";
  time.value = entry.time || "";
  const select = document.createElement("select");
  for (const t of EXERCISE_TYPES) {
    const opt = document.createElement("option");
    opt.value = t;
    opt.textContent = t;
    select.append(opt);
  }
  select.value = entry.exercise_type;
  const duration = document.createElement("input");
  duration.type = "number";
  duration.min = "1";
  duration.step = "1";
  duration.value = entry.duration_min;
  const save = document.createElement("button");
  save.type = "submit";
  save.textContent = "Save";
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.textContent = "Cancel";
  cancel.addEventListener("click", () => loadData());
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    saveExercise(entry.id, {
      date: date.value,
      time: time.value || null,
      exercise_type: select.value,
      duration_min: Number(duration.value),
    });
  });
  form.append(date, time, select, duration, save, cancel);
  li.append(form);
}

async function saveExercise(id, payload) {
  try {
    await fetchJson(`/api/exercise/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    toast("Exercise updated");
    await loadData();
  } catch (err) {
    toast(`Save failed: ${err.message}`);
  }
}

function renderMealHistory(entries) {
  const list = $("meal-list");
  list.innerHTML = "";
  if (!entries.length) {
    const empty = document.createElement("li");
    empty.className = "empty";
    empty.textContent = "No meals logged yet.";
    list.append(empty);
    return;
  }
  for (const e of entries) {
    const li = document.createElement("li");
    li.className = "entry-row";
    const date = document.createElement("span");
    date.className = "entry-date";
    date.textContent = formatDate(e.date);
    if (e.time) {
      const time = document.createElement("span");
      time.className = "entry-time";
      time.textContent = e.time;
      li.append(time);
    }
    const calories = document.createElement("span");
    calories.className = "entry-calories";
    calories.textContent = `${fmt1(e.calories)} kcal`;
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "entry-edit-btn";
    edit.textContent = "Edit";
    edit.addEventListener("click", () => editMealRow(li, e));
    const del = document.createElement("button");
    del.type = "button";
    del.className = "entry-delete";
    del.textContent = "×";
    del.title = "Delete entry";
    del.addEventListener("click", () => deleteMeal(e.id));
    li.append(date, calories, edit, del);
    if (e.description) {
      const description = document.createElement("span");
      description.className = "entry-description";
      description.textContent = e.description;
      li.append(description);
    }
    if (e.nutrients) {
      const more = document.createElement("details");
      more.className = "entry-nutrients";
      more.append(textEl("summary", "Nutrients"), textEl("p", nutrientsText(e.nutrients)));
      li.append(more);
    }
    list.append(li);
  }
}

/* Protein and fibre: no target, and the card stays away until a meal has them. */
function renderDayNutrients(entries) {
  const today = todayLocal();
  const day = dayNutrients(entries, today);
  $("day-nutrients").hidden = !day;
  if (!day) return;
  $("day-nutrients-title").textContent = day.date === today ? "Protein and fibre today" : `Protein and fibre, ${formatDate(day.date)}`;
  $("day-nutrients-list").replaceChildren(...day.lines.map(({ word, grams, from }) => {
    const li = document.createElement("li");
    li.append(textEl("span", word), textEl("strong", grams), textEl("small", from));
    return li;
  }));
}

const mealLabel = (meal) => `${meal.name}, ${Math.round(meal.calories)} kcal`;

/* The saved meals: a list on the Meals view, and buttons on the meal step. */
function renderSavedMeals(meals) {
  const rows = meals.map((meal) => {
    const li = document.createElement("li");
    li.className = "entry-row";
    const name = document.createElement("span");
    name.textContent = mealLabel(meal);
    const del = document.createElement("button");
    del.type = "button";
    del.className = "entry-delete";
    del.textContent = "×";
    del.title = "Delete saved meal";
    del.setAttribute("aria-label", `Delete saved meal: ${meal.name}`);
    del.addEventListener("click", () => deleteSavedMeal(meal.id));
    li.append(name, del);
    return li;
  });
  if (!rows.length) {
    const empty = document.createElement("li");
    empty.className = "empty";
    empty.textContent = "No saved meals yet.";
    rows.push(empty);
  }
  $("saved-meal-list").replaceChildren(...rows);
  $("saved-meal-picks").hidden = !meals.length;
  $("saved-meal-picks").replaceChildren(...meals.map((meal) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "secondary";
    btn.textContent = mealLabel(meal);
    btn.addEventListener("click", () => {
      hidePhoto();
      hidePacket();
      $("meal-calories").value = meal.calories;
      $("meal-name").value = meal.name;
      mealSource = meal;
    });
    return btn;
  }));
}

async function deleteSavedMeal(id) {
  try {
    await fetchJson(`/api/saved-meals/${id}`, { method: "DELETE" });
    toast("Saved meal deleted");
    await loadData();
  } catch (err) {
    toast(`Delete failed: ${err.message}`);
  }
}

function postSavedMeal(name, calories, nutrients) {
  return postJson("/api/saved-meals", { name, calories, nutrients });
}

function editMealRow(li, entry) {
  li.replaceChildren();
  const form = document.createElement("form");
  form.className = "entry-edit";
  const date = document.createElement("input");
  date.type = "date";
  date.value = entry.date;
  const time = document.createElement("input");
  time.type = "time";
  time.value = entry.time || "";
  const calories = document.createElement("input");
  calories.type = "number";
  calories.min = "1";
  calories.step = "any";
  calories.value = entry.calories;
  const description = document.createElement("input");
  description.type = "text";
  description.maxLength = 300;
  description.placeholder = "Food (optional)";
  description.setAttribute("aria-label", "Food");
  description.value = entry.description || "";
  const save = document.createElement("button");
  save.type = "submit";
  save.textContent = "Save";
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.textContent = "Cancel";
  cancel.addEventListener("click", () => loadData());
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    saveMeal(entry.id, {
      date: date.value,
      time: time.value || null,
      calories: Number(calories.value),
      description: description.value,
    });
  });
  const keep = document.createElement("button");
  keep.type = "button";
  keep.className = "secondary";
  keep.textContent = "Keep as a saved meal";
  keep.addEventListener("click", async () => {
    if (!description.value.trim()) {
      toast("Give the food a name first");
      description.focus();
      return;
    }
    try {
      const meal = await postSavedMeal(description.value, Number(calories.value), keptNutrients({ ...entry, name: entry.description }, description.value, Number(calories.value)));
      toast(`Saved meal: ${mealLabel(meal)}`);
      renderSavedMeals((await fetchJson("/api/saved-meals")).meals);
    } catch (err) {
      toast(`Save failed: ${err.message}`);
    }
  });
  const changed = () => date.value !== entry.date || time.value !== (entry.time || "") || Number(calories.value) !== entry.calories || description.value !== (entry.description || "");
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  const recent = [todayLocal(), todayLocal(yesterday)].includes(entry.date);
  const portions = document.createElement("input");
  portions.type = "number";
  portions.min = "0.1";
  portions.max = "20";
  portions.step = "any";
  portions.value = "1";
  const sends = (recent ? mealFriends(friendsData.friends) : []).map((friend) => {
    const send = textEl("button", `Send to ${friend.username}`, "secondary");
    send.type = "button";
    send.addEventListener("click", async () => {
      if (changed()) {
        toast("Save your changes first");
        return;
      }
      if (!portions.reportValidity()) return;
      send.disabled = true;
      send.disabled = await sendMeal(entry.id, friend.id, Number(portions.value) || 1);
    });
    return send;
  });
  form.append(date, time, calories, description, save, cancel, keep);
  if (sends.length) {
    const label = textEl("label", "Portions you ate, for a friend");
    label.append(portions);
    form.append(label, ...sends);
  }
  li.append(form);
}

async function saveMeal(id, payload) {
  try {
    await fetchJson(`/api/meals/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    toast("Meal updated");
    await loadData();
  } catch (err) {
    toast(`Save failed: ${err.message}`);
  }
}

async function deleteExercise(id) {
  try {
    await fetchJson(`/api/exercise/${id}`, { method: "DELETE" });
    toast("Exercise deleted");
    await loadData();
  } catch (err) {
    toast(`Delete failed: ${err.message}`);
  }
}

async function deleteMeal(id) {
  try {
    await fetchJson(`/api/meals/${id}`, { method: "DELETE" });
    toast("Meal deleted");
    await loadData();
  } catch (err) {
    toast(`Delete failed: ${err.message}`);
  }
}

function addExercise(ev) {
  ev.preventDefault();
  return saveLog(ev.target, "/api/exercise", {
    date: $("exercise-date").value || todayLocal(),
    exercise_type: document.querySelector('#exercise-types [aria-pressed="true"]').dataset.exerciseType,
    duration_min: Number($("exercise-duration").value),
    time: $("exercise-time").value || null,
  }, "Exercise saved");
}

function addMeal(ev) {
  ev.preventDefault();
  const name = $("meal-name").value.trim();
  const calories = Number($("meal-calories").value);
  const nutrients = keptNutrients(mealSource, name, calories);
  const from = openedRecipe;
  const shared = openedShare;
  const friend = $("meal-share").checked ? $("meal-share-with").value : null;
  const portions = $("photo-result").hidden || $("recipe-portions").hidden ? 1 : Number($("recipe-eaten").value);
  return saveLog(ev.target, "/api/meals", {
    date: $("meal-date").value || todayLocal(),
    calories,
    time: $("meal-time").value || null,
    description: name || null,
    nutrients,
  }, "Meal saved", $("meal-keep").checked ? () => postSavedMeal(name, calories, nutrients) : null, (entry) => {
    if (from && from === recipeJob?.id) dropRecipeJob();
    if (shared) dropSharedMeal(shared.id);
    if (friend) void sendMeal(entry.id, friend, portions);
  });
}

/* ---- streaks ------------------------------------------------------------ */

const STREAK_TILES = [
  ["weight_weeks", "Weight streak", "weeks"],
  ["exercise_weeks", "Exercise streak", "weeks"],
  ["meal_days", "Meal streak", "days"],
];

function renderStreaks(s) {
  const grid = $("streak-stats");
  grid.innerHTML = "";
  for (const [key, label, unit] of STREAK_TILES) {
    const tile = document.createElement("div");
    tile.className = "stat streak-tile";
    // Active-streak data attribute gates the flame pulse (Phase 3); the
    // flame itself renders for every tile, styled by .flame.
    tile.dataset.streakActive = String(s[key] > 0);
    const flame = document.createElement("span");
    flame.className = "flame";
    flame.textContent = "🔥";
    const value = document.createElement("div");
    value.className = "stat-value";
    value.textContent = String(s[key]);
    const unitEl = document.createElement("div");
    unitEl.className = "stat-unit";
    unitEl.textContent = unit;
    const name = document.createElement("div");
    name.className = "stat-label";
    name.textContent = label;
    tile.append(flame, value, unitEl, name);
    grid.append(tile);
  }
}

/* ---- chart ------------------------------------------------------------- */

/* Token-driven chart palette: read ONCE from the computed styles so the
 * canvases follow the design tokens instead of hardcoded hex (design
 * §Component Styling Plan). The computed body font keeps the system-ui
 * fallback while Baloo 2 loads. */
const chartStyle = getComputedStyle(document.documentElement);
const chartFontFamily = getComputedStyle(document.body).fontFamily || "system-ui, sans-serif";
const CHART_COLORS = {
  line: chartStyle.getPropertyValue("--accent").trim(),
  grid: chartStyle.getPropertyValue("--border").trim(),
  muted: chartStyle.getPropertyValue("--muted").trim(),
  tooltip: chartStyle.getPropertyValue("--text").trim(),
  tooltipText: chartStyle.getPropertyValue("--card").trim(),
};
const CHART_FONT = `11px ${chartFontFamily}`;
const CHART_FONT_LARGE = `14px ${chartFontFamily}`;

/* Dark-mode theme lifecycle (design §JS Theming Lifecycle): a three-state
 * preference (system|light|dark) resolves to a concrete light/dark theme.
 * The preference is tracked here so the prefers-color-scheme listener can
 * be added only in "system" mode and removed otherwise (design D5). */
let themePref = "system";
let accentPref = "green";
const themeQuery = window.matchMedia("(prefers-color-scheme: dark)");
let themeSystemHandler = null;

function systemPref() {
  return themeQuery.matches ? "dark" : "light";
}

function refreshChartColors() {
  const cs = getComputedStyle(document.documentElement);
  CHART_COLORS.line = cs.getPropertyValue("--accent").trim();
  CHART_COLORS.grid = cs.getPropertyValue("--border").trim();
  CHART_COLORS.muted = cs.getPropertyValue("--muted").trim();
  CHART_COLORS.tooltip = cs.getPropertyValue("--text").trim();
  CHART_COLORS.tooltipText = cs.getPropertyValue("--card").trim();
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("theme", theme);
  refreshChartColors();
  // Redraw only what is visible: hidden panels re-render on switchTab (design
  // 'Redraw only when visible').
  if (!$("tab-journey").hidden) {
    drawChart(chartData.weightEntries, chartData.weightSummary);
    drawExerciseChart(chartData.exerciseEntries);
    drawMealChart(chartData.mealEntries);
    drawHealthCharts(chartData.health);
  }
  syncThemeSystemListener();
}

/* D5: the OS color-scheme listener exists ONLY in "system" mode; every
 * applyTheme (called on load + every pref change) re-syncs it, so the
 * listener never drifts after a mode switch. The stored handler ref lets us
 * remove the exact same listener we added. */
function syncThemeSystemListener() {
  if (themePref === "system") {
    if (themeSystemHandler == null) {
      themeSystemHandler = () => applyTheme(resolveTheme("system", systemPref()));
      themeQuery.addEventListener("change", themeSystemHandler);
    }
  } else if (themeSystemHandler != null) {
    themeQuery.removeEventListener("change", themeSystemHandler);
    themeSystemHandler = null;
  }
}

/* ---- accent colour ------------------------------------------------------- */

function applyAccent(pref) {
  const accent = resolveAccent(pref);
  if (accent === "green") {
    delete document.documentElement.dataset.accent;
  } else {
    document.documentElement.dataset.accent = accent;
  }
  localStorage.setItem("accent", accent);
  refreshChartColors();
  // The browser toolbar follows the accent; the installed icon and manifest
  // stay brand green because they are static files.
  document.querySelector('meta[name="theme-color"]').content = CHART_COLORS.line;
  // Redraw only what is visible — mirrors applyTheme's visibility-gated redraw.
  if (!$("tab-journey").hidden) {
    drawChart(chartData.weightEntries, chartData.weightSummary);
    drawExerciseChart(chartData.exerciseEntries);
    drawMealChart(chartData.mealEntries);
    drawHealthCharts(chartData.health);
  }
}

function drawChart(entries, summary) {
  const canvas = $("chart");
  const ctx = canvas.getContext("2d");
  canvas.width = canvas.clientWidth;
  canvas.height = 260;
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  if (!entries.length) {
    ctx.fillStyle = CHART_COLORS.muted;
    ctx.font = CHART_FONT_LARGE;
    ctx.textAlign = "center";
    ctx.fillText("Log entries to see your progress chart", canvas.width / 2, canvas.height / 2);
    return;
  }

  const pad = { top: 16, right: 16, bottom: 28, left: 44 };
  const w = canvas.width - pad.left - pad.right;
  const h = canvas.height - pad.top - pad.bottom;
  // The API returns entries newest-first (the history list shows them that
  // way); the chart reads left -> right in time, so plot a reversed copy —
  // oldest on the left, newest on the right. Every coordinate below follows
  // this chronological array.
  const points = chronological(entries);
  const kgs = points.map((e) => e.weight_kg);
  const min = Math.min(...kgs) - 1;
  const max = Math.max(...kgs) + 1;
  const xAt = (i) => pad.left + (points.length === 1 ? w / 2 : (i / (points.length - 1)) * w);
  const yAt = (v) => pad.top + h - ((v - min) / (max - min)) * h;

  // grid lines
  ctx.strokeStyle = CHART_COLORS.grid;
  ctx.fillStyle = CHART_COLORS.muted;
  ctx.font = CHART_FONT;
  ctx.textAlign = "right";
  for (let g = 0; g <= 4; g++) {
    const v = min + ((max - min) / 4) * g;
    const y = yAt(v);
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(canvas.width - pad.right, y);
    ctx.stroke();
    ctx.fillText(fmt1(v), pad.left - 6, y + 4);
  }

  // line + points
  ctx.strokeStyle = CHART_COLORS.line;
  ctx.lineWidth = 2;
  ctx.beginPath();
  points.forEach((e, i) => (i === 0 ? ctx.moveTo(xAt(i), yAt(e.weight_kg)) : ctx.lineTo(xAt(i), yAt(e.weight_kg))));
  ctx.stroke();

  ctx.fillStyle = CHART_COLORS.line;
  for (const [i, e] of points.entries()) {
    ctx.beginPath();
    ctx.arc(xAt(i), yAt(e.weight_kg), 3.5, 0, Math.PI * 2);
    ctx.fill();
  }

  // x labels (sparse). First label is left-aligned and the last is
  // right-aligned so a "DD/MM/YY" never clips outside the canvas; the rest
  // stay centered.
  const step = Math.max(1, Math.ceil(points.length / 6));
  for (let i = 0; i < points.length; i += step) {
    const x = xAt(i);
    if (i === 0) {
      ctx.textAlign = "left";
    } else if (i + step >= points.length) {
      ctx.textAlign = "right";
    } else {
      ctx.textAlign = "center";
    }
    ctx.fillText(formatDate(points[i].date), x, canvas.height - 8);
  }

  // tooltip
  canvas.onmousemove = (ev) => {
    const rect = canvas.getBoundingClientRect();
    const mx = ev.clientX - rect.left;
    let nearest = 0;
    let best = Infinity;
    points.forEach((e, i) => {
      const d = Math.abs(xAt(i) - mx);
      if (d < best) {
        best = d;
        nearest = i;
      }
    });
    if (best > w / points.length) {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      return;
    }
    drawChart(entries, summary);
    const e = points[nearest];
    const label = `${formatDate(e.date)}\n${weightLabel(e.weight_kg, e.lb, e.stone, e.stone_lb, displayUnit)}\nBMI ${bmiLabel(e.bmi)}`;
    const box = { x: xAt(nearest) + 10, y: Math.max(pad.top, yAt(e.weight_kg) - 30), w: 0, h: 0 };
    ctx.font = CHART_FONT;
    const lines = label.split("\n");
    ctx.textAlign = "left";
    const lineH = 14;
    box.w = Math.max(...lines.map((l) => ctx.measureText(l).width)) + 12;
    box.h = lines.length * lineH + 10;
    if (box.x + box.w > canvas.width - 4) box.x = xAt(nearest) - box.w - 10;
    ctx.fillStyle = CHART_COLORS.tooltip;
    ctx.fillRect(box.x, box.y, box.w, box.h);
    ctx.fillStyle = CHART_COLORS.tooltipText;
    lines.forEach((l, i) => ctx.fillText(l, box.x + 6, box.y + 14 + i * lineH));
  };
  canvas.onmouseleave = () => drawChart(entries, summary);
}

/* ---- tabs ---------------------------------------------------------------- */

function switchTab(name) {
  for (const btn of document.querySelectorAll(".tab-btn")) {
    const active = btn.dataset.tab === name;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  }
  for (const panel of document.querySelectorAll(".tab-panel")) {
    panel.hidden = panel.id !== `tab-${name}`;
  }
  closeViews();
  if (name === "today") void openFreshBuds();
  if (name === "world") void loadFriends(); // a friend can finish a quest at any time
  mixIsland();
}

/* ---- views: the small cards of Journey and Me ----------------------------- */

/* A card opens one .view in place of its .view-menu. The view is one step in
 * the browser history, so the phone's back gesture returns to the cards. */
function openView(name) {
  const view = $(`view-${name}`);
  const panel = view.closest(".tab-panel");
  closeViews();
  panel.querySelector(".view-menu").hidden = true;
  panel.querySelector(".view-head").hidden = false;
  view.hidden = false;
  const title = panel.querySelector(".view-title");
  title.textContent = view.dataset.title;
  if (history.state?.view) history.replaceState({ view: name }, "");
  else history.pushState({ view: name }, "");
  if (name === "friends") void loadFriends();
  // The canvases have zero width while their view is hidden, so the charts
  // are drawn here, on visibility, from the cached data — not only at load.
  if (panel.id === "tab-journey") {
    drawChart(chartData.weightEntries, chartData.weightSummary);
    drawExerciseChart(chartData.exerciseEntries);
    drawMealChart(chartData.mealEntries);
    drawHealthCharts(chartData.health);
  }
  window.scrollTo(0, 0);
  title.focus({ preventScroll: true });
}

/* Show the cards again. Returns the name of the view that was open, or null. */
function closeViews() {
  const open = document.querySelector(".view:not([hidden])");
  for (const el of document.querySelectorAll(".view, .view-head")) el.hidden = true;
  for (const menu of document.querySelectorAll(".view-menu")) menu.hidden = false;
  return open ? open.id.replace("view-", "") : null;
}

function leaveView() {
  const name = closeViews();
  if (name) document.querySelector(`[data-view="${name}"]`).focus();
}

function setTile(name, value, note, graph = "") {
  const tile = document.querySelector(`.tile[data-view="${name}"]`);
  tile.querySelector("strong").textContent = value;
  tile.querySelector("small").textContent = note;
  tile.querySelector("svg").innerHTML = graph;
  tile.hidden = false;
}

/* Payloads of the last loadJourneyCards; a failed read is undefined. */
let journeyData = {};

function renderTiles() {
  const today = todayLocal();
  const { weightEntries, weightSummary: weight, exerciseEntries, mealEntries, health } = chartData;
  const { xp, records, achievements, collectibles, moods, habits } = journeyData;
  const failed = "Could not load";
  if (weight) {
    const imperial = weightImperial(weight.current_lb, weight.current_stone, weight.current_stone_lb, displayUnit);
    const note = [imperial, weightChange(weight.lost_kg)].filter(Boolean).join(", ");
    setTile("weight", `${fmt1(weight.current_kg)} kg`, note, miniLine(chronological(weightEntries).slice(-30).map((e) => e.weight_kg)));
  }
  setTile("exercise", `${minutesThisWeek(exerciseEntries, today)} min`, "this week", miniBars(dailyTotals(exerciseEntries, "duration_min", today, 7)));
  const calories = dailyTotals(mealEntries, "calories", today, 7);
  setTile("meals", `${Math.round(calories[6]).toLocaleString("en-GB")} kcal`, "today", miniBars(calories));
  // The phone sends steps and sleep, so the last day can be before today.
  const dayName = (date) => (date === today ? "today" : formatDate(date));
  const steps = health.steps.at(-1);
  if (steps) setTile("steps", steps.count.toLocaleString("en-GB"), dayName(steps.date), miniBars(dailyTotals(health.steps, "count", today, 7)));
  const sleep = health.sleep.at(-1);
  if (sleep) setTile("sleep", `${Math.floor(sleep.minutes / 60)} h ${Math.round(sleep.minutes % 60)} min`, dayName(sleep.date), miniBars(dailyTotals(health.sleep, "minutes", today, 7)));
  document.querySelector('.tile[data-view="steps"]').hidden = !steps;
  document.querySelector('.tile[data-view="sleep"]').hidden = !sleep;
  const streak = records?.current_streak;
  setTile("streaks", records ? `${streak} ${streak === 1 ? "day" : "days"}` : "—", records ? "active in a row" : failed);
  setTile("records", records ? String(records.records.length) : "—", records ? "personal bests" : failed);
  const won = [...(achievements ?? []), ...(collectibles ?? [])];
  setTile("awards", achievements && collectibles ? `${won.filter((a) => a.earned).length} of ${won.length}` : "—", achievements && collectibles ? "unlocked" : failed);
  setTile("level", xp ? `Level ${xp.level}` : "—", xp ? xp.title : failed);
  const last = moods && habits ? recentCheckins(moods, habits, 1)[0] : null;
  setTile("checkins", last ? last.label.replace(/^Mood \d: /, "Mood: ") : "—", last ? dayName(last.date) : moods && habits ? "none yet" : failed);
}

/* ---- activity charts ------------------------------------------------------ */

function drawExerciseChart(entries) {
  const canvas = $("chart-exercise");
  const ctx = canvas.getContext("2d");
  canvas.width = canvas.clientWidth;
  canvas.height = 260;
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  const weeks = exerciseMinutesPerWeek(entries);
  if (!weeks.length) {
    ctx.fillStyle = CHART_COLORS.muted;
    ctx.font = CHART_FONT_LARGE;
    ctx.textAlign = "center";
    ctx.fillText("Log exercise to see your weekly chart", canvas.width / 2, canvas.height / 2);
    return;
  }
  drawBars(canvas, ctx, weeks.map((w) => w.minutes), weeks.map((w) => formatDate(w.weekStart)));
}

function drawMealChart(entries) {
  const canvas = $("chart-meals");
  const ctx = canvas.getContext("2d");
  canvas.width = canvas.clientWidth;
  canvas.height = 260;
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  const days = caloriesPerDay(entries);
  if (!days.length) {
    ctx.fillStyle = CHART_COLORS.muted;
    ctx.font = CHART_FONT_LARGE;
    ctx.textAlign = "center";
    ctx.fillText("Log meals to see your daily chart", canvas.width / 2, canvas.height / 2);
    return;
  }
  drawBars(canvas, ctx, days.map((d) => d.calories), days.map((d) => formatDate(d.date)));
}

/* Imported steps and sleep (R4). A card stays hidden until it has data. */
function drawHealthCharts(health) {
  drawHealthChart("steps", health.steps, (d) => d.count);
  drawHealthChart("sleep", health.sleep, (d) => d.minutes / 60);
}

function drawHealthChart(name, days, valueOf) {
  $(`${name}-card`).hidden = days.length === 0;
  if (!days.length) return;
  const canvas = $(`chart-${name}`);
  const ctx = canvas.getContext("2d");
  canvas.width = canvas.clientWidth;
  canvas.height = 260;
  drawBars(canvas, ctx, days.map(valueOf), days.map((d) => formatDate(d.date)));
}

function drawBars(canvas, ctx, values, labels) {
  const pad = { top: 16, right: 16, bottom: 28, left: 44 };
  const w = canvas.width - pad.left - pad.right;
  const h = canvas.height - pad.top - pad.bottom;
  const max = Math.max(...values) || 1;
  const slot = w / values.length;
  const barW = Math.max(2, slot * 0.6);
  const yAt = (v) => pad.top + h - (v / max) * h;

  // grid lines + y labels
  ctx.strokeStyle = CHART_COLORS.grid;
  ctx.fillStyle = CHART_COLORS.muted;
  ctx.font = CHART_FONT;
  ctx.textAlign = "right";
  for (let g = 0; g <= 4; g++) {
    const v = (max / 4) * g;
    const y = yAt(v);
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(canvas.width - pad.right, y);
    ctx.stroke();
    ctx.fillText(fmt1(v), pad.left - 6, y + 4);
  }

  // bars
  ctx.fillStyle = CHART_COLORS.line;
  values.forEach((value, i) => {
    const x = pad.left + i * slot + (slot - barW) / 2;
    ctx.fillRect(x, yAt(value), barW, pad.top + h - yAt(value));
  });

  // x labels (sparse)
  ctx.textAlign = "center";
  const step = Math.max(1, Math.ceil(values.length / 6));
  for (let i = 0; i < values.length; i += step) {
    ctx.fillText(labels[i], pad.left + i * slot + slot / 2, canvas.height - 8);
  }
}

/* ---- rewards ----------------------------------------------------------- */

/* Confetti burst on a newly-earned checkpoint (design §Confetti): decorative
 * non-text fills only, so the AA text rule does not apply (same exemption as
 * --gold). --danger is a fill accent here, never text. */
const CONFETTI_COLORS = ["var(--fox)", "var(--gold)", "var(--accent)", "var(--danger)"];
const CONFETTI_COUNT = 24;

/* A modal dialog covers the page, so its burst goes inside the dialog. */
function fireConfetti(host = document.body) {
  // Reduced-motion gate: never spawn pieces for users who opt out (the CSS
  // reduced-motion block hides any strays as well).
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  for (let i = 0; i < CONFETTI_COUNT; i++) {
    const piece = document.createElement("span");
    piece.className = "confetti-piece";
    // Randomized inline vars drive the CSS fall: --x horizontal drift, --rot
    // end rotation, --delay stagger, --color from the token palette.
    piece.style.setProperty("--x", `${(Math.random() * 240 - 120).toFixed(0)}px`);
    piece.style.setProperty("--rot", `${(Math.random() * 540 - 270).toFixed(0)}deg`);
    piece.style.setProperty("--delay", `${(Math.random() * 0.4).toFixed(2)}s`);
    piece.style.setProperty("--color", CONFETTI_COLORS[i % CONFETTI_COLORS.length]);
    piece.style.left = `${20 + Math.random() * 60}%`;
    piece.addEventListener("animationend", () => piece.remove());
    host.append(piece);
  }
}

/* Achieved-milestone strip (UI refinement of the five-card grid): ONE line
 * of compact dots, one per ACHIEVED checkpoint in ascending percent order
 * (10->100); the last achieved dot is scaled up with a gold ring; pending
 * milestones are not rendered at all; the next milestone is a text-only line
 * built by milestoneNextLabel (format.js). Threshold labels derive uniformly
 * from kg via kgToImperial -> weightLabel, so the strip and the next line
 * can never diverge. */
const MILESTONE_EMOJI = ["🚶", "🏃", "🔥", "🏆", "🎯"];
const MILESTONE_PERCENTS = [10, 25, 50, 75, 100];

function renderRewards(r) {
  const el = $("rewards-content");
  el.innerHTML = "";
  const earned = document.createElement("p");
  earned.className = "rewards-count";
  earned.textContent = `${r.earned_count} of 5 checkpoints earned`;
  el.append(earned);

  if (r.next_checkpoint) {
    const track = document.createElement("div");
    track.className = "progress-track";
    const fill = document.createElement("div");
    fill.className = "progress-fill";
    const pct = Math.round((r.progress_to_next || 0) * 100);
    fill.style.width = `${pct}%`;
    track.append(fill);
    const pctLabel = document.createElement("div");
    pctLabel.className = "progress-label";
    pctLabel.textContent = `${pct}% of the way to the next checkpoint`;
    el.append(track, pctLabel);
  } else {
    const done = document.createElement("p");
    done.className = "rewards-done";
    done.textContent = "All checkpoints earned — great work! 🎉";
    el.append(done);
  }

  // Thresholds for all five percents from the mirror helper; the baseline
  // rides on the cached weight summary (identical to rewards start_kg by
  // construction — same compute_baseline), the target ships in the payload.
  // No thresholds (no target, or target >= baseline) renders nothing beyond
  // the count/band above — the null-target case preserved from the grid era.
  const thresholds = checkpointThresholds(
    chartData.weightSummary?.baseline_kg ?? null,
    r.target_kg ?? null
  );
  if (thresholds.length === 0) return;

  // One dot per ACHIEVED checkpoint, ascending; pending ones stay out of the
  // DOM. The max-percent dot is the last-achieved highlight.
  const earnedCps = (r.active_checkpoints || [])
    .slice()
    .sort((a, b) => a.percent - b.percent);
  const lastPct = earnedCps.length > 0 ? earnedCps[earnedCps.length - 1].percent : null;

  const strip = document.createElement("div");
  strip.className = "milestone-strip";
  strip.id = "milestone-strip";
  for (const cp of earnedCps) {
    const dot = document.createElement("div");
    const dotClasses = ["milestone-dot", "is-earned"];
    if (cp.percent === lastPct) dotClasses.push("is-last-achieved");
    dot.className = dotClasses.join(" ");
    dot.setAttribute("data-percent", String(cp.percent));
    dot.title = `${cp.percent}% — ${fmt1(cp.threshold_kg)} kg`;
    const emoji = document.createElement("span");
    emoji.className = "milestone-dot-emoji";
    emoji.setAttribute("aria-hidden", "true");
    emoji.textContent =
      MILESTONE_EMOJI[MILESTONE_PERCENTS.indexOf(cp.percent)] ?? "✅";
    const pctLabel = document.createElement("span");
    pctLabel.className = "milestone-dot-pct";
    pctLabel.textContent = `${cp.percent}%`;
    dot.append(emoji, pctLabel);
    strip.append(dot);
  }
  if (earnedCps.length > 0) el.append(strip);

  // Next milestone: text info only, no icon; all five earned -> copy line.
  const next = document.createElement("p");
  next.className = "milestone-next";
  next.textContent = r.next_checkpoint
    ? milestoneNextLabel(
        r.next_checkpoint.percent,
        r.next_checkpoint.threshold_kg,
        displayUnit
      )
    : "All checkpoints earned!";
  el.append(next);
}

/* ---- daily quests + XP chip (r1-quests-xp S4a) ------------------------- */

/* R1 requests are failure-scoped (design §Loading): quests and XP load via
 * Promise.allSettled so one failed fetch shows a scoped error and never
 * blanks the rest of the Today view. Shared by loadData and the post-mutation
 * refresh in mutateQuest. Sequencing matters: /api/quests reconciles (and
 * persists) read-detected completions and /api/xp derives its total from
 * those rows, so the XP fetch must settle AFTER the quests fetch — racing
 * them can render a stale chip total when an auto-completion persists
 * between the two responses. */
async function loadQuestsAndXp() {
  const [questsRes] = await Promise.allSettled([fetchJson("/api/quests")]);
  if (questsRes.status === "fulfilled") {
    renderQuests(questsRes.value);
  } else {
    showQuestsError(questsRes.reason);
  }
  const [xpRes] = await Promise.allSettled([fetchJson("/api/xp")]);
  if (xpRes.status === "fulfilled") {
    renderXpChip(xpRes.value);
    // World island renders from the same successful XP read; stage-up
    // confetti fires only when the stage rose between successful renders,
    // and prevWorldStage updates only after that render/diff (design §SPA).
    const currentStage = renderWorld(xpRes.value);
    if (stageChanged(prevWorldStage, currentStage) === "fire") {
      fireConfetti();
    }
    prevWorldStage = currentStage;
    const level = xpRes.value.level;
    if (prevLevel !== null && level > prevLevel) {
      // Level-up reward (R14): stage on fulfilled read; the mutateQuest
      // marker supplies the precise pre-transition level.
      enqueueCelebrationEvents([{ type: "level_up", from: pendingLevelUp?.to === level ? pendingLevelUp.from : prevLevel, to: level, title: xpRes.value.title, totalXp: xpRes.value.total_xp, nextLevelAt: xpRes.value.next_level_at }]);
    }
    pendingLevelUp = null;
    prevLevel = level;
  } else {
    const el = $("xp-chip-content");
    el.innerHTML = "";
    const err = document.createElement("p");
    err.className = "hint error";
    err.textContent = "Could not load XP";
    el.append(err);
  }
  return { quests: questsRes.value, xp: xpRes.value };
}

/* ---- journey progress cards (r1-quests-xp S4b) ------------------------- */

/* Journey renders three progression cards from the S4a payloads (quests,
 * XP) plus momentum and weekly objectives, all failure-scoped:
 * loadJourneyCards renders XP and quest history from the already-fetched
 * quests/XP responses and fetches /api/momentum, /api/achievements, and
 * /api/weekly together so one failed Journey request never blanks the others
 * (spec 'Journey Data Loading'). Weekly joins the same allSettled batch so it
 * refreshes after every relevant UI reload (r2-completion S3). */
async function loadJourneyCards(questsPayload, xpPayload) {
  const [momRes, achRes, weeklyRes, collRes, moodRes, habitRes, recordsRes, gardenRes, summaryRes, valleyRes, shopRes] = await Promise.allSettled([
    fetchJson("/api/momentum"),
    fetchJson("/api/achievements"),
    fetchJson("/api/weekly"),
    fetchJson("/api/collectibles"),
    fetchJson("/api/mood"),
    fetchJson("/api/habits"),
    fetchJson("/api/records"),
    fetchJson("/api/garden"),
    fetchJson("/api/weekly-summary"),
    fetchJson("/api/valley"),
    fetchJson("/api/shop"),
  ]);
  renderWeekSummary(summaryRes.value?.summary);
  renderJourneyXp(xpPayload);
  renderQuestHistory(questsPayload);
  if (momRes.status === "fulfilled") {
    renderMomentum(momRes.value);
  } else {
    const el = $("momentum-card-content");
    el.innerHTML = "";
    const err = document.createElement("p");
    err.className = "hint error";
    err.textContent = "Could not load momentum";
    el.append(err);
  }
  renderAchievements(achRes);
  renderWeekly(weeklyRes);
  renderCollectibles(collRes);
  renderCheckinHistory(moodRes, habitRes);
  renderRecords(recordsRes);
  renderGarden(gardenRes);
  renderValley(valleyRes);
  if (shopRes.status === "fulfilled") renderShop(shopRes.value); // after an error, the fox keeps its clothes
  journeyData = {
    xp: xpPayload,
    records: recordsRes.value,
    achievements: achRes.value?.achievements,
    collectibles: collRes.value?.collectibles,
    moods: moodRes.value?.entries,
    habits: habitRes.value?.entries,
  };
  renderTiles();
  if (recordsRes.status === "fulfilled") {
    $("topbar-streak").textContent = String(recordsRes.value.current_streak);
  }
  enqueueCelebrationEvents(drainCelebrationSignals());
  void flushCelebrationQueue();
}

/* The fox's sentences about the last week (R5). No card without entries. */
function renderWeekSummary(summary) {
  $("week-summary").hidden = !summary;
  $("week-summary-title").textContent = summary ? weekTitle(summary.week_start) : "";
  $("week-summary-text").textContent = summary?.text ?? "";
}

function renderJourneyXp(xp) {
  const el = $("xp-card-content");
  el.innerHTML = "";
  if (!xp) {
    const err = document.createElement("p");
    err.className = "hint error";
    err.textContent = "Could not load XP";
    el.append(err);
    return;
  }
  const title = document.createElement("div");
  title.className = "journey-xp-title";
  title.textContent = xp.title;
  const level = document.createElement("div");
  level.className = "journey-xp-level";
  level.textContent = `Level ${xp.level} · ${xp.total_xp} XP`;
  el.append(title, level);
  // Progress toward the next level (same exact-span math as the chip).
  const span = xp.next_level_at - thresholdForLevel(xp.level);
  const pct =
    span > 0 ? Math.min(100, Math.round((xp.xp_into_next / span) * 100)) : 100;
  const progress = document.createElement("div");
  progress.className = "journey-xp-progress";
  const track = document.createElement("div");
  track.className = "progress-track";
  const fill = document.createElement("div");
  fill.className = "progress-fill";
  fill.style.width = `${pct}%`;
  track.append(fill);
  const label = document.createElement("div");
  label.className = "progress-label";
  label.textContent = `${xp.xp_into_next} / ${span} XP to level ${xp.level + 1}`;
  progress.append(track, label);
  el.append(progress);
  // Recent completions: newest first (the API returns them that way).
  const recent = document.createElement("ul");
  recent.className = "journey-recent";
  for (const c of xp.recent_completions ?? []) {
    const li = document.createElement("li");
    li.className = "journey-recent-row";
    const name = document.createElement("span");
    name.textContent = c.title;
    const awarded = document.createElement("span");
    awarded.className = "journey-recent-xp";
    awarded.textContent = `+${c.xp_value} XP`;
    li.append(name, awarded);
    recent.append(li);
  }
  el.append(recent);
}

function renderMomentum(m) {
  const el = $("momentum-card-content");
  el.innerHTML = "";
  if (!m) return;
  const tier = document.createElement("div");
  tier.className = "momentum-tier";
  tier.textContent = m.today_tier === "none" ? "No momentum yet" : m.today_tier;
  const count = document.createElement("div");
  count.className = "momentum-count";
  count.textContent = `${m.successful_days} successful day${m.successful_days === 1 ? "" : "s"} in the last ${m.window_days}`;
  el.append(tier, count);
}

/* ---- achievements card (r2-achievements S3) ---------------------------- */

function renderAchievements(achRes) {
  const el = $("achievements-card-content");
  el.innerHTML = "";
  if (achRes.status !== "fulfilled") {
    const err = document.createElement("p");
    err.className = "hint error";
    err.textContent = "Could not load achievements";
    el.append(err);
    return;
  }
  const achievements = achRes.value?.achievements ?? [];
  const earned = achievements.filter((a) => a.earned).map((a) => a.key);
  // Read-diff celebration: genuinely new earned keys queue (R16).
  if (prevAchievementKeys !== null) {
    enqueueCelebrationEvents(newAchievementKeys(prevAchievementKeys, earned).map((key) => ({ type: "achievement", key, title: achievements.find((a) => a.key === key)?.title ?? key })));
  }
  prevAchievementKeys = earned;
  const list = document.createElement("ul");
  list.className = "achievement-list";
  for (const a of achievements) {
    const li = document.createElement("li");
    li.className = "achievement-row";
    // data-state hooks the earned/locked rows for tests and styling; locked
    // rows never show partial progress (spec 'Journey Progress Cards').
    li.dataset.state = a.earned ? "earned" : "locked";
    const title = document.createElement("span");
    title.className = "achievement-title";
    title.textContent = a.title;
    const state = document.createElement("span");
    state.className = "achievement-state";
    state.textContent = a.earned ? `Unlocked ${formatDate(a.unlocked_at)}` : "Locked";
    li.append(title, state);
    list.append(li);
  }
  el.append(list);
}

/* ---- collectibles shelf + island plants (r2-completion S5 / r2a Unit 2) -- */

/* Card-scoped and recovery-safe: a rejected read surfaces the static
 * #collectibles-error while prior shelf rows stay intact; success re-renders
 * the shelf and recolours the island plants. Failure returns before touching
 * prevCollectibleKeys or the plant layer. */
function renderCollectibles(collRes) {
  const err = $("collectibles-error");
  if (collRes.status !== "fulfilled") {
    err.textContent = "Could not load collectibles";
    err.hidden = false;
    return;
  }
  err.hidden = true;
  const collectibles = collRes.value?.collectibles ?? [];
  const earned = collectibles.filter((c) => c.earned).map((c) => c.key);
  // First-earn diff (S6 seam): only genuinely new keys after a successful
  // read; first render and unchanged/lost sets stay quiet.
  if (prevCollectibleKeys !== null) {
    const fresh = newAchievementKeys(prevCollectibleKeys, earned);
    for (const key of fresh) freshPlants.add(key);
    if (fresh.length > 0) {
      collectibleSignals.push({ type: "collectible_first_earn", keys: fresh, titles: fresh.map((key) => collectibles.find((c) => c.key === key)?.title ?? key) });
    }
  }
  prevCollectibleKeys = earned;
  collectibleTitles = new Map(collectibles.map((c) => [c.key, c.title]));
  renderCollectibleShelf(collectibles);
  renderIslandPlantsForCurrentStage();
}

function renderCollectibleShelf(collectibles) {
  const list = $("collectibles-list");
  list.innerHTML = "";
  const defs = $("island-plant-defs");
  for (const c of collectibles) {
    const li = document.createElement("li");
    li.className = "collectible-row";
    li.dataset.state = c.earned ? "earned" : "locked";
    li.dataset.key = c.key;
    // Cloned island plant artwork in an inline SVG (single source: the keyed
    // <g> defs, no duplicated art). Earned keeps the ip-* fills; locked rows
    // silhouette to --island-plant-locked in CSS. Decorative: aria-hidden.
    const art = document.createElement("span");
    art.className = "collectible-art";
    art.setAttribute("aria-hidden", "true");
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 20 28");
    const def = defs?.querySelector(`[data-plant-key="${c.key}"]`);
    if (def) {
      svg.append(def.cloneNode(true));
    }
    art.append(svg);
    const title = document.createElement("span");
    title.className = "collectible-title";
    title.textContent = c.title;
    const how = document.createElement("small");
    how.textContent = c.how;
    title.append(how);
    const state = document.createElement("span");
    state.className = "collectible-state";
    state.textContent = c.earned ? `Unlocked ${formatDate(c.unlocked_at)}` : "Locked";
    li.append(art, title, state);
    list.append(li);
  }
}



function renderQuestHistory(questsPayload) {
  const el = $("quest-history-content");
  el.innerHTML = "";
  const history = questsPayload?.history ?? [];
  if (history.length === 0) {
    const empty = document.createElement("p");
    empty.className = "hint";
    empty.textContent = "No quests logged yet — your journey starts today.";
    el.append(empty);
    return;
  }
  const list = document.createElement("ul");
  list.className = "entry-list";
  for (const q of history) {
    const li = document.createElement("li");
    li.className = "quest-history-row";
    // Decorative domain icon leads the row; the domain text supplies the
    // meaning, so the icon is hidden from the accessibility tree (spec
    // 'Quest Icons' R4). Fail-loud unknown domains are intentional.
    const icon = document.createElement("span");
    icon.className = "quest-domain-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.innerHTML = iconForDomain(q.domain);
    const date = document.createElement("span");
    date.className = "quest-history-date";
    date.textContent = formatDate(q.date);
    const name = document.createElement("span");
    name.className = "quest-history-name";
    name.textContent = q.title;
    const status = document.createElement("span");
    status.className = "quest-history-status";
    status.textContent = questStatusLabel(q);
    const awarded = document.createElement("span");
    awarded.className = "quest-history-xp";
    // Non-done statuses award zero XP (spec 'Journey Progress Cards').
    awarded.textContent = q.status === "done" ? `+${q.xp_value} XP` : "0 XP";
    li.append(icon, date, name, status, awarded);
    list.append(li);
  }
  el.append(list);
}

/* The newest mood and habit check-ins in one list. If either read fails, the
 * card shows an error instead of a list with silent gaps. */
const CHECKIN_HISTORY_LIMIT = 10;

function renderCheckinHistory(moodRes, habitRes) {
  const el = $("checkin-history-content");
  el.innerHTML = "";
  const loaded = moodRes.status === "fulfilled" && habitRes.status === "fulfilled";
  const rows = loaded
    ? recentCheckins(moodRes.value.entries, habitRes.value.entries, CHECKIN_HISTORY_LIMIT)
    : [];
  if (rows.length === 0) {
    const hint = document.createElement("p");
    hint.className = loaded ? "hint" : "hint error";
    hint.textContent = loaded
      ? "No check-ins yet — log a mood or a habit on Today."
      : "Could not load check-ins";
    el.append(hint);
    return;
  }
  const list = document.createElement("ul");
  list.className = "entry-list";
  for (const row of rows) {
    const li = document.createElement("li");
    li.className = "checkin-history-row";
    li.dataset.kind = row.kind;
    const date = document.createElement("span");
    date.className = "checkin-history-date";
    date.textContent = formatDate(row.date);
    const label = document.createElement("span");
    label.className = "checkin-history-label";
    label.textContent = row.label;
    li.append(date, label);
    if (row.note) {
      const note = document.createElement("span");
      note.className = "checkin-history-note";
      note.textContent = row.note;
      li.append(note);
    }
    list.append(li);
  }
  el.append(list);
}

/* ---- personal records (R4) ---------------------------------------------- */

let recordsStorageKey = null; // set by loadData; one per user of this browser

/* Queue a message for each record that beat the one this browser saw last.
 * The phone can send data while the app is closed, so the last seen records
 * are stored. */
function announceRecords(current) {
  if (!recordsStorageKey) return;
  let previous = [];
  try {
    previous = JSON.parse(localStorage.getItem(recordsStorageKey)) ?? [];
  } catch (_) {
    // Unreadable storage counts as a first visit.
  }
  enqueueCelebrationEvents(newRecords(previous, current).map((r) => (
    { type: "new_record", label: RECORD_LABELS[r.key].toLowerCase(), value: recordValue(r) }
  )));
  localStorage.setItem(recordsStorageKey, JSON.stringify(current));
}

function recordDateLabel(record) {
  const day = formatDate(record.date);
  if (record.key === "best_exercise_week") return `Week of ${day}`;
  return record.key === "longest_streak" ? `From ${day}` : day;
}

function renderRecords(recordsRes) {
  const el = $("records-content");
  el.innerHTML = "";
  const hint = (text, className) => {
    const p = document.createElement("p");
    p.className = className;
    p.textContent = text;
    el.append(p);
  };
  if (recordsRes.status !== "fulfilled") {
    hint("Could not load records", "hint error");
    return;
  }
  const { records, weeks } = recordsRes.value;
  announceRecords(records);
  if (records.length === 0) hint("Your first workout or step count sets a record.", "hint");
  const list = document.createElement("ul");
  list.className = "entry-list";
  for (const record of records) {
    const li = document.createElement("li");
    li.className = "record-row";
    li.dataset.record = record.key;
    for (const [className, text] of [
      ["record-name", RECORD_LABELS[record.key]],
      ["record-value", recordValue(record)],
      ["record-date", recordDateLabel(record)],
    ]) {
      const span = document.createElement("span");
      span.className = className;
      span.textContent = text;
      li.append(span);
    }
    list.append(li);
  }
  const title = document.createElement("h3");
  title.textContent = "Active days";
  el.append(list, title);
  weeks.forEach((week, index) => {
    const row = document.createElement("div");
    row.className = "active-week";
    const label = document.createElement("div");
    label.className = "progress-label";
    const name = index === 0 ? "This week" : `Week of ${formatDate(week.week_start)}`;
    label.textContent = `${name}: ${week.active_days} of 7 days`;
    const track = document.createElement("div");
    track.className = "progress-track";
    const fill = document.createElement("div");
    fill.className = "progress-fill";
    fill.style.width = `${(week.active_days / 7) * 100}%`;
    track.append(fill);
    row.append(label, track);
    el.append(row);
  });
}

/* ---- planned rest days (R3) --------------------------------------------- */

function showRestError(text) {
  $("rest-error").textContent = text;
  $("rest-error").hidden = !text;
}

function renderRestDays(rest) {
  const button = $("rest-today");
  button.dataset.resting = String(rest.today);
  button.textContent = rest.today ? "Resting today — undo" : "Rest today";
  const today = todayLocal();
  $("rest-date").min = today;
  const list = $("rest-list");
  list.innerHTML = "";
  for (const day of rest.days.filter((d) => d !== today)) {
    const li = document.createElement("li");
    li.className = "rest-row";
    const label = document.createElement("span");
    label.textContent = formatDate(day);
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "link rest-remove";
    remove.dataset.date = day;
    remove.textContent = "Remove";
    remove.setAttribute("aria-label", `Remove rest day ${formatDate(day)}`);
    li.append(label, remove);
    list.append(li);
  }
}

async function loadRestDays() {
  try {
    renderRestDays(await fetchJson("/api/rest-days"));
    showRestError("");
  } catch (_) {
    showRestError("Could not load rest days");
  }
}

async function refreshDay() {
  renderStreaks(await fetchJson("/api/streaks"));
  const r1 = await loadQuestsAndXp();
  await loadJourneyCards(r1.quests, r1.xp);
}

/* Change a rest day or the quiet day, then refresh what it changes: the
 * streaks, the quests and the Journey cards. */
async function changeDayOff(change) {
  const controls = $("rest-card").querySelectorAll("button");
  for (const btn of controls) btn.disabled = true;
  showRestError("");
  try {
    await change();
    await refreshDay();
  } catch (err) {
    showRestError(`Could not change the day: ${err.message}`);
  } finally {
    for (const btn of $("rest-card").querySelectorAll("button")) btn.disabled = false;
  }
}

function changeRestDay(method, day) {
  return changeDayOff(async () => {
    renderRestDays(method === "POST"
      ? await fetchJson("/api/rest-days", {
          method,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ date: day }),
        })
      : await fetchJson(`/api/rest-days/${day}`, { method }));
  });
}

function changeQuietDay() {
  const method = $("quiet-today").dataset.quiet === "true" ? "DELETE" : "POST";
  return changeDayOff(() => fetchJson("/api/quiet-day", { method }));
}

/* ---- phone health data (R4) --------------------------------------------- */

async function loadHealth() {
  try {
    chartData.health = await fetchJson("/api/health");
  } catch (_) {
    chartData.health = { steps: [], sleep: [] };
  }
  drawHealthCharts(chartData.health);
  renderTiles();
}

function showImportError(text) {
  $("import-error").textContent = text;
  $("import-error").hidden = !text;
}

/* `state.key` is present only right after the key was made. */
function renderImportKey(state) {
  $("import-url").value = `${window.location.origin}/api/health/import`;
  $("import-header").value = state.key ? `Bearer ${state.key}` : "";
  $("import-key-new").hidden = !state.key;
  $("import-create").textContent = state.active ? "Replace key" : "Create key";
  $("import-remove").hidden = !state.active;
  let status = "No key yet.";
  if (state.active) {
    status = state.last_used_at
      ? `Last data received: ${formatDate(state.last_used_at.slice(0, 10))}, ${state.last_used_at.slice(11, 16)}.`
      : "Key is active. No data received yet.";
  }
  $("import-status").textContent = status;
}

async function loadImportKey() {
  try {
    renderImportKey(await fetchJson("/api/import-key"));
    showImportError("");
  } catch (_) {
    showImportError("Could not load the key status");
  }
}

async function changeImportKey(method) {
  const buttons = [$("import-create"), $("import-remove")];
  for (const btn of buttons) btn.disabled = true;
  showImportError("");
  try {
    renderImportKey(await fetchJson("/api/import-key", { method }));
  } catch (err) {
    showImportError(`Could not change the key: ${err.message}`);
  } finally {
    for (const btn of buttons) btn.disabled = false;
  }
}

/* ---- weekly objectives (r2-completion S3) ------------------------------ */

/* Weekly-met signal seam (spec 'Weekly-Met Signal'): on every SUCCESSFUL
 * weekly read, each met_flips goal is queued as a minimal pending signal for
 * the S6 celebration queue. S3 never consumes or celebrates it, and there is
 * no replay logic — the server's exactly-once transient met_flips are trusted
 * as-is. */
let weeklyMetSignals = [];

/* Deterministic exemption countdown: next Monday is week_start + 7; the delta
 * derives from the local calendar date, floors at 0, and keeps singular/plural
 * copy (spec 'Weekly Objectives UI'). */
function weeklyDaysUntilMonday(weekStartIso) {
  const nextMonday = new Date(`${weekStartIso}T00:00:00Z`);
  nextMonday.setUTCDate(nextMonday.getUTCDate() + 7);
  const now = new Date();
  const todayUtc = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.max(0, Math.round((nextMonday.getTime() - todayUtc) / 86400000));
}

function weeklyErrorNode() {
  const err = document.createElement("p");
  err.className = "hint error";
  err.setAttribute("role", "alert");
  err.textContent = "Could not load weekly objectives";
  return err;
}

/* Failure is card-scoped and recovery-safe: a failed weekly read shows the
 * static Today #weekly-error slot while the container-first rows stay intact;
 * only the Journey status/history contents are replaced (rebuilt on success). */
function renderWeekly(weeklyRes) {
  const err = $("weekly-error");
  if (weeklyRes.status !== "fulfilled") {
    err.textContent = "Could not load weekly objectives";
    err.hidden = false;
    const status = $("weekly-current-status");
    status.innerHTML = "";
    status.append(weeklyErrorNode());
    const history = $("weekly-history");
    if (history) history.innerHTML = "";
    return;
  }
  err.hidden = true;
  const data = weeklyRes.value;
  // S6 signal seam: met_flips only from a successful read (the queue is not
  // consumed by S3).
  for (const goal of data.met_flips ?? []) {
    weeklyMetSignals.push({ type: "weekly_met", goal });
  }
  renderWeeklyToday(data);
  renderWeeklyJourney(data);
}

function renderWeeklyToday(data) {
  const exempt = $("weekly-exempt");
  if (data.current?.exempt) {
    const days = weeklyDaysUntilMonday(data.current.week_start);
    exempt.textContent = `Exempt this week - starts Monday in ${days} day${days === 1 ? "" : "s"}`;
    exempt.hidden = false;
  } else {
    exempt.textContent = "";
    exempt.hidden = true;
  }
  for (const goal of data.current?.goals ?? []) {
    const row = document.querySelector(`#weekly-content .weekly-progress-row[data-goal="${goal.goal}"]`);
    if (!row) continue;
    row.dataset.met = goal.met ? "true" : "false";
    const count = row.querySelector(".weekly-progress-count");
    if (count) count.textContent = `${goal.current} / ${goal.target}`;
    const status = row.querySelector(".weekly-progress-status");
    if (status) status.textContent = goal.met ? "Met" : `${goal.current} / ${goal.target}`;
    const track = row.querySelector(".progress-track");
    if (track) {
      track.setAttribute("role", "progressbar");
      track.setAttribute("aria-valuemin", "0");
      track.setAttribute("aria-valuemax", String(goal.target));
      track.setAttribute("aria-valuenow", String(goal.current));
    }
    const fill = row.querySelector(".progress-fill");
    if (fill) {
      const pct =
        goal.target > 0
          ? Math.min(100, Math.max(0, Math.round((goal.current / goal.target) * 100)))
          : 0;
      fill.style.width = `${pct}%`;
    }
  }
}

function renderWeeklyJourney(data) {
  const statusEl = $("weekly-current-status");
  const historyEl = $("weekly-history");
  statusEl.innerHTML = "";
  historyEl.innerHTML = "";
  const exempt = Boolean(data.current?.exempt);
  if (exempt) {
    const days = weeklyDaysUntilMonday(data.current.week_start);
    const note = document.createElement("p");
    note.className = "hint";
    note.textContent = `Exempt this week - starts Monday in ${days} day${days === 1 ? "" : "s"}`;
    statusEl.append(note);
  }
  const statusList = document.createElement("ul");
  statusList.className = "weekly-status-list";
  for (const goal of data.current?.goals ?? []) {
    const li = document.createElement("li");
    li.className = "weekly-status-row";
    li.dataset.goal = goal.goal;
    li.dataset.met = goal.met ? "true" : "false";
    const name = document.createElement("span");
    name.className = "weekly-status-name";
    name.textContent = goal.goal === "quests" ? "Quests" : "Good days";
    const state = document.createElement("span");
    state.className = "weekly-status-state";
    // Exempt overrides the per-goal state text so a partial week can never be
    // misread as awarded/met; the countdown stays visible above (spec 'Weekly
    // Objectives UI').
    state.textContent = exempt ? "Exempt" : goal.met ? "Met" : `${goal.current} / ${goal.target}`;
    li.append(name, state);
    statusList.append(li);
  }
  statusEl.append(statusList);

  // History stays newest-first: the API returns it that way, but the copy is
  // defensively re-sorted descending by week_start so render order never
  // depends on server order (spec 'Weekly Objectives UI').
  const history = [...(data.history ?? [])].sort((a, b) =>
    a.week_start < b.week_start ? 1 : a.week_start > b.week_start ? -1 : 0
  );
  if (history.length === 0) {
    const empty = document.createElement("p");
    empty.className = "hint";
    empty.textContent = "No completed weeks yet.";
    historyEl.append(empty);
    return;
  }
  const list = document.createElement("ul");
  list.className = "weekly-history-list";
  for (const week of history) {
    const li = document.createElement("li");
    li.className = "weekly-history-row";
    const date = document.createElement("span");
    date.className = "weekly-history-date";
    date.textContent = formatDate(week.week_start);
    const goals = document.createElement("span");
    goals.className = "weekly-history-goals";
    goals.textContent = week.exempt
      ? "Exempt"
      : week.goals
          .map((g) => `${g.goal === "quests" ? "Quests" : "Good days"}: ${g.met ? "Met" : "Not met"}`)
          .join(" \u00b7 ");
    li.append(date, goals);
    list.append(li);
  }
  historyEl.append(list);
}

function showQuestsError(err) {
  $("quests-card").hidden = false;
  const errorEl = $("quests-error");
  errorEl.textContent = `Could not load quests: ${err.message}`;
  errorEl.hidden = false;
}

/* The row's status text: detected completion must read as auto-completed,
 * manual completion as done, skipped stays skipped, open stays open. */
function questStatusLabel(q) {
  if (q.status === "done") {
    return q.source === "detected" ? "Auto-completed" : "Done";
  }
  if (q.status === "skipped") return "Skipped";
  return "Open";
}

function renderQuests(data) {
  // A swapped quest has a new id, so the pop-up moves on to its replacement.
  if (selectedQuestId !== null && !data.quests.some((q) => q.id === selectedQuestId)) {
    const known = new Set((prevQuestStatus ?? []).map((q) => q.id));
    selectedQuestId = data.quests.find((q) => !known.has(q.id))?.id ?? null;
  }
  const list = $("quests-list");
  list.innerHTML = "";
  for (const q of data.quests) {
    const row = document.createElement("li");
    row.className = "quest-row";
    row.dataset.questId = String(q.id);
    row.dataset.status = q.status;
    const label = document.createElement("div");
    label.className = "quest-title";
    // Decorative domain icon leads the title; the domain text supplies the
    // meaning, so the icon is hidden from the accessibility tree (spec
    // 'Quest Icons' R4). Fail-loud unknown domains are intentional.
    const icon = document.createElement("span");
    icon.className = "quest-domain-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.innerHTML = iconForDomain(q.domain);
    label.textContent = q.title;
    label.prepend(icon);
    const meta = document.createElement("div");
    meta.className = "quest-meta";
    const domain = document.createElement("span");
    domain.className = "quest-domain";
    domain.textContent = q.domain;
    const xp = document.createElement("span");
    xp.className = "quest-xp";
    xp.textContent = `+${q.xp_value} XP`;
    meta.append(domain, xp);
    const description = document.createElement("p");
    description.className = "quest-description";
    description.textContent = q.description;
    const status = document.createElement("div");
    status.className = "quest-status";
    if (q.status === "done") status.classList.add("is-done");
    status.textContent = questStatusLabel(q);
    row.append(label, meta, description, status);
    // Open rows offer Complete/Skip/Replace; terminal (done/skipped) rows
    // expose no invalid controls.
    if (q.status === "open") {
      const levels = data.levels?.[q.key];
      if (levels) row.append(buildQuestLevels(q, levels));
      row.append(buildQuestActions(q));
    }
    list.append(row);
  }
  const reward = questReward(prevQuestStatus, data.quests);
  if (reward) enqueueCelebrationEvents([reward]);
  if (reward) for (const { questId } of questStatusChanged(prevQuestStatus, data.quests)) freshBuds.add(questId);
  renderDay(data.day);
  renderPlant(data.quests);
  prevQuestStatus = data.quests.map((q) => ({ id: q.id, status: q.status }));
}

/* A light day gives its reason, and a quiet day says so. If a quest is too hard
 * for a light day, the user chooses: the answer "keep" is good for one day. */
const DAY_KEPT_KEY = "quests-kept";
let dayNote = null;

function renderDay(day) {
  dayNote = day.quiet ? "A quiet day. Be kind to yourself." : day.reason;
  const offer = day.too_hard && localStorage.getItem(DAY_KEPT_KEY) !== todayLocal();
  $("day-offer").hidden = !offer;
  $("garden-say").hidden = offer;
  $("day-offer-text").textContent = offer ? `${day.reason} Swap the hard quest for an easier one?` : "";
  const button = $("quiet-today");
  button.dataset.quiet = String(day.quiet);
  button.textContent = day.quiet ? "Quiet day is on — undo" : "Make today a quiet day";
}

async function easeQuests() {
  $("day-ease").disabled = true;
  try {
    renderQuests(await fetchJson("/api/quests/ease", { method: "POST" }));
  } catch (err) {
    $("day-offer-text").textContent = `Could not change the quests: ${err.message}`;
  } finally {
    $("day-ease").disabled = false;
  }
}

function keepQuests() {
  localStorage.setItem(DAY_KEPT_KEY, todayLocal());
  $("day-offer").hidden = true;
  $("garden-say").hidden = false;
}

/* One button per level of an open quest; the pressed one is the level in use. */
function buildQuestLevels(quest, levels) {
  const group = document.createElement("div");
  group.className = "quest-levels";
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", "Quest level");
  for (const { level, minutes } of levels) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "quest-level";
    btn.dataset.level = level;
    btn.dataset.questId = String(quest.id);
    btn.setAttribute("aria-pressed", String(quest.difficulty === level));
    btn.textContent = `${level[0].toUpperCase()}${level.slice(1)}\n${minutes} min`;
    group.append(btn);
  }
  return group;
}

/* Where "Start" goes for each quest: the logging steps that complete it, or the "+"
 * sheet when any entry does. A quest that no entry completes has only "Complete".
 * Steps come from the phone, so walk_5000 has no target. */
const QUEST_TARGETS = {
  exercise_10: "log-exercise",
  log_meal: "log-meal",
  streak_alive: "add-sheet",
  recovery_log: "add-sheet",
  habit_checkin: "habit-quicklog",
  mood_checkin: "mood-checkin",
  log_weight: "log-weight",
  walk_10: "log-exercise",
  cardio_20: "log-exercise",
  gym_20: "log-exercise",
  fruit_veg_1: "habit-quicklog",
  cook_home: "habit-quicklog",
  water_1: "habit-quicklog",
  sleep_routine_1: "habit-quicklog",
};

function startQuest(questKey) {
  const target = QUEST_TARGETS[questKey];
  closeQuest();
  if (target === "add-sheet") $(target).showModal();
  else openLog(target);
}

/* ---- logging steps ------------------------------------------------------ */

/* #log-flow fills the screen with one .log-kind, one .log-step at a time. */
let logSteps = [];
let logStep = 0;

const PICK_ICONS = {
  walk: '<circle cx="13" cy="4" r="1.8"/><path d="M12 8.5 9.5 14l3.5 2.5V21M9.5 14 7 21M12 8.5l4 3.5M12 8.5 8 11"/>',
  run: '<circle cx="15" cy="4" r="1.8"/><path d="m13.5 8-3.5 5 4 2.5-1.5 5.5M10 13l-2 3.5H4M13.5 8 9 7.5 6.5 10M13.5 8l2.5 3.5 3.5-.5"/>',
  gym: '<path d="M3 10v4M6.5 7v10M17.5 7v10M21 10v4M6.5 12h11"/>',
  cycling: '<circle cx="5.5" cy="16" r="3.8"/><circle cx="18.5" cy="16" r="3.8"/><path d="m5.5 16 4-7h6l3 7M9.5 9l3 7M14 6h2"/>',
  swim: '<path d="M3 16c2-2 4-2 6 0s4 2 6 0 4-2 6 0M3 20.5c2-2 4-2 6 0s4 2 6 0 4-2 6 0M6 12l5-5 6 5"/><circle cx="18" cy="6.5" r="1.8"/>',
  other: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  water: '<path d="M12 3s6.5 6.8 6.5 11.5a6.5 6.5 0 0 1-13 0C5.5 9.8 12 3 12 3Z"/>',
  fruit_veg: '<path d="M12 8c-3-2-8-.5-8 5 0 4.5 3 8 5.5 8 1 0 1.5-.6 2.5-.6s1.5.6 2.5.6C17 21 20 17.5 20 13c0-5.5-5-7-8-5Zm0 0c0-2.5 1-4.5 3.5-5"/>',
  home_cooked: '<path d="M3.5 11 12 4l8.5 7M6 9.5V20h12V9.5"/>',
  sleep_routine: '<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4 7 7 0 0 0 20 14.5Z"/>',
};

function buildPick(type, label) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.innerHTML = `<svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true">${PICK_ICONS[type]}</svg>`;
  btn.append(label);
  return btn;
}

function renderExerciseTypes() {
  $("exercise-types").replaceChildren(...EXERCISE_TYPES.map((type) => {
    const btn = buildPick(type, `${type[0].toUpperCase()}${type.slice(1)}`);
    btn.className = "log-pick";
    btn.dataset.exerciseType = type;
    btn.setAttribute("aria-pressed", "false");
    return btn;
  }));
}

function showLogError(text) {
  $("log-error").textContent = text;
  $("log-error").hidden = !text;
}

/* Every kind starts fresh: today, no time, and a number that is easy to change. */
function resetLogFields() {
  for (const kind of ["entry", "exercise", "meal"]) {
    $(`${kind}-date`).value = todayLocal();
    $(`${kind}-time`).value = "";
    showLogWhen(kind);
  }
  $("exercise-duration").value = 20;
  $("meal-calories").value = 500;
  $("meal-name").value = "";
  $("meal-keep").checked = false;
  $("meal-name").required = false;
  hidePhoto();
  hidePacket();
  resetMealShare();
  fillWeight(chartData.weightEntries[0]?.weight_kg);
  $("mood-note").value = "";
  $("mood-submit").disabled = true;
  for (const btn of document.querySelectorAll("#exercise-types button, .checkin-mood")) btn.setAttribute("aria-pressed", "false");
  for (const details of document.querySelectorAll(".log-when")) details.open = false;
  for (const id of ["log-error", "mood-error", "habit-error", "tell-manual"]) $(id).hidden = true;
  $("tell-text").value = "";
  $("tell-cards").replaceChildren();
}

/* The closed "When" line always names a date or time that is not the default. */
function showLogWhen(kind) {
  const date = $(`${kind}-date`);
  const day = !date.value || date.value === todayLocal() ? "today" : formatDate(date.value);
  const time = $(`${kind}-time`).value;
  date.closest(".log-when").querySelector("summary").textContent = `When: ${day}${time ? ` at ${time}` : ""}`;
}

function openLog(id) {
  resetLogFields();
  for (const kind of document.querySelectorAll(".log-kind")) kind.hidden = kind.id !== id;
  logSteps = [...$(id).querySelectorAll(".log-step")];
  if (!$("log-flow").open) $("log-flow").showModal();
  showLogStep(0);
}

function showLogStep(index) {
  logStep = index;
  logSteps.forEach((step, i) => { step.hidden = i !== index; });
  $("log-question").textContent = logSteps[index].dataset.ask;
  $("log-fill").style.width = `${((index + 0.5) / logSteps.length) * 100}%`;
  $("log-close").setAttribute("aria-label", index > 0 ? "Back" : "Close");
  showLogError("");
  $("log-flow").scrollTop = 0;
  // The question gets the focus: screen readers read it, and no keyboard covers the step.
  $("log-question").focus();
}

/* After a save, Today shows what the entry changed on the path. */
function closeLog() {
  $("log-flow").close();
  switchTab("today");
  window.scrollTo(0, 0);
}

function postJson(url, payload, method = "POST") {
  return fetchJson(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

/* Send one entry. An error stays in the steps, with the entry still there.
 * `first` runs before the entry, so a second try cannot log the entry twice.
 * `then` gets the stored entry after a good save. */
async function saveLog(form, url, payload, message, first = null, then = null) {
  const submit = form.querySelector('[type="submit"]');
  if (submit.disabled) return;
  submit.disabled = true;
  showLogError("");
  let entry;
  try {
    if (first) await first();
    entry = await postJson(url, payload);
  } catch (err) {
    showLogError(`Save failed: ${err.message}`);
    return;
  } finally {
    submit.disabled = false;
  }
  closeLog();
  toast(message);
  playSound("save");
  then?.(entry);
  try {
    await loadData();
  } catch (err) {
    toast(`${message}, but the page could not refresh: ${err.message}`);
  }
}

function logPounds() {
  return Number($("entry-stone").value) * 14 + Number($("entry-lb").value);
}

function fillPounds(totalLb) {
  const { stone, lb } = stoneAndLb(totalLb);
  $("entry-stone").value = stone;
  $("entry-lb").value = lb;
}

/* Show one weight in the kg field and in the stone and pounds fields. */
function fillWeight(kg) {
  for (const id of ["entry-weight", "entry-stone", "entry-lb"]) $(id).value = "";
  if (!kg) return;
  $("entry-weight").value = fmt1(kg);
  fillPounds(kgToImperial(kg).lb);
}

/* A new unit shows the same weight, not an old one. */
function onWeightUnitChange() {
  const toStLb = checkedRadio("weight-unit") === "st-lb";
  fillWeight(toStLb ? Number($("entry-weight").value) : stoneLbToKg(0, logPounds()));
  syncWeightUnitUi();
  saveUnitPreference();
}

/* The − and + buttons, the quick amounts and the exercise types. */
function onLogClick(ev) {
  const btn = ev.target.closest("button");
  if (!btn) return;
  if (btn.dataset.set) {
    $(btn.dataset.set).value = btn.dataset.value;
  } else if (btn.dataset.step === "entry-weight" && checkedRadio("weight-unit") === "st-lb") {
    fillPounds(stepValue(logPounds(), 2 * Number(btn.dataset.by)));
  } else if (btn.dataset.step) {
    $(btn.dataset.step).value = stepValue($(btn.dataset.step).value, Number(btn.dataset.by));
  } else if (btn.dataset.exerciseType) {
    for (const b of document.querySelectorAll("#exercise-types button")) b.setAttribute("aria-pressed", String(b === btn));
    showLogStep(1);
  }
}

/* ---- tell the fox (R5) --------------------------------------------------- */

/* The server proposes entries for one sentence and stores nothing. The user
 * checks the cards, and each card is saved with the endpoint of its kind. */
const TELL_KINDS = {
  exercise: "Exercise",
  meal: "Meal",
  weight: "Weight",
  mood: "Mood",
  habit: "Habit",
};
let tellRead = null; // the AbortController of the sentence that the model reads
let tellSaving = false;
let tellStale = false; // entries were saved, and the page does not show them yet
let tellCount = 0; // makes the ids of the card fields unique

async function loadTell() {
  let enabled = false;
  let dictation = false;
  try {
    ({ enabled, dictation } = await fetchJson("/api/log/parse"));
  } catch (_) {
    /* the other tiles still work */
  }
  document.querySelector('[data-add="tell"]').hidden = !enabled;
  $("meal-photo").hidden = !enabled;
  const speaks = dictation && navigator.mediaDevices && window.MediaRecorder;
  for (const btn of document.querySelectorAll(".fox-speak")) btn.hidden = !speaks;
}

/* ---- dictation for "Tell the fox" and the coach ----
 * `name` is "tell" or "coach": the ids are <name>-text, -speak and -read. */

const SPEECH_RATE = 16000; // samples per second; the server expects this
const SPEECH_MAX_MS = 30000;
let speech = null; // the recording: { name, stop, cancelled }

function setSpeaking(name, label) {
  const button = $(`${name}-speak`);
  button.querySelector("span").textContent = label ?? "Speak";
  button.classList.toggle("busy", Boolean(label));
  button.setAttribute("aria-pressed", String(label === "Stop"));
  button.disabled = Boolean(label) && label !== "Stop";
  $(`${name}-read`).disabled = Boolean(label);
}

/* Record until the user presses Stop or 30 seconds pass. */
async function record(mine) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } });
  try {
    if (mine.cancelled) return null;
    const recorder = new MediaRecorder(stream);
    const parts = [];
    recorder.addEventListener("dataavailable", (ev) => parts.push(ev.data));
    const ended = new Promise((resolve, reject) => {
      recorder.addEventListener("stop", resolve);
      recorder.addEventListener("error", () => reject(new Error("the recording stopped")));
    });
    mine.stop = () => { if (recorder.state !== "inactive") recorder.stop(); };
    recorder.start();
    setSpeaking(mine.name, "Stop");
    const limit = setTimeout(mine.stop, SPEECH_MAX_MS);
    await ended.finally(() => clearTimeout(limit));
    return new Blob(parts, { type: recorder.mimeType });
  } finally {
    for (const track of stream.getTracks()) track.stop(); // the phone shows no microphone sign now
  }
}

/* The recording as plain 16-bit samples, so that the server never reads a sound file. */
async function speechSamples(blob) {
  const context = new OfflineAudioContext(1, 1, SPEECH_RATE); // decodes to its own rate
  const sound = await context.decodeAudioData(await blob.arrayBuffer());
  return samplesToPcm(sound.getChannelData(0), SPEECH_RATE * (SPEECH_MAX_MS / 1000));
}

function speechError(err) {
  if (err.name === "NotAllowedError") return "I need the microphone. Allow it for this app in the settings of your phone.";
  if (err.message.startsWith("429: ")) return `I need a rest: ${err.message.slice(5)}.`;
  return "I cannot listen at the moment. You can type it.";
}

async function speak(name) {
  if (speech) {
    speech.stop?.();
    return;
  }
  const mine = { name, cancelled: false, stop: null, abort: new AbortController() };
  speech = mine;
  mixIsland();
  showLogError("");
  setSpeaking(name, "Starting…");
  let error = "";
  try {
    const blob = await record(mine);
    if (blob && !mine.cancelled) {
      setSpeaking(name, "Writing…");
      const { text } = await fetchJson("/api/dictate", {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: await speechSamples(blob),
        signal: mine.abort.signal,
      });
      if (!mine.cancelled) {
        const box = $(`${name}-text`);
        if (text) box.value = joinSpeech(box.value, text, box.maxLength);
        else error = "I heard no words. Try again.";
      }
    }
  } catch (err) {
    error = speechError(err);
  }
  if (mine.cancelled) return; // the user closed the steps
  speech = null;
  mixIsland();
  setSpeaking(name, null);
  showLogError(error);
}

function cancelSpeech() {
  if (!speech) return;
  speech.cancelled = true;
  speech.abort.abort();
  speech.stop?.();
  setSpeaking(speech.name, null);
  speech = null;
  mixIsland();
}

function setReading(name, reading) {
  $(`${name}-speak`).disabled = reading;
  $("log-flow").setAttribute("aria-busy", String(reading));
  $(`${name}-read`).disabled = reading;
  $(`${name}-text`).readOnly = reading;
  $("log-question").textContent = reading ? "Let me think…" : logSteps[logStep].dataset.ask;
}

async function readTell(ev) {
  ev.preventDefault();
  const text = $("tell-text").value.trim();
  if (!text || tellRead || speech) return;
  const read = new AbortController();
  tellRead = read;
  showLogError("");
  $("tell-manual").hidden = true;
  setReading("tell", true);
  $("log-question").focus();
  let entries = [];
  let error = "I found nothing to log. Name the food, the exercise, the weight or the feeling.";
  try {
    ({ entries } = await fetchJson("/api/log/parse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
      signal: read.signal,
    }));
  } catch (err) {
    error = err.message.startsWith("429: ")
      ? `I need a rest: ${err.message.slice(5)}.`
      : "I cannot read sentences at the moment.";
  }
  if (read.signal.aborted) return; // the user closed the steps
  tellRead = null;
  setReading("tell", false);
  if (!entries.length) {
    showLogError(error);
    $("tell-manual").hidden = false;
    return;
  }
  $("tell-cards").replaceChildren(...entries.map(buildTellCard));
  showTellCount();
  showLogStep(1);
}

/* ---- the coach (R6) ------------------------------------------------------ */

/* The server keeps neither the message nor the reply. If it gives no answer in
 * time, nobody checked the message, so the help numbers show with the buttons. */
const COACH_WAIT_MS = 20000; // the server gives up after 18 s
const COACH_AWAY = { reply: "I cannot think clearly at the moment. If something worries you, these people can help. If not, what would help today?", offer: null, help: true, wishes: true };
let coachRead = null; // the AbortController of the message
let coachAnswer = null; // the answer on the screen
let coachBusy = false;

async function askCoach(ev) {
  ev.preventDefault();
  const text = $("coach-text").value.trim();
  if (!text || coachRead || speech) return;
  const read = new AbortController();
  coachRead = read;
  showLogError("");
  setReading("coach", true);
  $("log-question").focus();
  let late = false;
  const timer = setTimeout(() => { late = true; read.abort(); }, COACH_WAIT_MS);
  let answer = COACH_AWAY;
  try {
    answer = await fetchJson("/api/coach", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
      signal: read.signal,
    });
  } catch (_) {
    /* the help numbers and the buttons show */
  }
  clearTimeout(timer);
  if (read.signal.aborted && !late) return; // the user closed the steps
  coachRead = null;
  setReading("coach", false);
  showCoachAnswer(answer);
  if (answer.quiet_started) await refreshDay().catch(() => { /* the next load shows it */ });
}

function showCoachAnswer(answer) {
  coachAnswer = answer;
  const { offer } = answer;
  $("coach-reply").textContent = answer.reply;
  $("coach-help").hidden = !answer.help;
  $("coach-change").hidden = !offer;
  $("coach-change").textContent = offer ? coachOfferText(offer) : "";
  $("coach-wishes").hidden = !answer.wishes;
  $("coach-yes").hidden = !offer;
  $("coach-undo").hidden = !answer.quiet_started;
  $("coach-keep").textContent = offer || answer.wishes ? "Keep my quests" : "Close";
  if (answer.quiet_started) $("coach-reply").textContent += " Today is now a quiet day, with only gentle quests.";
  showLogStep(1);
  $("coach-reply").focus();
}

/* One change to today. An error stays on the screen, with the answer. */
async function coachChange(change, message) {
  if (coachBusy) return;
  coachBusy = true;
  const controls = $("log-coach").querySelectorAll("button");
  for (const btn of controls) btn.disabled = true;
  showLogError("");
  try {
    await change();
  } catch (err) {
    showLogError(`Could not change the day: ${err.message}`);
    return;
  } finally {
    coachBusy = false;
    for (const btn of controls) btn.disabled = false;
  }
  closeLog();
  toast(message);
  try {
    await refreshDay();
  } catch (err) {
    toast(`${message}, but the page could not refresh: ${err.message}`);
  }
}

function acceptCoachOffer() {
  const { offer } = coachAnswer;
  return coachChange(() => {
    const { url, body } = coachRequest(offer);
    return body ? postJson(url, body) : fetchJson(url, { method: "POST" });
  }, offer.kind === "quiet" ? "Today is a quiet day" : "Quest changed");
}

function undoCoachQuietDay() {
  return coachChange(() => fetchJson("/api/quiet-day", { method: "DELETE" }), "The quiet day is off");
}

async function onCoachWish(ev) {
  const want = ev.target.closest("[data-want]")?.dataset.want;
  if (!want || coachBusy) return;
  if (want === "quiet") {
    coachAnswer = { offer: { kind: "quiet" } };
    await acceptCoachOffer();
    return;
  }
  coachBusy = true;
  showLogError("");
  try {
    const answer = await postJson("/api/coach/wish", { want });
    // Nobody checked the message, so the help numbers stay.
    if ($("log-flow").open) showCoachAnswer({ ...answer, help: true });
  } catch (err) {
    showLogError(`Could not find a quest: ${err.message}`);
  } finally {
    coachBusy = false;
  }
}

/* The message is private, so it does not stay in the closed page. */
function forgetCoach() {
  if (coachRead) {
    coachRead.abort();
    coachRead = null;
    setReading("coach", false);
  }
  coachAnswer = null;
  $("coach-text").value = "";
  $("coach-reply").textContent = "";
}

function tellField(label, control, name) {
  const wrap = document.createElement("label");
  control.dataset.field = name;
  wrap.append(label, control);
  return wrap;
}

function tellInput(type, value, attributes = {}) {
  const input = document.createElement("input");
  input.type = type;
  for (const [name, setting] of Object.entries(attributes)) input.setAttribute(name, setting);
  input.value = value ?? "";
  return input;
}

function tellSelect(options, value) {
  const select = document.createElement("select");
  for (const [key, label] of options) select.append(new Option(label, key));
  select.value = value;
  return select;
}

/* A number with − and + buttons, and quick amounts when the text gave none. */
function tellAmount(label, name, value, by, amounts) {
  const id = `tell-amount-${++tellCount}`;
  const input = tellInput("number", value, { id, min: by < 1 ? "0.1" : "1", step: by < 1 ? "any" : "1", inputmode: by < 1 ? "decimal" : "numeric", required: "" });
  const button = (text, spoken, data) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = text;
    btn.setAttribute("aria-label", spoken);
    Object.assign(btn.dataset, data);
    return btn;
  };
  const row = document.createElement("div");
  row.className = "tell-amount";
  row.append(
    button("−", `Less: ${label}`, { step: id, by: -by }),
    tellField(label, input, name),
    button("+", `More: ${label}`, { step: id, by }),
  );
  if (value != null) return [row];
  const chips = document.createElement("div");
  chips.className = "log-chips";
  for (const amount of amounts) {
    const chip = button(String(amount), `${label}: ${amount}`, { set: id, value: amount });
    chip.className = "secondary";
    chips.append(chip);
  }
  return [row, chips];
}

function tellWeight(kg) {
  if (checkedRadio("weight-unit") !== "st-lb") {
    return tellAmount("Kilograms", "weight_kg", kg == null ? null : fmt1(kg), 0.1, []);
  }
  const { stone, lb } = kg == null ? { stone: "", lb: "" } : stoneAndLb(kgToImperial(kg).lb);
  const row = document.createElement("div");
  row.className = "tell-pair";
  row.append(
    tellField("Stone", tellInput("number", stone, { min: "1", step: "1", inputmode: "numeric", required: "" }), "stone"),
    tellField("Pounds", tellInput("number", lb, { min: "0", max: "14", step: "any", inputmode: "decimal", required: "" }), "lb"),
  );
  return [row];
}

function tellFields(entry) {
  switch (entry.kind) {
    case "exercise":
      return [
        tellField("Type", tellSelect(EXERCISE_TYPES.map((type) => [type, `${type[0].toUpperCase()}${type.slice(1)}`]), entry.exercise_type), "exercise_type"),
        ...tellAmount("Minutes", "duration_min", entry.duration_min, 5, [10, 20, 30, 45]),
      ];
    case "meal": {
      const fields = [
        tellField("Food", tellInput("text", entry.description, { maxlength: "300" }), "description"),
        ...tellAmount("Calories", "calories", entry.calories == null ? null : Math.round(entry.calories), 50, [300, 500, 700, 900]),
      ];
      if (entry.calories_estimated || entry.saved_meal) {
        const note = document.createElement("p");
        note.className = "tell-estimate";
        note.textContent = entry.saved_meal ? "The calories are from your saved meal." : "The calories are an estimate.";
        fields.push(note);
      }
      return fields;
    }
    case "weight":
      return tellWeight(entry.weight_kg);
    case "mood":
      return [tellField("You feel", tellSelect(MOOD_LABELS.map((label, i) => [i + 1, label]).reverse(), entry.mood), "mood")];
    case "habit":
      return [tellField("Which one", tellSelect(HABIT_TYPES.map((type) => [type, habitLabel(type)]), entry.habit_type), "habit_type")];
    default:
      throw new Error(`Unknown entry kind: ${entry.kind}`);
  }
}

function buildTellCard(entry) {
  const title = TELL_KINDS[entry.kind];
  const card = document.createElement("li");
  card.className = "tell-card";
  card.dataset.kind = entry.kind;
  // The card shows whole calories.
  card.mealSource = { name: entry.description, calories: Math.round(entry.calories), nutrients: entry.nutrients };
  const head = document.createElement("div");
  head.className = "tell-head";
  const tileIcon = document.querySelector(`.add-tile[data-add="${entry.kind}"] .line-icon`).cloneNode(true);
  const name = document.createElement("h3");
  name.textContent = title;
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "secondary tell-remove";
  remove.textContent = "Remove";
  remove.setAttribute("aria-label", `Remove: ${title}`);
  head.append(tileIcon, name, remove);
  const error = document.createElement("p");
  error.className = "hint error";
  error.setAttribute("role", "alert");
  error.hidden = true;
  card.append(head, ...tellFields(entry), tellField("Day", tellInput("date", entry.date, { required: "" }), "date"), error);
  return card;
}

function showTellCount() {
  const count = $("tell-cards").children.length;
  $("tell-save").textContent = count > 1 ? `Save all ${count}` : "Save";
}

function onTellCards(ev) {
  const card = ev.target.closest(".tell-card");
  if (!card) return;
  if (ev.target.closest(".tell-remove")) {
    card.remove();
    showTellCount();
    if ($("tell-cards").children.length) $("log-question").focus();
    else if (tellStale) closeLog();
    else showLogStep(0);
  } else if (ev.target.closest("[data-step]") || (ev.type === "input" && ev.target.dataset.field === "calories")) {
    // The number is the user's own now.
    card.querySelector(".tell-estimate")?.remove();
  }
}

/* Save the cards one by one. A saved card leaves the list, so a second press
 * sends only the ones that failed. */
async function saveTell(ev) {
  ev.preventDefault();
  if (tellSaving) return;
  tellSaving = true;
  $("tell-fields").disabled = true;
  $("log-close").disabled = true;
  showLogError("");
  let saved = 0;
  for (const card of [...$("tell-cards").children]) {
    const error = card.querySelector(".error");
    error.hidden = true;
    const values = Object.fromEntries([...card.querySelectorAll("[data-field]")].map((field) => [field.dataset.field, field.value]));
    const { url, body } = tellRequest(card.dataset.kind, values, card.mealSource);
    try {
      await fetchJson(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      saved += 1;
      tellStale = true;
      card.remove();
    } catch (err) {
      error.textContent = `Save failed: ${err.message}`;
      error.hidden = false;
    }
  }
  tellSaving = false;
  $("tell-fields").disabled = false;
  $("log-close").disabled = false;
  showTellCount();
  const failed = $("tell-cards").children.length;
  if (failed) {
    showLogError(`${saved} saved, ${failed} not saved. Try again.`);
    return;
  }
  closeLog();
  toast(saved === 1 ? "Entry saved" : `${saved} entries saved`);
  playSound("save");
}

/* ---- a packet with a barcode --------------------------------------------- */

const SCAN_FORMATS = ["ean_13", "ean_8", "upc_a"];
const SCAN_WAIT_MS = 150;
const SCANNER_URL = "/static/vendor/barcode-detector-3.2.6/";
let scan = null; // the camera that looks for a barcode: { stream }
let packetFood = null; // the food on the screen
let mealSource = null; // the packet or the saved meal that filled the meal step (see keptNutrients)
let packetAsked = 0; // changes with each question, so that a late answer is not shown

async function loadPackets() {
  let enabled = false;
  try {
    ({ enabled } = await fetchJson("/api/packet"));
  } catch (_) {
    /* the user can still type the calories */
  }
  $("packet").hidden = !enabled;
}

/* The reader of the browser, or our own copy of one. The iPhone has none. */
async function barcodeReader() {
  if (window.BarcodeDetector) {
    const formats = await window.BarcodeDetector.getSupportedFormats().catch(() => []);
    if (SCAN_FORMATS.every((format) => formats.includes(format))) return new window.BarcodeDetector({ formats: SCAN_FORMATS });
  }
  if (!window.BarcodeDetectionAPI) {
    await new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = `${SCANNER_URL}ponyfill.js`;
      script.onload = resolve;
      script.onerror = () => { script.remove(); reject(new Error("no reader")); };
      document.head.append(script);
    });
    // Without this the reader gets its program from another website.
    window.BarcodeDetectionAPI.prepareZXingModule({ overrides: { locateFile: (path) => SCANNER_URL + path } });
  }
  return new window.BarcodeDetectionAPI.BarcodeDetector({ formats: SCAN_FORMATS });
}

function stopScan() {
  for (const track of scan?.stream?.getTracks() ?? []) track.stop();
  scan = null;
  $("packet-view").hidden = true;
  $("packet-video").srcObject = null;
}

function closePacketScan() {
  packetAsked += 1;
  stopScan();
  $("packet-scan").hidden = true;
  $("packet-code").value = "";
  $("packet-hint").textContent = "";
  $("packet-pick").setAttribute("aria-expanded", "false");
}

function hidePacket() {
  closePacketScan();
  packetFood = null;
  mealSource = null;
  $("packet-result").hidden = true;
  $("packet-eaten").value = ""; // a hidden field with a wrong value would stop the form
}

/* The numbers of the last packet go with it. */
function clearPacketMeal() {
  if (packetFood) for (const id of ["meal-calories", "meal-name"]) $(id).value = "";
  hidePacket();
}

async function scanPacket() {
  if (!$("packet-scan").hidden) {
    closePacketScan();
    return;
  }
  clearPacketMeal();
  clearPhotoMeal();
  hidePhoto();
  $("shared-portions").hidden = true; // the packet gives the calories now
  $("shared-eaten").value = "";
  showLogError("");
  $("packet-scan").hidden = false;
  $("packet-pick").setAttribute("aria-expanded", "true");
  const mine = { stream: null };
  scan = mine;
  $("packet-hint").textContent = "Starting the camera…";
  try {
    if (!navigator.mediaDevices) throw new Error("no camera");
    const [reader, stream] = await Promise.all([
      barcodeReader(),
      navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1280 }, height: { ideal: 720 } } }).then((got) => {
        if (scan === mine) mine.stream = got;
        else for (const track of got.getTracks()) track.stop(); // the user closed the scan
        return got;
      }),
    ]);
    if (scan !== mine) return;
    const video = $("packet-video");
    video.srcObject = stream;
    $("packet-view").hidden = false;
    await video.play();
    $("packet-hint").textContent = "Hold the barcode inside the frame.";
    while (scan === mine) {
      const found = await reader.detect(video).catch(() => []); // a frame can fail
      const code = found.map((item) => barcodeDigits(item.rawValue)).find(Boolean);
      if (code && scan === mine) {
        stopScan();
        await findPacket(code);
        return;
      }
      await new Promise((resolve) => { setTimeout(resolve, SCAN_WAIT_MS); });
    }
  } catch (err) {
    if (scan !== mine) return;
    stopScan();
    $("packet-hint").textContent = err.name === "NotAllowedError"
      ? "I need the camera. Allow it for this app in the settings of your phone, or type the number."
      : "I cannot use the camera. Type the number.";
  }
}

async function findPacket(code) {
  packetAsked += 1;
  const asked = packetAsked;
  $("packet-hint").textContent = "Let me look…";
  let food = null;
  let error = `I do not know packet ${code}. Type the calories from the packet, or scan a different one.`;
  try {
    ({ food } = await postJson("/api/packet", { code }));
  } catch (_) {
    error = "I cannot look for packets at the moment. Type the calories from the packet.";
  }
  if (asked !== packetAsked) return; // the user closed the scan
  if (food) showPacket(food);
  else $("packet-hint").textContent = error;
}

function findTypedPacket() {
  stopScan();
  const code = barcodeDigits($("packet-code").value);
  if (code) void findPacket(code);
  else $("packet-hint").textContent = "This number is not complete, or one digit is wrong.";
}

function showPacket(food) {
  closePacketScan();
  packetFood = food;
  const title = packetTitle(food);
  food.filledName = title.length > $("meal-name").maxLength ? food.name : title;
  $("meal-name").value = food.filledName;
  $("packet-name").textContent = title;
  $("packet-doubt").hidden = !food.doubtful;
  $("packet-unit").textContent = `You ate (${food.unit})`;
  const amounts = packetAmounts(food);
  $("packet-amounts").replaceChildren(...amounts.map(({ amount, text }) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "secondary";
    button.textContent = text;
    button.addEventListener("click", () => fillPacket(amount));
    return button;
  }));
  $("packet-result").hidden = false;
  fillPacket(amounts[0].amount);
}

function fillPacket(amount) {
  $("packet-eaten").value = amount;
  fillPacketCalories();
}

/* Without an amount there is no sum, so the field stays empty. */
function fillPacketCalories() {
  if (!packetFood) return;
  const eaten = Number($("packet-eaten").value);
  const calories = packetCalories(packetFood, eaten);
  $("meal-calories").value = calories ?? "";
  $("packet-kcal").textContent = calories ? `${calories} kcal` : "Type the amount.";
  const nutrients = packetNutrients(packetFood, eaten);
  $("packet-nutrients").textContent = nutrientsText(nutrients);
  mealSource = { name: packetFood.filledName, calories, nutrients };
}

/* ---- calories from a photo of a recipe or a plate ------------------------ */

const PHOTO_SIDE = 1600; // pixels; the server refuses more than 2000
const RECIPE_SIDE = 3000; // small print needs more; also the limit of the server
let photoRead = null; // the AbortController of the photo that the model reads
let recipe = null; // what the model found in the photo of a recipe

/* A hidden field with a value that is not valid would stop the form without a message. */
function showPlateAsk(open) {
  $("plate-ask").hidden = !open;
  if (!open) for (const id of ["plate-name", "plate-weight"]) $(id).value = "";
  $("plate-pick").setAttribute("aria-expanded", String(open));
}

function hidePhoto() {
  showPlateAsk(false);
  clearQuestions();
  $("photo-result").hidden = true;
  for (const id of ["recipe-makes", "recipe-eaten"]) $(id).value = "";
}

/* The meal on the screen is no longer the one of the recipe photo. */
function clearQuestions() {
  $("recipe-questions").replaceChildren();
  $("recipe-nutrients").textContent = "";
  mealSource = null;
  openedRecipe = null;
}

/* A new photo replaces the last one, so the numbers of the last one go. */
function clearPhotoMeal() {
  if ($("photo-result").hidden) return;
  clearQuestions();
  $("photo-result").hidden = true;
  for (const id of ["meal-calories", "meal-name", "recipe-makes", "recipe-eaten"]) $(id).value = "";
}

/* A smaller JPEG copy. The copy has no location or other data of the photo. */
async function shrinkPhoto(file, side) {
  const photo = await createImageBitmap(file);
  const { width, height } = fitWithin(photo.width, photo.height, side);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  canvas.getContext("2d").drawImage(photo, 0, 0, width, height);
  photo.close();
  const blob = await new Promise((resolve) => { canvas.toBlob(resolve, "image/jpeg", 0.85); });
  if (!blob) throw new Error("no JPEG");
  return blob;
}

function setPhotoReading(reading) {
  $("log-fox").dataset.pose = reading ? "read" : "think";
  $("log-flow").setAttribute("aria-busy", String(reading));
  for (const control of $("meal-form").querySelectorAll("button, input")) control.disabled = reading;
  $("log-question").textContent = reading ? "Let me look at it. This can take a minute…" : logSteps[logStep].dataset.ask;
}

function photoError(err) {
  if (err.message.startsWith("409: ")) return "I am still reading your last recipe. Wait for it, or stop it on the Today page.";
  if (err.message.startsWith("429: ")) return `I need a rest: ${err.message.slice(5)}.`;
  return "I cannot read photos at the moment.";
}

/* Send the photo from a file input. `send` gives the request for the small
 * photo, `show` returns false when the model found nothing. */
async function readPhoto(input, { side, send, show, nothing }) {
  const [file] = input.files;
  input.value = ""; // the same photo can be chosen again
  if (!file || photoRead) return;
  const read = new AbortController();
  photoRead = read;
  clearPhotoMeal();
  clearPacketMeal();
  $("shared-portions").hidden = true; // the photo gives the calories now
  $("shared-eaten").value = "";
  showLogError("");
  setPhotoReading(true);
  $("log-question").focus();
  let answer = null;
  let error = nothing;
  try {
    const photo = await shrinkPhoto(file, side).catch(() => null);
    if (photo) {
      const { url, type, body } = await send(photo);
      answer = await fetchJson(url, { method: "POST", headers: { "Content-Type": type }, body, signal: read.signal });
    } else {
      error = "I cannot open this photo. Try a different one.";
    }
  } catch (err) {
    error = photoError(err);
  }
  if (read.signal.aborted) return; // the user closed the steps
  photoRead = null;
  setPhotoReading(false);
  if (!answer || !show(answer)) showLogError(error);
}

/* The server reads in the background, so the steps close and the user continues. */
function readRecipe() {
  clearPhotoMeal();
  hidePhoto();
  const date = $("meal-date").value || todayLocal();
  const time = $("meal-time").value || (date === todayLocal() ? new Date().toTimeString().slice(0, 5) : "");
  return readPhoto($("recipe-file"), {
    side: RECIPE_SIDE,
    send: (photo) => ({ url: `${RECIPE_URL}?${new URLSearchParams({ date, time })}`, type: "image/jpeg", body: photo }),
    show: ({ job }) => {
      closeLog();
      showRecipeJob(job);
      toast(recipeJobRow("reading").text);
      return true;
    },
  });
}

function base64Of(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(",") + 1));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

function readPlate() {
  const name = $("plate-name").value.trim();
  const weight = Number($("plate-weight").value) || null;
  return readPhoto($("plate-file"), {
    side: PHOTO_SIDE,
    send: async (photo) => ({ url: "/api/plate/read", type: "application/json", body: JSON.stringify({ photo: await base64Of(photo), name, weight_g: weight }) }),
    show: ({ plate }) => showPlate(plate, name),
    nothing: "I see no food in this photo. Try a different one.",
  });
}

/* `foods` is a list of [words, food]. */
function showPhoto(notes, foods) {
  $("photo-note").textContent = notes.join(" ");
  $("photo-details").hidden = !foods.length;
  $("photo-foods").replaceChildren(...foods.map(([words, food]) => {
    const li = document.createElement("li");
    li.textContent = `${words}, ${food.grams} g: ${food.kcal} kcal`;
    return li;
  }));
  $("photo-result").hidden = false;
}

/* The boxes for the name and the weight stay open, so that the user can try again. */
function showPlate(plate, name) {
  if (!plate) return false;
  clearQuestions();
  $("photo-details").open = false;
  $("recipe-portions").hidden = true;
  if (name) $("meal-name").value = name;
  $("meal-calories").value = Math.max(1, plate.foods.reduce((sum, item) => sum + item.kcal, 0));
  showPhoto([plate.weighed
    ? "This is an estimate from the photo and your weight. Check the foods below."
    : "This is a rough estimate, because I had to guess the weight. Check the foods below."], plate.foods.map((food) => [food.name, food]));
  return true;
}

function showRecipe(found) {
  recipe = found;
  const servings = recipe.servings || recipe.other_servings;
  $("meal-name").value = recipe.title;
  $("recipe-portions").hidden = false;
  $("recipe-makes-label").hidden = Boolean(recipe.printed_kcal);
  $("recipe-makes").value = servings ?? "";
  $("recipe-eaten").value = 1;
  $("photo-details").open = false;
  const asked = recipe.printed_kcal ? [] : recipe.ingredients.filter((item) => item.ask);
  $("recipe-questions").replaceChildren(...asked.map(recipeQuestion));
  showRecipeFoods();
}

function showRecipeFoods() {
  showPhoto(recipeNotes(recipe), recipe.printed_kcal ? [] : recipe.ingredients
    .filter((item) => recipeFood(item)?.grams)
    .map((item) => {
      const words = recipeText(item.useOther ? item.other : item.text);
      return [item.other && !item.ask ? `${words} (or "${recipeText(item.other)}")` : words, recipeFood(item)];
    }));
  fillRecipeCalories();
}

/* No answer is chosen, and the browser stops the save until there is one. */
function recipeQuestion(item, number) {
  const box = document.createElement("fieldset");
  const legend = document.createElement("legend");
  legend.textContent = "Which is correct?";
  box.append(legend, ...[[item.text, item.food], [item.other, item.other_food]].map(([text, food], i) => {
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "radio";
    input.name = `recipe-question-${number}`;
    input.required = true;
    input.addEventListener("change", () => {
      item.useOther = i === 1;
      showRecipeFoods();
    });
    label.append(input, `${recipeText(text)} (${food ? `${food.kcal} kcal` : "calories not known"})`);
    return label;
  }));
  return box;
}

/* Without the number of portions there is no sum, so the field stays empty. */
function fillRecipeCalories() {
  const portions = [Number($("recipe-makes").value), Number($("recipe-eaten").value)];
  const calories = recipeCalories(recipe, ...portions);
  const nutrients = recipeNutrients(recipe, ...portions);
  $("meal-calories").value = calories ?? "";
  $("recipe-nutrients").textContent = nutrients ? `Rough estimate: ${nutrientsText(nutrients)}` : "";
  mealSource = { name: recipe.title, calories, nutrients };
}

/* ---- a recipe photo that the server reads ---- */

const RECIPE_URL = "/api/recipe/read";
const RECIPE_POLL_MS = 4000; // less than RECIPE_NOTICE_WAIT_S of the server
const RECIPE_KEY = "recipe-job"; // the id of a photo with no answer from the user yet
let recipeJob = null; // the last answer of the server
let recipeTimer = null;
let openedRecipe = null; // the id of the photo that filled the meal step
let droppedRecipe = null; // the id of a photo that the user stopped, deleted or saved
let recipeAccount = 0; // changes at each sign-out, so that a late answer is not shown

function showRecipeJob(job) {
  recipeJob = job;
  if (job && job.state !== "lost") localStorage.setItem(RECIPE_KEY, job.id);
  else localStorage.removeItem(RECIPE_KEY);
  const appears = $("recipe-job").hidden && job;
  $("recipe-job").hidden = !job;
  setFoxMood();
  if (appears) bringFoxForward();
  clearTimeout(recipeTimer);
  if (!job) return;
  const { text, open, drop } = recipeJobRow(job.state);
  if ($("recipe-job-text").textContent !== text) $("recipe-job-text").textContent = text;
  $("recipe-job-open").hidden = !open;
  $("recipe-job-open").textContent = open ?? "";
  $("recipe-job-drop").textContent = drop;
  if (job.state === "reading") recipeTimer = setTimeout(checkRecipe, RECIPE_POLL_MS);
}

/* A page on the screen tells the server that it shows the result, and then the
 * server sends no notification. */
async function checkRecipe() {
  clearTimeout(recipeTimer);
  if (document.hidden || trackerEl.hidden) return;
  const before = recipeJob;
  const account = recipeAccount;
  let job;
  try {
    ({ job } = await fetchJson(RECIPE_URL));
  } catch (_) {
    if (before?.state === "reading" && account === recipeAccount) recipeTimer = setTimeout(checkRecipe, RECIPE_POLL_MS);
    return;
  }
  if (recipeJob !== before || account !== recipeAccount) return; // the user sent or stopped a photo in the meantime
  if (job && job.id === droppedRecipe) job = null; // the server did not delete it yet
  if (!job && localStorage.getItem(RECIPE_KEY)) job = { id: "", state: "lost" };
  if (!job && before?.state === "lost") return;
  showRecipeJob(job);
  if (job?.id && job.state !== "reading" && !document.hidden && (before?.state === "reading" || $("recipe-job").checkVisibility())) {
    void fetchJson(`${RECIPE_URL}/${job.id}/seen`, { method: "POST" }).catch(() => {});
  }
  if (before?.state === "reading" && job && job.state !== "reading") {
    toast(recipeJobRow(job.state).text, job.state === "ready" ? openRecipeJob : null);
  }
}

function openRecipeJob() {
  if (!recipeJob || $("log-flow").open) return;
  const { id, state, date, time, recipe: found } = recipeJob;
  openLog("log-meal");
  if (state !== "ready") {
    $("recipe-file").click();
    return;
  }
  $("meal-date").value = date;
  $("meal-time").value = time ?? "";
  showLogWhen("meal");
  showRecipe(structuredClone(found)); // the choices stay out of the saved answer
  openedRecipe = id;
}

function dropRecipeJob() {
  const id = recipeJob?.id;
  droppedRecipe = id;
  showRecipeJob(null);
  if (id) void fetchJson(`${RECIPE_URL}/${id}`, { method: "DELETE" }).catch(() => {});
}

function stopTell() {
  if (!tellRead) return;
  tellRead.abort();
  tellRead = null;
  setReading("tell", false);
}

/* The page loads once, after the steps close, so the rewards show once. */
async function onLogClosed() {
  hidePacket(); // the camera stops
  cancelSpeech();
  forgetCoach();
  if (photoRead) {
    photoRead.abort();
    photoRead = null;
    setPhotoReading(false);
  }
  stopTell();
  if (!tellStale) return;
  tellStale = false;
  try {
    await loadData();
  } catch (err) {
    toast(`The entries are saved, but the page could not refresh: ${err.message}`);
  }
}

/* ---- today's plant ------------------------------------------------------ */

/* Centre of each bud on the 400 x 620 map. The three quests have no order, so
 * no bud is marked as the next one. The server assigns three quests a day. */
const BUD_SPOTS = [[108, 372], [200, 300], [292, 372]];
const SVG_NS = "http://www.w3.org/2000/svg";
let selectedQuestId = null;

let plantQuests = [];
// The finished quests whose full-screen reward is still open. Their buds wait,
// so that the user sees them open.
const freshBuds = new Set();

/* The fox holds a book while the server reads a recipe photo. */
function setFoxMood() {
  const pose = recipeJob?.state === "reading" ? "read" : plantState(plantQuests, dayNote).pose;
  $("garden-fox").dataset.mood = pose;
  todayFox.setMood(pose);
}

/* A card on Today covers the back of the scene, so the fox comes to the front. */
function bringFoxForward() {
  if (!tending) void todayFox.goHome();
}

function drawPlantState() {
  const state = plantState(plantQuests, dayNote);
  const done = plantQuests.filter((q) => q.status === "done").length;
  $("plant-root").dataset.state = state.inBloom && !freshBuds.size ? "bloom" : "growing";
  $("plant-root").setAttribute("aria-label", `Today's plant, ${done} of ${plantQuests.length} buds in bloom`);
  setFoxMood();
  $("garden-say").textContent = foxSleeps ? "Shh, the fox is asleep." : state.say;
}

/* ---- the sky of the day, and the night when the fox sleeps ---------------- */

const DEFAULT_BEDTIME = "22:00";
/* Each scene with the box that its weather fills, and the size of a drop. */
const WEATHER_BOXES = {
  "garden-map": [[-100, -60, 600, 680], 1],
  "world-island": [[0, 0, 240, 150], 0.4],
  valley: [[0, 0, 360, 330], 0.6],
  "place-scene": [[0, 0, 360, 440], 0.8],
};
const SCENES = Object.keys(WEATHER_BOXES);
let foxSleeps = false;
const SKY_TURN_MS = 6000; // a new sky comes slowly: --turn in style.css

const foxBedtime = () => localStorage.getItem("fox-bedtime") ?? DEFAULT_BEDTIME;

/* The place and the weather of the sky: { place, weather }, and when they came. */
let skyNow = null;
let skyAsked = 0;
const SKY_MS = 30 * 60_000;
const SKY_WORDS = { clear: "clear sky", partly: "some clouds", cloudy: "cloudy", fog: "fog", rain: "rain", snow: "snow", thunder: "thunder" };
const usesPhone = () => localStorage.getItem("sky-phone") === "1";

const phoneSpot = () => new Promise((resolve, reject) => {
  if (!navigator.geolocation) reject(new Error("no location"));
  else navigator.geolocation.getCurrentPosition(({ coords }) => resolve({ lat: coords.latitude, lon: coords.longitude }), reject, { maximumAge: SKY_MS, timeout: 15_000 });
});
/* Only a rough place leaves the phone. */
const rough = (degrees) => Math.round(degrees * 10) / 10;

function showSky(sky) {
  skyNow = sky;
  const { place, weather } = sky ?? {};
  const where = place && (place.name ?? "At this phone");
  $("sky-now").textContent = place ? `${where}: ${weather ? SKY_WORDS[weather.sky] : "the weather is not available now"}.` : "No place yet. The sky uses the time in the middle of England.";
  $("sky-forget").hidden = !place?.name;
  $("sky-phone").checked = usesPhone();
  drawSky();
}

/* The phone gives the place when the user chose that; if it cannot, the town does. */
async function loadSky() {
  skyAsked = Date.now();
  const mine = skyAsked;
  let sky = null;
  try {
    if (usesPhone()) {
      const spot = await phoneSpot().catch(() => null);
      if (spot) sky = await postJson("/api/sky/here", { lat: rough(spot.lat), lon: rough(spot.lon) });
    }
    sky ??= await fetchJson("/api/sky");
  } catch {
    return; // the last sky stays until the next try
  }
  if (mine === skyAsked && !trackerEl.hidden) showSky(sky);
}

function refreshSky() {
  if (!document.hidden && !trackerEl.hidden && Date.now() - skyAsked > SKY_MS) void loadSky();
}

async function findTowns(ev) {
  ev.preventDefault();
  const list = $("sky-towns");
  list.replaceChildren();
  try {
    const { towns } = await postJson("/api/sky/towns", { name: $("sky-town").value.trim() });
    if (!towns.length) $("sky-now").textContent = "No town has that name. Check the spelling.";
    list.append(...towns.map((town) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "secondary";
      button.textContent = [town.name, town.area].filter(Boolean).join(", ");
      button.addEventListener("click", () => chooseTown(town));
      return button;
    }));
    list.querySelector("button")?.focus();
  } catch {
    $("sky-now").textContent = "The search is not available now. Try again later.";
  }
}

async function chooseTown({ name, lat, lon }) {
  await changeSky(() => postJson("/api/sky/place", { name, lat, lon }, "PUT"));
}

/* A town takes the place of the location of the phone. */
async function changeSky(send) {
  try {
    const sky = await send();
    localStorage.removeItem("sky-phone");
    skyAsked = Date.now();
    $("sky-form").reset();
    $("sky-towns").replaceChildren();
    showSky(sky);
    $("sky-town").focus({ preventScroll: true });
  } catch {
    $("sky-now").textContent = "The change was not saved. Try again.";
  }
}

async function onPhoneChoice(ev) {
  if (!ev.target.checked) {
    localStorage.removeItem("sky-phone");
    return loadSky();
  }
  $("sky-now").textContent = "The phone looks for its location.";
  try {
    await phoneSpot();
  } catch {
    showSky(skyNow);
    $("sky-now").textContent = "The phone did not give its location. Permit it in the settings of the phone, or type a town.";
    return undefined;
  }
  localStorage.setItem("sky-phone", "1");
  return loadSky();
}

/* The colours and the sun of this moment. While the fox sleeps, it is night. */
function drawSky() {
  const real = skyAt(Date.now(), skyNow?.place ?? undefined);
  const sky = foxSleeps ? { ...NIGHT, sunX: real.sunX } : real; // the sun goes straight down
  const dark = `${(sky.dark * 100).toFixed(1)}%`;
  const weather = skyNow?.weather?.sky ?? "";
  const { grey, clear } = weatherLook(weather);
  const greys = { top: "grey-sky", low: "grey-sky", cloud: "grey-cloud" };
  const mix = (part) => {
    const color = `color-mix(in oklab, var(--sky-${sky.from}-${part}), var(--sky-${sky.to}-${part}) ${(sky.mix * 100).toFixed(1)}%)`;
    return grey && greys[part] ? `color-mix(in oklab, ${color}, color-mix(in oklab, var(--${greys[part]}-night) ${dark}, var(--${greys[part]}-day)) ${grey * 100}%)` : color;
  };
  for (const id of SCENES) {
    const scene = $(id);
    for (const part of ["top", "low", "cloud", "sun"]) scene.style.setProperty(`--sky-${part}`, mix(part));
    scene.style.setProperty("--dark", dark);
    scene.style.setProperty("--white", weather === "snow" ? "100%" : "0%");
    scene.style.setProperty("--night", sky.night.toFixed(3));
    scene.style.setProperty("--sun-x", sky.sunX.toFixed(3));
    scene.style.setProperty("--sun-h", sky.sunH.toFixed(3));
    scene.toggleAttribute("data-dark", sky.night > 0);
    scene.toggleAttribute("data-sun", sky.sunUp);
    scene.style.setProperty("--clear", clear);
    scene.style.setProperty("--drift", `${Math.max(5, 24 - (skyNow?.weather?.wind_kmh ?? 0) / 2)}s`);
    if ((scene.dataset.weather ?? "") === weather) continue;
    scene.dataset.weather = weather;
    changeWeather(scene.querySelector(".scene-weather"), weatherArt(weather, ...WEATHER_BOXES[id]));
  }
  mixIsland();
}

/* The old weather goes while the new weather comes. */
function changeWeather(box, art) {
  for (const old of box.children) {
    old.dataset.gone = "";
    setTimeout(() => old.remove(), reducedMotion() ? 0 : SKY_TURN_MS);
  }
  if (art) box.insertAdjacentHTML("beforeend", `<g class="weather-layer">${art}</g>`);
}

function drawNight() {
  const before = foxSleeps;
  const moment = (key) => Number(localStorage.getItem(key));
  foxSleeps = foxAsleep({ bedtime: foxBedtime(), sleptAt: moment("fox-slept-at"), wokeAt: moment("fox-woke-at"), now: Date.now() });
  drawSky();
  if (foxSleeps === before) return;
  for (const id of SCENES) $(id).toggleAttribute("data-asleep", foxSleeps);
  $("wake-fox").hidden = !foxSleeps;
  $("fox-bed").textContent = foxSleeps ? "Wake the fox" : "Put the fox to bed";
  drawPlantState();
}

function setFoxAsleep(asleep) {
  localStorage.setItem(asleep ? "fox-slept-at" : "fox-woke-at", Date.now());
  playSound(asleep ? "bed" : "wake");
  drawNight();
}

function onSceneTap(ev) {
  if (!ev.target.closest(".fox-walker")) return;
  if (foxSleeps) setFoxAsleep(false);
  else talkToFox();
}

/* A tap on the fox: log something in a sentence, or say how you are. Without the
 * model only the second works. */
function talkToFox() {
  if ($("place").open) $("place").close();
  const tells = !document.querySelector('[data-add="tell"]').hidden;
  openLog(tells ? "log-tell" : "log-coach");
  $(tells ? "tell-text" : "coach-text").focus();
}

/* From the sentence to the coach, with the words that are there. */
function tellFeeling() {
  const text = $("tell-text").value;
  cancelSpeech();
  stopTell();
  openLog("log-coach");
  $("coach-text").value = text;
  $("coach-text").focus();
}

/* ---- the fox tends the plants --------------------------------------------- */

const onToday = () => !trackerEl.hidden && !$("tab-today").hidden && !$("reward").open && !$("place").open;
const onIsland = () => !trackerEl.hidden && !$("tab-world").hidden && !$("reward").open && !$("place").open;

/* The edge of the soil of today's plant, for the bud on the left, in the middle and
 * on the right. The fox stands beside the soil, and its feet do not go through it. */
const BUD_FEET = [{ x: 150, y: 562, side: 1 }, { x: 250, y: 562, side: -1 }, { x: 250, y: 562, side: -1 }];
const PLANT_SOIL = { left: 113, right: 287, back: 530, front: 575 };
/* The foot of each tree and flower of the Today scene. */
const SCENE_PLANTS = [[57, 330], [344, 305], [365, 534], [155, 240], [57, 512], [315, 588], [98, 583], [270, 242]].map(([x, y]) => ({ x, y }));

const todayFox = createGardener($("garden-fox"), {
  middle: 200,
  speed: 75,
  scaleAt: (y) => 0.55 + ((y - 240) / 317) * 0.427, // smaller at the back
  around: PLANT_SOIL,
  // Behind today's plant when it goes to or comes from the back of the scene.
  onMove: (from, to) => {
    const behind = Math.min(from.y, to.y) < 545;
    if (behind) $("plant-root").before($("garden-fox"));
    else $("plant-buds").after($("garden-fox"));
  },
});

/* Each stage of the Island draws its own fox, and only one of them is visible. */
const islandFoxes = new Map();
function islandFox() {
  const stage = $("world-island").dataset.currentStage;
  if (!islandFoxes.has(stage)) {
    const el = $("world-island").querySelector(`[data-stage="${stage}"] .fox-walker`);
    const { a } = el.transform.baseVal.consolidate().matrix;
    islandFoxes.set(stage, createGardener(el, { middle: 120, speed: 28, scaleAt: () => a }));
  }
  return islandFoxes.get(stage);
}

/* The plants of the Great Days and the earned plants. The fox stands behind the
 * front row, so that it does not cover the flowers. */
function islandSpots() {
  const earned = [...document.querySelectorAll('#island-plants .island-plant[data-earned="true"]')].map((el) => ISLAND_PLANT_PLACEMENT[el.dataset.plantKey]);
  const spots = [...earned, ...gardenPlants.map(({ spot }) => GARDEN_SPOTS[spot]), [120, 112]];
  return spots.map(([x, y]) => ({ x, y: Math.min(y, 130) }));
}

/* The foot of each place, where the valley fox stands for reduced motion. */
const VALLEY_SPOTS = { lookout: [86, 186], garden: [134, 252], cabin: [268, 172], pond: [196, 230], harbour: [122, 270] };
const valleyFox = createGardener($("valley-fox"), { middle: 180, speed: 40, scaleAt: () => 0.5 });
const valleySpot = () => {
  const [x, y] = VALLEY_SPOTS[valleyLast ?? "garden"];
  return { x, y };
};

/* The island and the valley are on one long page. The fox works in the scene
 * that the user sees, and by turns if both are on the screen. */
let valleyPlay = null; // the last thing that the fox did in the valley
function islandJob() {
  const seen = (id) => {
    const { top, bottom } = $(id).getBoundingClientRect();
    return (top + bottom) / 2 > 0 && (top + bottom) / 2 < innerHeight;
  };
  const inValley = seen("valley") && (!seen("world-island") || Math.random() < 0.5);
  const moment = Math.random() < MOMENT_SHARE;
  if (!inValley) {
    const spots = islandSpots();
    return { fox: islandFox(), spots, moment: moment && nextMoment(plantTargets(), spots) };
  }
  if (moment) return { fox: valleyFox, spots: [valleySpot()], moment: nextMoment(valleyTargets(), Object.values(VALLEY_SPOTS).map(([x, y]) => ({ x, y }))) };
  const play = drawPlay(valleyPlaces, { last: valleyLast, before: valleyPlay });
  if (!play) return { fox: valleyFox, spots: [valleySpot()] }; // nothing is built: a garden task
  valleyPlay = play;
  const [x, y] = PLAY[play].at;
  return { fox: valleyFox, spots: [{ x, y }], task: play };
}

/* No water from a can when it rains or snows. */
const isWet = () => ["rain", "thunder", "snow"].includes(skyNow?.weather?.sky);
let taskRound = {};
function nextTask() {
  do taskRound = drawTask(taskRound);
  while (isWet() && ["water", "spray"].includes(taskRound.last));
  return taskRound.last;
}

/* ---- the moments of the fox (moments.js) ---- */

/* How often the fox does a moment, and not a task in the garden or the valley. */
const MOMENT_SHARE = 0.6;
let momentRound = {};

/* The things and the animal that the fox can visit, each with its foot and its
 * drawing: on the island the earned plants, in the valley the rest. */
function plantTargets() {
  return [...document.querySelectorAll('#island-plants .island-plant[data-earned="true"]')].map((el) => {
    const [x, y] = ISLAND_PLANT_PLACEMENT[el.dataset.plantKey];
    return { name: `plant:${el.dataset.plantKey}`, x, y: Math.min(y, 130), el };
  });
}

function valleyTargets() {
  const things = shopData.items.filter(({ in_use }) => in_use).flatMap(({ key }) => {
    const el = $("valley").querySelector(`[data-thing="${key}"]`);
    const art = el?.querySelector("use");
    if (!art) return []; // the fox wears it
    const [x, y, size] = ["x", "y", "width"].map((name) => Number(art.getAttribute(name)));
    return [{ name: `thing:${key}`, ...(THING_STANDS[key]?.valley ?? { x: x + size / 2, y: y + size }), el }];
  });
  if (!valleyVisitor) return things;
  const [x, y] = VISITOR_SPOTS[valleyVisitor.place];
  return [...things, { name: `animal:${valleyVisitor.key}`, x, y, el: $("valley-visitor") }];
}

function placeTargets() {
  const { things, visitor: [x, y] } = PLACE_SPOTS[placeKey];
  const used = shopData.items.filter(({ key, in_use }) => in_use && things[key]).map(({ key }) => {
    const [left, foot] = things[key];
    return { name: `thing:${key}`, ...(THING_STANDS[key]?.place ?? { x: left, y: foot }) };
  });
  return valleyVisitor?.place === placeKey ? [...used, { name: `animal:${valleyVisitor.key}`, x, y, el: $("place-visitor") }] : used;
}

/* One moment for the weather, the time and the `targets` of a scene: what the
 * fox does, where, and what moves with it. Null when nothing fits. */
function nextMoment(targets, spots) {
  const now = {
    weather: skyNow?.weather?.sky ?? "",
    wind: skyNow?.weather?.wind_kmh ?? 0,
    time: timeOf(skyAt(Date.now(), skyNow?.place ?? undefined)),
    targets: targets.map(({ name }) => name),
  };
  momentRound = drawMoment(now, momentRound);
  const task = momentRound.last;
  if (!task) return null;
  const target = targets.find(({ name }) => name === MOMENTS[task].target);
  return { task, spot: target ?? spots[Math.floor(Math.random() * spots.length)], el: target?.el };
}

/* The fox does a moment, and its plant, thing or animal moves with it. */
async function doMoment(fox, { task, spot, el }) {
  try {
    return await fox.tend(spot, task, false, () => el?.setAttribute("data-glad", ""));
  } finally {
    el?.removeAttribute("data-glad");
  }
}

let tending = false;

/* The fox tends today's plant once for each finished quest, then its bud opens.
 * On another page the buds wait until the user is back on Today. */
async function openFreshBuds() {
  if (tending) return;
  tending = true;
  try {
    while (freshBuds.size && onToday()) {
      const [id] = freshBuds;
      const spot = BUD_FEET[plantQuests.findIndex((q) => q.id === id)];
      if (spot && !reducedMotion() && !foxSleeps) {
        const task = nextTask();
        $("garden-say").textContent = TENDING[task].say;
        await todayFox.tend(spot, task, true);
        if (!onToday()) break;
      }
      freshBuds.delete(id);
      delete budOf(id)?.dataset.fresh;
      drawPlantState();
      if (freshBuds.size) await wait(900); // the bud opens before the fox goes on
    }
  } finally {
    tending = false;
  }
}

const todayJob = (spots) => ({ fox: todayFox, spots, moment: Math.random() < MOMENT_SHARE && nextMoment([], spots) });

/* Between the quests, the fox goes from plant to plant on the page that is open. */
async function roam() {
  for (;;) {
    await wait(4000 + Math.random() * 4000);
    if (document.hidden || reducedMotion() || tending || foxSleeps) continue;
    const island = onIsland();
    if (!island && (!onToday() || recipeJob?.state === "reading")) continue; // it stays with its book
    const card = ["recipe-job", "shared-meal", "day-offer"].some((id) => !$(id).hidden);
    const { fox, spots, task, moment } = island ? islandJob() : todayJob(SCENE_PLANTS.filter(({ y }) => !card || y > 500));
    if (moment) await doMoment(fox, moment);
    else await fox.tend(spots[Math.floor(Math.random() * spots.length)], task ?? nextTask());
  }
}

function renderPlant(quests) {
  plantQuests = quests;
  const focused = document.activeElement?.closest?.("#plant-buds .garden-tap")?.dataset.bud;
  $("plant-buds").replaceChildren(...quests.map((q, i) => buildBud(q, BUD_SPOTS[i])));
  drawPlantState();
  if (focused) budOf(focused)?.focus({ preventScroll: true });
  selectQuest(selectedQuestId);
}

/* Eight petals around 0,0 with a darker layer below, in the colour of the quest's domain. */
function petals(domain) {
  const ring = [...Array(8).keys()].map((i) => {
    const angle = (i * Math.PI) / 4;
    return `<circle cx="${(34 * Math.sin(angle)).toFixed(1)}" cy="${(-34 * Math.cos(angle)).toFixed(1)}" r="18"/>`;
  }).join("");
  return `<g class="bud-petals qi-${domain}"><g class="bud-petals-edge" transform="translate(0 5)">${ring}</g><g>${ring}</g></g>`;
}

const budOf = (id) => document.querySelector(`.garden-tap[data-bud="${id}"]`);

/* A bud holds the quest's domain badge. A finished quest is a flower with a gold
 * centre; the bud of a skipped quest stays closed and grey. */
function buildBud(quest, [x, y]) {
  const done = quest.status === "done";
  const bud = document.createElementNS(SVG_NS, "g");
  bud.setAttribute("class", "garden-tap");
  bud.setAttribute("transform", `translate(${x} ${y})`);
  bud.setAttribute("role", "button");
  bud.setAttribute("tabindex", "0");
  bud.setAttribute("aria-label", `${quest.title}, ${questStatusLabel(quest)}`);
  bud.dataset.bud = String(quest.id);
  bud.dataset.status = quest.status;
  if (freshBuds.has(quest.id)) bud.dataset.fresh = "";
  bud.innerHTML = `<path class="bud-leaf" d="M-46-6C-45 30-22 50 0 52C22 50 45 30 46-6C34 8 18 14 0 14C-18 14-34 8-46-6Z"/>${done ? petals(quest.domain) : ""}${iconForDomain(quest.domain)}`;
  const badge = bud.querySelector("svg");
  const size = done ? 68 : 84;
  for (const [name, value] of [["x", -size / 2], ["y", -size / 2], ["width", size], ["height", size]]) badge.setAttribute(name, String(value));
  if (done) {
    bud.insertAdjacentHTML("beforeend", '<g class="garden-tick"><circle cx="30" cy="-28" r="14"/><path d="m23.5 -28 4.5 5 8.5 -9.5"/></g>');
  }
  return bud;
}

/* Show the pop-up for one quest; null closes it. */
function selectQuest(questId) {
  selectedQuestId = questId;
  const card = $("quests-card");
  card.hidden = questId === null;
  if (questId === null) return;
  for (const row of card.querySelectorAll(".quest-row")) row.hidden = row.dataset.questId !== String(questId);
  placeQuestCard(card, budOf(questId).getBoundingClientRect());
}

/* Beside the plant on a wide screen, else above or below the bud. If the whole
 * card fits in neither space, it covers the bud, so that no button is cut off. */
function placeQuestCard(card, bud) {
  const gap = 10;
  const map = $("daily-plant").getBoundingClientRect();
  Object.assign(card.style, { left: "", width: "", top: "auto", bottom: "auto", maxHeight: `${map.height - 2 * gap}px` });
  const beside = $("plant-buds").getBoundingClientRect().right - map.left + 2 * gap;
  if (map.width - beside >= 300) {
    card.style.left = `${beside}px`;
    card.style.width = `${Math.min(map.width - beside - 16, 420)}px`;
    card.style.top = `${(map.height - card.offsetHeight) / 2}px`;
    return;
  }
  const height = card.offsetHeight + 2 * gap;
  const above = bud.top - map.top;
  const below = map.bottom - bud.bottom;
  const fits = Math.max(above, below) >= height;
  if (below > above) card.style[fits ? "top" : "bottom"] = `${fits ? map.height - below + gap : gap}px`;
  else card.style[fits ? "bottom" : "top"] = `${fits ? map.height - above + gap : gap}px`;
}

/* Today ends exactly at the bottom bar, so that the bar never covers the fox. */
function measureBars() {
  const bar = document.querySelector(".tabbar").getBoundingClientRect();
  if (!bar.height) return; // the login screen is open
  $("daily-plant").style.setProperty("--between-bars", `${bar.top - $("topbar").offsetHeight}px`);
}

/* A screen that is wider than the scene shows all of it, with more sea at the
 * sides. A narrower one fills the height and crops the sides. */
function fitGarden() {
  const { width, height } = $("daily-plant").getBoundingClientRect();
  if (!height) return; // another tab is open
  $("garden-map").setAttribute("preserveAspectRatio", `xMidYMax ${width / height > 400 / 620 ? "meet" : "slice"}`);
}

function onGardenTap(bud) {
  if (!bud) return selectQuest(null);
  if (bud.dataset.bud === "plant") {
    selectQuest(null);
    if (bud.dataset.state !== "bloom") {
      $("garden-say").textContent = "Open every bud, and I plant it on your island.";
      return;
    }
    // The plant in bloom shows the Great Day again: every quest counts as new.
    const reward = questReward(plantQuests.map((q) => ({ id: q.id, status: "open" })), plantQuests);
    void showReward(rewardScreen(reward, journeyData.records?.current_streak));
    return;
  }
  $("quests-error").hidden = true;
  selectQuest(Number(bud.dataset.bud));
  $("quests-card").querySelector(".quest-row:not([hidden]) button")?.focus({ preventScroll: true });
}

function closeQuest() {
  const bud = budOf(selectedQuestId);
  selectQuest(null);
  bud?.focus({ preventScroll: true });
}

/* The "+" sheet: each tile opens the steps for one kind of entry. */
function onAddTile(ev) {
  const tile = ev.target.closest(".add-tile");
  if (!tile) return;
  $("add-sheet").close();
  openLog(tile.dataset.target);
  if (tile.dataset.add === "tell") $("tell-text").focus();
}

function buildQuestActions(quest) {
  const actions = document.createElement("div");
  actions.className = "quest-actions";
  if (quest.key in QUEST_TARGETS) {
    const goto = document.createElement("button");
    goto.type = "button";
    goto.className = "quest-goto";
    goto.dataset.questKey = quest.key;
    goto.textContent = `Start: +${quest.xp_value} XP`;
    actions.append(goto);
  }
  for (const [action, label] of [
    ["complete", "Complete"],
    ["skip", "Skip"],
    ["replace", "Replace"],
  ]) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "quest-action";
    btn.dataset.action = action;
    btn.dataset.questId = String(quest.id);
    btn.textContent = label;
    actions.append(btn);
  }
  return actions;
}

/* Mutation flow: disable every quest action while a request is pending (no
 * duplicate submission), announce success or failure without ever removing
 * the card, and on success re-fetch quests + XP so the completed row
 * refreshes to done and the chip reflects the new total. A rejected second
 * replacement (409) leaves the rendered assignment unchanged and surfaces
 * the server detail in the accessible error region. */
/* The rows are drawn again after the change, so put the focus back on the
 * pressed level for keyboard users. */
async function setQuestLevel(btn) {
  if (btn.getAttribute("aria-pressed") === "true") return;
  await mutateQuest(btn.dataset.questId, "level", { level: btn.dataset.level });
  document.querySelector('#quests-list .quest-level[aria-pressed="true"]')?.focus({ preventScroll: true });
}

async function mutateQuest(questId, action, body) {
  const card = $("quests-card");
  const errorEl = $("quests-error");
  const controls = ".quest-action, .quest-level";
  for (const btn of card.querySelectorAll(controls)) btn.disabled = true;
  errorEl.hidden = true;
  try {
    const res = await fetchJson(`/api/quests/${questId}/${action}`, {
      method: "POST",
      ...(body && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    });
    // mutateQuest POST reports a level crossing; consumed by the next
    // successful XP read so a failed read cannot lose it.
    if (res.level_up) pendingLevelUp = { from: res.level_up.from, to: res.level_up.to };
    if ((action === "complete" || action === "skip") && selectedQuestId !== null) closeQuest();
    const r1 = await loadQuestsAndXp();
    await loadJourneyCards(r1.quests, r1.xp);
  } catch (err) {
    errorEl.textContent = `Could not ${action === "level" ? "change the level of the" : action} quest: ${err.message}`;
    errorEl.hidden = false;
  } finally {
    for (const btn of card.querySelectorAll(controls)) btn.disabled = false;
  }
}

/* ---- check-in (mood scale + habit quick-log) -----------------------------
 * The Today check-in card posts a mood (1-5, optional note) or a habit type
 * to the shipped endpoints, then refreshes quests + XP so an assigned
 * mood_checkin/habit_checkin flips to Auto-completed on the next read.
 * Mirrors the quest-action mutation pattern: disable controls while pending,
 * keep the user's selection/note on failure, clear only after success.
 * Habit chips render from the pinned HABIT_TYPES literal (drift-guard), with
 * human labels from WeightFormat.habitLabel; mood values are guarded
 * client-side by validateMood before any fetch (empty/0/6/non-integer). */

function renderHabitChips() {
  const row = $("habit-chips");
  row.innerHTML = "";
  for (const type of HABIT_TYPES) {
    const chip = buildPick(type, habitLabel(type));
    chip.className = "log-pick checkin-habit";
    chip.dataset.habitType = type;
    row.append(chip);
  }
}

function selectedMood() {
  const btn = document.querySelector('.checkin-mood[aria-pressed="true"]');
  return btn ? Number(btn.dataset.mood) : null;
}

function setMoodPending(pending) {
  for (const btn of document.querySelectorAll(".checkin-mood")) btn.disabled = pending;
  // Success clears the selection, so the submit button returns to disabled;
  // failure preserves it, so the button comes back enabled.
  $("mood-submit").disabled = pending || selectedMood() === null;
}

// In-flight guard for submitMood: the mood form's single text input allows
// Enter-key implicit submission in Chrome/Firefox even while the submit
// button is disabled, so a double-Enter would otherwise double-POST. The
// flag is set before the first await and cleared in finally.
let _moodPosting = false;

async function submitMood(ev) {
  ev.preventDefault();
  if (_moodPosting) return;
  const mood = selectedMood();
  const note = $("mood-note").value.trim();
  const errorEl = $("mood-error");
  errorEl.hidden = true;
  if (!validateMood(mood)) {
    errorEl.textContent = "Choose a mood from 1 to 5.";
    errorEl.hidden = false;
    return;
  }
  _moodPosting = true;
  setMoodPending(true);
  try {
    const payload = { mood };
    if (note) payload.note = note;
    await fetchJson("/api/mood", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    // Success: clear the selection and note, then refresh quests + XP + the
    // Journey cards so an assigned mood_checkin flips to Auto-completed
    // (source "detected") everywhere, not just on Today.
    for (const btn of document.querySelectorAll(".checkin-mood")) btn.setAttribute("aria-pressed", "false");
    $("mood-note").value = "";
    $("mood-submit").disabled = true;
    closeLog();
    toast("Mood logged.");
    playSound("save");
    const r1 = await loadQuestsAndXp();
    await loadJourneyCards(r1.quests, r1.xp);
  } catch (err) {
    errorEl.textContent = `Could not log mood: ${err.message}`;
    errorEl.hidden = false;
  } finally {
    setMoodPending(false);
    _moodPosting = false;
  }
}

async function logHabit(habitType) {
  if (!HABIT_TYPES.includes(habitType)) return;
  const chips = document.querySelectorAll(".checkin-habit");
  const errorEl = $("habit-error");
  errorEl.hidden = true;
  for (const chip of chips) chip.disabled = true;
  try {
    await fetchJson("/api/habits", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ habit_type: habitType }),
    });
    // Success: quick-log needs no form state; refresh quests + XP + Journey
    // cards so an assigned habit_checkin flips to Auto-completed everywhere.
    closeLog();
    toast("Habit logged.");
    playSound("save");
    const r1 = await loadQuestsAndXp();
    await loadJourneyCards(r1.quests, r1.xp);
  } catch (err) {
    errorEl.textContent = `Could not log habit: ${err.message}`;
    errorEl.hidden = false;
  } finally {
    for (const chip of chips) chip.disabled = false;
  }
}

function renderXpChip(xp) {
  const el = $("xp-chip-content");
  el.innerHTML = "";
  const title = document.createElement("div");
  title.className = "xp-chip-title";
  title.textContent = xp.title;
  const level = document.createElement("div");
  level.className = "xp-chip-level";
  level.textContent = `Level ${xp.level}`;
  const total = document.createElement("div");
  total.className = "xp-chip-total";
  total.textContent = `${xp.total_xp} XP`;
  el.append(title, level, total);
  // Progress toward the next level: xp_into_next of the level's span
  // (next_level_at - T(level)) — the threshold mirror keeps the denominator
  // exact, and the label names the absolute next_level_at target.
  const span = xp.next_level_at - thresholdForLevel(xp.level);
  const pct =
    span > 0 ? Math.min(100, Math.round((xp.xp_into_next / span) * 100)) : 100;
  const progress = document.createElement("div");
  progress.className = "xp-chip-progress";
  $("topbar-level").textContent = `Level ${xp.level}`;
  $("topbar-fill").style.width = `${pct}%`;
  $("topbar-xp").textContent = String(xp.total_xp);
  const track = document.createElement("div");
  track.className = "progress-track";
  const fill = document.createElement("div");
  fill.className = "progress-fill";
  fill.style.width = `${pct}%`;
  track.append(fill);
  const label = document.createElement("div");
  label.className = "progress-label";
  label.textContent = `${xp.xp_into_next} / ${span} XP to level ${xp.level + 1}`;
  progress.append(track, label);
  el.append(progress);
}

/* World island live render (r2-world-xp-island S3): derives the current
 * stage from the fetched /api/xp payload via the format.js worldStage mirror
 * and drives the static S2 island — #world-card data-stage, #world-island
 * data-current-stage + aria-label, the stage name, and the scoped progress
 * fill/label. Stage 1 labels the level span; stages 2-4 normalize progress
 * across the stage bands (0/700/2700/10450/23200); stage 5 is terminal.
 * Returns the rendered stage so the caller can evaluate stageChanged(). */
const WORLD_STAGE_NAMES = [
  "Sprout Isle",
  "Explorer Isle",
  "Adventurer Isle",
  "Champion Isle",
  "Legend Isle",
];
const WORLD_STAGE_STARTS = [700, 2700, 10450, 23200];

function renderWorld(xp) {
  const currentStage = worldStage(xp.total_xp);
  $("world-card").dataset.stage = String(currentStage);
  const island = $("world-island");
  island.dataset.currentStage = String(currentStage);
  island.setAttribute(
    "aria-label",
    `Your XP island, stage ${currentStage}, ${WORLD_STAGE_NAMES[currentStage - 1]}`
  );
  $("world-stage-name").textContent = WORLD_STAGE_NAMES[currentStage - 1];
  const fill = $("world-progress").querySelector(".progress-fill");
  const label = $("world-progress").querySelector(".progress-label");
  if (currentStage === 5) {
    label.textContent = "Island fully evolved";
    fill.style.width = "100%";
  } else if (currentStage === 1) {
    const span = xp.next_level_at - thresholdForLevel(xp.level);
    const pct =
      span > 0 ? Math.min(100, Math.round((xp.xp_into_next / span) * 100)) : 100;
    label.textContent = `${xp.xp_into_next} / ${span}`;
    fill.style.width = `${pct}%`;
  } else {
    const start = WORLD_STAGE_STARTS[currentStage - 2];
    const next = WORLD_STAGE_STARTS[currentStage - 1];
    const pct = Math.max(
      0,
      Math.min(100, Math.round(((xp.total_xp - start) / (next - start)) * 100))
    );
    label.textContent = `${xp.total_xp - start} / ${next - start}`;
    fill.style.width = `${pct}%`;
  }
  // Island plants (r2a-island-polish Unit 2): render the current stage's set
  // from the single prevCollectibleKeys cache (null => no earned => all
  // locked); renderCollectibles recolours it after a successful read.
  renderIslandPlants(currentStage, new Set(prevCollectibleKeys ?? []));
  return currentStage;
}

/* ---- island plants (r2a-island-polish Unit 2) ------------------------- */

/* Progressive ordered stage sets: each stage renders its own cumulative list,
 * and islandPlants() adds every earned plant of a later stage. Artwork <g> definitions with matching
 * data-plant-key live in #world-island <defs> (index.html). */
const ISLAND_PLANT_STAGES = [
  ["getting_started", "moving_forward", "checkpoint_10", "meal_7", "weekly_quests"],
  ["getting_started", "moving_forward", "checkpoint_10", "meal_7", "weekly_quests", "consistency", "checkpoint_25", "meal_30"],
  ["getting_started", "moving_forward", "checkpoint_10", "meal_7", "weekly_quests", "consistency", "checkpoint_25", "meal_30", "comeback", "explorer", "checkpoint_50", "weekly_good_days"],
  ["getting_started", "moving_forward", "checkpoint_10", "meal_7", "weekly_quests", "consistency", "checkpoint_25", "meal_30", "comeback", "explorer", "checkpoint_50", "weekly_good_days", "personal_best", "checkpoint_75"],
  ["getting_started", "moving_forward", "checkpoint_10", "meal_7", "weekly_quests", "consistency", "checkpoint_25", "meal_30", "comeback", "explorer", "checkpoint_50", "weekly_good_days", "personal_best", "checkpoint_75", "checkpoint_100", "meal_100"],
];

/* Stable placement: [x, y, scale, rotation] — each plant's local artwork
 * baseline (10, 28) is translated to the island coordinate (x, y) while the
 * scale and rotation apply around that baseline. Three depth bands keep the
 * island from reading as an inventory row: back accents at y102-112 (scale
 * .68-.85), slope plants at y116-126 (.8-1.0), and foreground focal forms at
 * y130-138 (.95-1.15), with uneven clusters and subtle rotations (-6..6).
 * Stage-1 anchors clear the fox (x78-106, y66-101) and central sprout
 * (x111-129, down to y112); later-stage plants may tuck behind the fox/tree
 * because the plant layer renders below the stage groups. */
const ISLAND_PLANT_PLACEMENT = {
  getting_started: [28, 112, 0.85, -3],
  moving_forward: [62, 131, 0.95, 4],
  consistency: [44, 107, 0.72, 5],
  comeback: [118, 103, 0.7, -2],
  explorer: [76, 123, 0.85, 3],
  personal_best: [184, 135, 1.1, 2],
  checkpoint_10: [90, 118, 1.0, 2],
  checkpoint_25: [196, 106, 0.74, -5],
  checkpoint_50: [150, 117, 0.9, 0],
  checkpoint_75: [146, 137, 1.05, -2],
  checkpoint_100: [37, 135, 1.05, 0],
  meal_7: [166, 133, 1.0, 0],
  meal_30: [128, 119, 0.88, 4],
  meal_100: [114, 138, 0.95, 0],
  weekly_quests: [210, 111, 0.8, 3],
  weekly_good_days: [100, 128, 0.85, -3],
};

let collectibleTitles = new Map();

/* A copy of the drawing of one collectible, in a 20x28 box with its foot at
 * (10, 28), or null when there is no drawing. */
function plantArt(key) {
  const def = $("island-plant-defs").querySelector(`[data-plant-key="${key}"]`);
  const art = def?.cloneNode(true) ?? null;
  art?.removeAttribute("data-plant-key");
  return art;
}

/* Render the plants of a stage and the earned plants into #island-plants.
 * Earned comes from the single prevCollectibleKeys cache; null/empty => all
 * locked. Each plant is a button that opens its row in the list. */
function renderIslandPlants(stage, earnedSet) {
  const layer = $("island-plants");
  const focused = document.activeElement?.closest?.(".island-plant")?.dataset.plantKey;
  layer.replaceChildren();
  const depth = (key) => ISLAND_PLANT_PLACEMENT[key][1]; // a plant in front covers the one behind it
  for (const key of [...islandPlants(ISLAND_PLANT_STAGES, stage, earnedSet)].sort((a, b) => depth(a) - depth(b))) {
    const art = plantArt(key);
    if (!art) continue;
    art.classList.add("plant-art");
    const earned = earnedSet.has(key);
    const plant = document.createElementNS("http://www.w3.org/2000/svg", "g");
    plant.classList.add("island-plant");
    plant.dataset.plantKey = key;
    plant.dataset.earned = String(earned);
    if (freshPlants.has(key)) plant.dataset.fresh = "";
    plant.setAttribute("role", "button");
    plant.setAttribute("tabindex", "0");
    plant.setAttribute("aria-label", `${collectibleTitles.get(key) ?? "Collectible"}, ${earned ? "earned" : "not earned yet"}`);
    const [x, y, scale, turn] = ISLAND_PLANT_PLACEMENT[key];
    // Scale and rotation apply around the foot of the drawing, (10, 28).
    plant.setAttribute("transform", `translate(${x}, ${y}) rotate(${turn}) scale(${scale}) translate(-10, -28)`);
    const hit = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    for (const [name, value] of Object.entries({ class: "plant-hit", x: -1, y: 0, width: 22, height: 30, rx: 5 })) hit.setAttribute(name, value);
    plant.append(hit, art);
    layer.append(plant);
  }
  if (focused) layer.querySelector(`[data-plant-key="${focused}"]`)?.focus({ preventScroll: true });
}

/* Open the list of collectibles at the plant that the user tapped. */
function onPlantTap(plant) {
  const row = plant && document.querySelector(`.collectible-row[data-key="${plant.dataset.plantKey}"]`);
  if (!row) return;
  switchTab("journey");
  openView("awards");
  for (const el of document.querySelectorAll(".collectible-row[data-marked]")) delete el.dataset.marked;
  row.dataset.marked = "";
  row.scrollIntoView({ block: "center" });
}

/* The plants of the last Great Days grow at the front of the island. The server
 * gives each one a fixed spot, so a new plant never moves the others. */
const GARDEN_SPOTS = [[48, 146], [72, 148], [96, 146], [120, 148], [144, 146], [168, 148], [192, 146]];
const GARDEN_BLOOMS = [[-6, -9], [0, -14], [6, -9]];

let gardenPlants = [];
let gardenDay = null; // the date of the plant whose quests are shown

function renderGarden(result) {
  gardenPlants = result.status === "fulfilled" ? result.value.plants : []; // the old ones can be from another account
  const focused = document.activeElement?.closest?.(".garden-plant")?.dataset.date;
  $("island-garden").innerHTML = gardenPlants.map(({ date, spot, quests }) => {
    const [x, y] = GARDEN_SPOTS[spot];
    const blooms = quests.slice(0, GARDEN_BLOOMS.length).map(({ domain }, i) => {
      const [bx, by] = GARDEN_BLOOMS[i];
      const flower = [[0, -2.2], [2.1, -0.7], [1.3, 1.8], [-1.3, 1.8], [-2.1, -0.7]].map(([dx, dy]) => `<circle cx="${bx + dx}" cy="${by + dy}" r="1.7"/>`).join("");
      return `<path class="garden-sprig" d="M0 0Q${bx * 0.2} ${by * 0.6} ${bx} ${by}"/><g class="bud-petals qi-${domain}">${flower}</g><circle class="garden-heart" cx="${bx}" cy="${by}" r="1.5"/>`;
    }).join("");
    return `<g class="garden-plant" data-date="${date}" role="button" tabindex="0" aria-label="Plant of ${formatDate(date)}" transform="translate(${x} ${y})"><rect class="garden-hit" x="-12" y="-24" width="24" height="27" rx="5"/>${blooms}</g>`;
  }).join("");
  const count = gardenPlants.length;
  $("garden-note").textContent = count
    ? `The flowers at the front are from your last ${count === 1 ? "Great Day" : `${count} Great Days`}. Tap one to see what you did.`
    : "Finish every quest of a day, and its plant grows here.";
  if (result.status !== "fulfilled") $("garden-note").textContent = "Could not load your daily plants.";
  showGardenDay(gardenDay);
  if (focused) document.querySelector(`.garden-plant[data-date="${focused}"]`)?.focus({ preventScroll: true });
}

/* List the finished quests of one plant below the island; null closes the list. */
function showGardenDay(date) {
  const plant = gardenPlants.find((p) => p.date === date);
  gardenDay = plant?.date ?? null;
  for (const el of document.querySelectorAll(".garden-plant")) el.setAttribute("aria-pressed", String(el.dataset.date === gardenDay));
  const box = $("garden-day");
  box.replaceChildren();
  if (!plant) return;
  const title = document.createElement("h3");
  title.textContent = `Great Day, ${formatDate(plant.date)}`;
  const list = document.createElement("ul");
  for (const quest of plant.quests) {
    const row = document.createElement("li");
    row.innerHTML = iconForDomain(quest.domain);
    row.append(quest.title);
    list.append(row);
  }
  box.append(title, list);
}

function onIslandTap(plant) {
  if (!plant) return;
  showGardenDay(plant.dataset.date === gardenDay ? null : plant.dataset.date);
  if (gardenDay) $("garden-day").scrollIntoView({ block: "nearest" }); // a short screen ends above the list
}

/* ---- the valley (R7) ---------------------------------------------------- */

let valleyPlaces = [];
let prevValley = null; // the places of the last successful read, for the celebration of a new level
let valleyLast = null; // the key of the place of the last finished quest
let valleyVisitor = null; // the animal of today
let prevAlbum = null; // the animals of the last successful read, for the message about a new one

/* The foot of the visitor at each place, away from the fox. */
const VISITOR_SPOTS = { lookout: [36, 180], garden: [28, 250], cabin: [340, 178], pond: [270, 234], harbour: [70, 286] };

function renderValley(result) {
  const failed = result.status !== "fulfilled";
  valleyPlaces = failed ? [] : result.value.places; // the old ones can be from another account
  for (const el of document.querySelectorAll(".valley-place")) {
    const place = valleyPlaces.find(({ key }) => key === el.dataset.place);
    el.dataset.level = String(place?.level ?? 0);
    if (place) el.setAttribute("aria-label", `${place.name}, level ${place.level}`);
  }
  if (!failed) {
    enqueueCelebrationEvents([...newValleyLevels(prevValley, valleyPlaces), ...newVisitors(prevAlbum, result.value.album)]);
    prevAlbum = result.value.album;
    prevValley = valleyPlaces;
    valleyLast = result.value.last;
    if (reducedMotion()) valleyFox.stand(valleySpot());
  }
  valleyVisitor = failed ? null : result.value.album.find(({ key }) => key === result.value.visitor) ?? null;
  renderVisitor();
  renderAlbum(failed ? [] : result.value.album);
  $("valley-note").textContent = failed ? "Could not load your valley." : valleyText(null, valleyVisitor);
  if (placeKey) drawOpenPlace();
}

function animalArt(key) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 32 32");
  svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = `<use href="#animal-${key}"/>`;
  return svg;
}

function renderVisitor() {
  const el = $("valley-visitor");
  el.toggleAttribute("hidden", !valleyVisitor);
  if (!valleyVisitor) return;
  const [x, y] = VISITOR_SPOTS[valleyVisitor.place];
  el.setAttribute("transform", `translate(${x - 14} ${y - 28})`);
  el.firstElementChild.setAttribute("href", `#animal-${valleyVisitor.key}`);
}

/* The album has all animals. One that did not come yet shows its shape and its place. */
function renderAlbum(album) {
  $("album").hidden = !album.length;
  $("album-list").replaceChildren(...album.map(({ key, name, place, seen_on }) => {
    const row = document.createElement("li");
    row.dataset.seen = String(Boolean(seen_on));
    const home = valleyPlaces.find((p) => p.key === place).name;
    row.append(animalArt(key), textEl("b", seen_on ? name : "Not seen yet"), textEl("small", seen_on ? formatDate(seen_on) : home));
    return row;
  }));
}

/* ---- one place of the valley on the full screen ---- */

let placeKey = null; // the place that is open
let placeRound = 0; // a new round ends the work of the fox in the round before it
const placeFox = createGardener($("place-fox"), { middle: 180, speed: 90, scaleAt: foxScale });
const PLACE_DOOR = { x: 318, y: 404 }; // the fox waits beside it

function openPlace(key) {
  if (!valleyPlaces.some((place) => place.key === key)) return; // the valley did not load
  placeKey = key;
  drawOpenPlace();
  mixIsland();
  if (!$("place").open) $("place").showModal();
  $("place").scrollTo(0, 0);
  $("place-title").focus({ preventScroll: true });
  void playInPlace();
}

/* Draw the open place from the newest data. */
function drawOpenPlace() {
  const at = valleyPlaces.findIndex(({ key }) => key === placeKey);
  if (at < 0) {
    $("place").close();
    return;
  }
  const place = valleyPlaces[at];
  $("place-title").textContent = place.name;
  $("place-text").textContent = valleyText(place, valleyVisitor);
  $("place-art").innerHTML = drawPlace(placeKey, place.level, shopData.items.filter(({ in_use }) => in_use).map(({ key }) => key));
  const visits = valleyVisitor?.place === placeKey;
  $("place-visitor").toggleAttribute("hidden", !visits);
  if (visits) {
    const [x, y] = PLACE_SPOTS[placeKey].visitor;
    $("place-visitor").setAttribute("transform", `translate(${x - 32} ${y - 60})`);
    $("place-visitor").firstElementChild.setAttribute("href", `#animal-${valleyVisitor.key}`);
  }
  for (const button of document.querySelectorAll("#place-nav button")) {
    const next = valleyPlaces.at((at + Number(button.dataset.step)) % valleyPlaces.length);
    button.textContent = next.name;
    button.dataset.place = next.key;
  }
}

/* The fox does the things of this place, one after the other, until the user
 * closes the place or opens another one. */
async function playInPlace() {
  placeRound += 1;
  const mine = placeRound;
  placeFox.stand(PLACE_DOOR);
  let play = null;
  while (!reducedMotion()) {
    await wait(1200);
    if (mine !== placeRound) return;
    if (document.hidden || foxSleeps) continue;
    const moment = Math.random() < MOMENT_SHARE && nextMoment(placeTargets(), [PLACE_DOOR]);
    if (moment) {
      await doMoment(placeFox, moment);
      if (mine !== placeRound) return;
      continue;
    }
    play = drawPlay(valleyPlaces.filter(({ key }) => key === placeKey), { before: play });
    if (!play) continue; // it waves before it does the only thing of level 1 again
    const [x, y] = PLACE_SPOTS[placeKey].play[play];
    await placeFox.tend({ x, y }, play);
    if (mine !== placeRound) return;
  }
}

function onPlaceClosed() {
  placeKey = null;
  mixIsland();
  placeRound += 1;
  placeFox.stand(PLACE_DOOR);
}

/* ---- the shop (R7) ------------------------------------------------------ */

let shopData = { open: false, acorns: 0, items: [] };
let shopAsked = null; // the key of the thing whose price the user tapped one time

/* Dress every fox below `el`: styles cannot select into a <use>, but properties inherit into it. */
function dressFox(el, items, wears) {
  for (const item of items) if (item.slot !== "valley") el.style.setProperty(`--wear-${item.key}`, wears(item) ? "inline" : "none");
}

function renderShop(data) {
  dressFox(document.documentElement, shopData.items, () => false); // things of the last account
  shopData = data;
  dressFox(document.documentElement, data.items, ({ in_use }) => in_use);
  for (const el of document.querySelectorAll(".valley-thing")) {
    el.toggleAttribute("hidden", !data.items.some(({ key, in_use }) => in_use && key === el.dataset.thing));
  }
  $("shop-card").hidden = !data.open;
  $("shop-acorns").lastElementChild.textContent = `${data.acorns} ${data.acorns === 1 ? "acorn" : "acorns"}`;
  const focused = $("shop-list").contains(document.activeElement) ? document.activeElement.dataset.item : null;
  $("shop-list").replaceChildren(...data.items.map(shopRow));
  if (focused) $("shop-list").querySelector(`[data-item="${focused}"]`)?.focus({ preventScroll: true });
}

function shopRow(item) {
  const row = document.createElement("li");
  const art = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const inValley = item.slot === "valley";
  art.setAttribute("viewBox", inValley ? "0 0 32 32" : "0 0 64 82");
  art.setAttribute("aria-hidden", "true");
  art.innerHTML = `<use href="#${inValley ? `thing-${item.key}` : "island-fox-full-symbol"}"/>`;
  dressFox(art, shopData.items, ({ key }) => key === item.key);
  const name = textEl("b", item.name);
  name.id = `shop-${item.key}`;
  const btn = textEl("button", shopAction(item, shopData.acorns, shopAsked === item.key), item.owned ? "secondary" : "");
  btn.type = "button";
  btn.id = `shop-${item.key}-button`;
  btn.dataset.item = item.key;
  btn.disabled = !item.owned && shopData.acorns < item.price;
  btn.setAttribute("aria-labelledby", `${name.id} ${btn.id}`);
  row.append(art, name, btn);
  return row;
}

/* The first tap on a price asks, and the second one buys: a purchase is for ever. */
async function onShopTap(btn) {
  const item = shopData.items.find(({ key }) => key === btn?.dataset.item);
  if (!item) return;
  if (!item.owned && shopAsked !== item.key) {
    shopAsked = item.key;
    renderShop(shopData);
    return;
  }
  shopAsked = null;
  $("shop-error").hidden = true;
  btn.disabled = true;
  try {
    renderShop(await fetchJson(`/api/shop/${item.key}`, item.owned
      ? { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ in_use: !item.in_use }) }
      : { method: "POST" }));
    if (!item.owned) toast(`${item.name}: it is yours`);
  } catch (err) {
    renderShop(shopData);
    $("shop-error").textContent = plainError(err);
    $("shop-error").hidden = false;
  }
}

$("shop-list").addEventListener("click", (event) => onShopTap(event.target.closest("button")));

/* ---- friends (R10) ------------------------------------------------------ */

/* The server decides what a friend shows; this only draws it. Names go in as
 * text, never as HTML, because another person chose them. */
let friendsData = { friends: [], cheers: {} };
let friendCode = ""; // the code that the user checked and can confirm

const plainError = (err) => err.message.replace(/^\d+: /, "");

function textEl(tag, text, className = "") {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = className;
  return el;
}

function showFriendError(text) {
  for (const id of ["friend-error", "friends-error", "pair-error"]) {
    $(id).textContent = text;
    $(id).hidden = !text;
  }
}

async function loadFriends() {
  try {
    renderFriends(await fetchJson("/api/friends"));
    showFriendError("");
  } catch (_) {
    showFriendError("Could not load your friends");
  }
}

function renderFriends(data) {
  friendsData = data;
  const inside = document.activeElement?.closest?.("#friends-list, #friend-choices, #pair-actions");
  const focused = inside ? document.activeElement.id : "";
  const open = [...document.querySelectorAll(".friend-cheers:not([hidden])")].map(({ id }) => id);
  $("friends-card").hidden = $("friend-choices-card").hidden = !data.friends.length;
  $("friends-list").replaceChildren(...data.friends.map(friendRow));
  $("friend-choices").replaceChildren(...data.friends.map(friendChoices));
  if ($("friend-garden").open) drawFriendGarden();
  for (const id of open) if ($(id)) showCheers($(id).previousElementSibling, true);
  if (focused) $(focused)?.focus({ preventScroll: true });
  else if (inside?.id === "pair-actions" && $("friend-garden").open) $("pair-title").focus({ preventScroll: true });
}

/* One friend on the Island page. */
function friendRow(friend) {
  const row = document.createElement("li");
  row.className = "friend";
  const about = document.createElement("div");
  about.append(textEl("h3", friend.username), ...friendLines(friend.progress).map((line) => textEl("p", line)));
  if (friend.plant) {
    const plant = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    plant.setAttribute("viewBox", "0 0 60 80");
    plant.setAttribute("class", "shared-plant");
    plant.setAttribute("aria-hidden", "true");
    plant.innerHTML = sharedPlantArt(friend.plant.stage);
    row.append(plant);
    about.append(textEl("p", sharedPlantText(friend.plant), "friend-plant"));
  }
  if (friend.cheer) about.append(textEl("p", `${friend.username} says: ${friend.cheer}`, "friend-cheer"));
  row.append(about);
  if (friend.plant) {
    const open = textEl("button", "Open the garden");
    open.type = "button";
    open.id = `garden-open-${friend.id}`;
    open.dataset.garden = friend.id;
    row.append(open);
  }
  if (friend.cheered) about.append(textEl("p", "You sent a cheer today.", "hint"));
  else row.append(...cheerButtons(friend, "cheer"));
  return row;
}

/* "Send a cheer" and the fixed list that it opens. `prefix` keeps the ids of
 * the list and of the garden apart. */
function cheerButtons(friend, prefix) {
  const toggle = textEl("button", "Send a cheer", "secondary");
  toggle.type = "button";
  toggle.id = `${prefix}-open-${friend.id}`;
  toggle.setAttribute("aria-expanded", "false");
  const list = document.createElement("div");
  list.className = "friend-cheers";
  list.id = `${prefix}-list-${friend.id}`;
  list.hidden = true;
  list.append(...Object.entries(friendsData.cheers).map(([key, text]) => {
    const button = textEl("button", text, "secondary");
    button.type = "button";
    button.dataset.cheer = key;
    button.dataset.friend = friend.id;
    return button;
  }));
  return [toggle, list];
}

/* ---- the garden of two friends ---- */

let gardenFriend = null; // the id of the friend whose garden is open

const GARDEN_BACK = '<rect class="pair-sky" width="400" height="320"/><path class="garden-cloud" d="M40 74a13 13 0 0 1 3-25 19 19 0 0 1 35-3 15 15 0 0 1 13 28Z"/><path class="garden-cloud" opacity="0.7" d="M318 60a10 10 0 0 1 2-20 15 15 0 0 1 28-2 11 11 0 0 1 9 22Z"/><path class="garden-ground-shade" d="M0 226Q200 180 400 226V320H0Z"/><path class="garden-ground" d="M0 238Q200 194 400 238V320H0Z"/>';

/* A friend's plant of today and the plants of their Great Days. All flowers have
 * one colour, because the colour of a quest can show weight, food or mood. */
function friendPlantArt({ quests_done: done, plants }) {
  const buds = BUD_SPOTS.map(([x, y], i) => `<g transform="translate(${x} ${y})"><path class="bud-leaf" d="M-46-6C-45 30-22 50 0 52C22 50 45 30 46-6C34 8 18 14 0 14C-18 14-34 8-46-6Z"/>${i < done ? `${petals("friend")}<circle class="garden-heart" r="20"/>` : '<path class="garden-petal" d="M0-34C24-12 24 12 0 26C-24 12-24-12 0-34Z"/>'}</g>`).join("");
  const days = [...Array(plants).keys()].map((i) => `<use href="#garden-flower" x="${200 + (i - (plants - 1) / 2) * 52 - 16}" y="264" width="32" height="48"/>`).join("");
  return `${GARDEN_BACK}<g transform="translate(56 -146) scale(0.72)"><ellipse class="garden-shadow" cx="200" cy="558" rx="70" ry="13"/><path class="plant-stem" d="M200 545C200 470 108 480 108 372M200 545V300M200 545C200 470 292 480 292 372"/><path class="garden-leaf" d="M196 506C162 510 136 496 126 470C162 464 190 480 196 506ZM204 506C238 510 264 496 274 470C238 464 210 480 204 506Z"/><path class="garden-trunk" d="M138 558Q150 526 200 526T262 558Q200 574 138 558Z"/>${buds}</g>${days}`;
}

function openFriendGarden(id) {
  gardenFriend = id;
  if (!drawFriendGarden()) return;
  $("friend-garden").showModal();
  $("friend-garden").scrollTo(0, 0);
  $("pair-title").focus({ preventScroll: true });
  void loadFriends(); // the friend can have finished a quest since the page was drawn
}

/* Draw the open garden from the newest list. A friend who paused or left has no
 * garden, so the screen closes. */
function drawFriendGarden() {
  const friend = friendsData.friends.find(({ id }) => id === gardenFriend);
  if (!friend?.plant || !friend.progress) {
    gardenFriend = null;
    $("friend-garden").close();
    return false;
  }
  const { quests_done: done, plants } = friend.progress;
  $("pair-title").textContent = `You and ${friend.username}`;
  $("pair-plant").innerHTML = `${GARDEN_BACK}<g transform="translate(98 22) scale(3.4)">${sharedPlantArt(friend.plant.stage)}</g>`;
  $("pair-plant-text").textContent = `${sharedPlantText(friend.plant)} ${sharedPlantNext(friend.plant)}`.trim();
  $("pair-friend-title").textContent = `The garden of ${friend.username}`;
  $("pair-friend").innerHTML = friendPlantArt(friend.progress);
  $("pair-friend-text").textContent = [
    done ? `${done} ${done === 1 ? "quest" : "quests"} finished today.` : "The buds of today open when a quest is finished.",
    plants ? `The ${plants === 1 ? "flower" : `${plants} flowers`} at the front ${plants === 1 ? "is from a Great Day" : "are from Great Days"}.` : "",
  ].join(" ").trim();
  $("pair-cheer").textContent = friend.cheer ? `${friend.username} says: ${friend.cheer}` : "";
  $("pair-actions").replaceChildren(...(friend.cheered ? [textEl("p", "You sent a cheer today.", "hint")] : cheerButtons(friend, "pair")));
  return true;
}

function showCheers(toggle, open) {
  toggle.setAttribute("aria-expanded", String(open));
  toggle.nextElementSibling.hidden = !open;
}

function onFriendTap(ev) {
  const button = ev.target.closest("button");
  if (!button) return;
  if (button.dataset.garden) {
    openFriendGarden(Number(button.dataset.garden));
    return;
  }
  if (!button.dataset.cheer) {
    showCheers(button, button.getAttribute("aria-expanded") !== "true");
    return;
  }
  for (const other of button.parentElement.children) other.disabled = true;
  void changeFriend(`/api/friends/${button.dataset.friend}/cheer`, { key: button.dataset.cheer }, "POST", "Cheer sent");
}

/* ---- a meal that two friends ate together ---- */

let sharedMeals = []; // the meals from friends that wait for an answer
let shareLoad = 0; // only the newest list counts
let openedShare = null; // the one that filled the meal step
const answeredShares = new Set(); // a list that was on its way must not bring these back

async function loadSharedMeals() {
  if (document.hidden || trackerEl.hidden) return;
  const account = recipeAccount;
  shareLoad += 1;
  const load = shareLoad;
  try {
    const { shares } = await fetchJson("/api/meal-shares");
    if (account === recipeAccount && load === shareLoad) showSharedMeals(shares);
  } catch (_) {} // the card comes with the next load
}

/* One card at a time; the next meal comes after the answer. */
function showSharedMeals(shares) {
  sharedMeals = shares.filter((share) => !answeredShares.has(share.id));
  const [share] = sharedMeals;
  const appears = $("shared-meal").hidden && share;
  $("shared-meal").hidden = !share;
  if (appears) bringFoxForward();
  $("shared-meal-text").textContent = share ? sharedMealText(share) : "";
}

/* The usual meal step, filled in. Nothing is stored before the user saves. */
function openSharedMeal() {
  const [share] = sharedMeals;
  if (!share || $("log-flow").open) return;
  openLog("log-meal");
  openedShare = share;
  $("meal-together").hidden = true;
  $("meal-name").value = share.name;
  $("meal-date").value = share.date;
  $("meal-time").value = share.time ?? "";
  showLogWhen("meal");
  $("shared-portions").hidden = false;
  $("shared-eaten").value = 1;
  fillSharedCalories();
}

function fillSharedCalories() {
  $("meal-calories").value = Math.round(openedShare.calories * Number($("shared-eaten").value)) || "";
}

function dropSharedMeal(id) {
  answeredShares.add(id);
  showSharedMeals(sharedMeals);
  void fetchJson(`/api/meal-shares/${id}`, { method: "DELETE", keepalive: true }).catch(() => {});
}

function resetMealShare() {
  openedShare = null;
  $("shared-portions").hidden = true;
  $("shared-eaten").value = "";
  const list = mealFriends(friendsData.friends);
  $("meal-together").hidden = !list.length;
  $("meal-share").checked = false;
  $("meal-share-pick").hidden = true;
  $("meal-share-with").replaceChildren(...list.map(({ id, username }) => new Option(username, id)));
}

/* Returns whether the friend gets the copy. */
async function sendMeal(mealId, friendId, portions = 1) {
  try {
    await postJson(`/api/friends/${friendId}/meal`, { meal_id: mealId, portions });
    toast("Meal sent");
    return true;
  } catch (err) {
    toast(`The meal is saved, but not sent: ${plainError(err)}`);
    return false;
  }
}

/* The user's own choices about one friend, on the Me page. */
function friendChoices({ id, username, mine }) {
  const box = document.createElement("fieldset");
  box.className = "unit-group friend-choice";
  box.append(textEl("legend", username));
  for (const [key, text] of [
    ["share_activity", "Show my exercise days and minutes of this week"],
    ["cheer_push", "Send me a notification for a cheer or a meal"],
    ["paused", "Pause: hide my progress and our plant, and stop shared meals"],
  ]) {
    const label = document.createElement("label");
    label.className = "radio-option";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.id = `friend-${id}-${key}`;
    input.checked = mine[key];
    input.dataset.friend = id;
    input.dataset.choice = key;
    label.append(input, ` ${text}`);
    box.append(label);
  }
  const remove = textEl("button", "Remove friend", "secondary");
  remove.type = "button";
  remove.dataset.friend = id;
  remove.dataset.name = username;
  box.append(remove);
  return box;
}

/* Every change answers with the new list. After an error the old list is drawn
 * again, so that a checkbox never shows a choice that is not stored. */
async function changeFriend(url, body, method, done) {
  try {
    renderFriends(await (body ? postJson(url, body, method) : fetchJson(url, { method })));
    showFriendError("");
    if (done) toast(done);
    // A pause or a removal takes meals away, also when the new list does not come.
    if (method !== "POST") showSharedMeals([]);
    void loadSharedMeals();
    return true;
  } catch (err) {
    renderFriends(friendsData);
    showFriendError(plainError(err));
    return false;
  }
}

function onFriendChoice(ev) {
  const { friend, choice } = ev.target.dataset;
  void changeFriend(`/api/friends/${friend}`, { [choice]: ev.target.checked }, "PUT");
}

function onFriendRemove(ev) {
  const button = ev.target.closest("button");
  if (!button || !window.confirm(`Remove ${button.dataset.name}? Your plants together and your cheers go too.`)) return;
  showFriendCode(""); // the server stops an open code too
  void changeFriend(`/api/friends/${button.dataset.friend}`, null, "DELETE", "Friend removed");
}

function showFriendCode(code) {
  $("friend-code").textContent = code && `${code.slice(0, 4)}-${code.slice(4)}`;
  $("friend-code-new").hidden = !code;
  $("friend-code-make").textContent = code ? "Make a new code" : "Make a friend code";
}

async function makeFriendCode() {
  try {
    showFriendCode((await fetchJson("/api/friends/code", { method: "POST" })).code);
    showFriendError("");
  } catch (err) {
    showFriendError(`Could not make a code: ${plainError(err)}`);
  }
}

async function copyFriendCode() {
  try {
    await navigator.clipboard.writeText($("friend-code").textContent);
    toast("Code copied");
  } catch (_) {
    toast("Copy does not work here. Select the code by hand.");
  }
}

async function stopFriendCode() {
  try {
    await fetchJson("/api/friends/code", { method: "DELETE" });
    showFriendCode("");
    showFriendError("");
  } catch (err) {
    showFriendError(`Could not stop the code: ${plainError(err)}`);
  }
}

/* Ask the user to confirm the person behind a code; null closes the question. */
function askFriend(username) {
  $("friend-confirm").hidden = !username;
  $("friend-form").hidden = Boolean(username);
  if (!username) return;
  $("friend-confirm-text").textContent = `This code is from ${username}. Do you want to connect? You can stop at any time.`;
  $("friend-confirm-text").focus();
}

async function checkFriendCode(ev) {
  ev.preventDefault();
  const button = ev.target.querySelector("button");
  const code = $("friend-code-in").value;
  button.disabled = true; // one check at a time, so the name always belongs to the code
  try {
    const { username } = await postJson("/api/friends/check", { code });
    friendCode = code;
    showFriendError("");
    askFriend(username);
  } catch (err) {
    showFriendError(plainError(err));
  } finally {
    button.disabled = false;
  }
}

async function connectFriend() {
  $("friend-connect").disabled = true;
  const added = await changeFriend("/api/friends", { code: friendCode }, "POST", "You are connected");
  $("friend-connect").disabled = false;
  askFriend(null);
  if (added) $("friend-form").reset();
}

/* Recolour plants for the stage renderWorld last drew (used after a successful
 * collectibles read; renderWorld drives the same helper during XP renders). */
function renderIslandPlantsForCurrentStage() {
  const island = $("world-island");
  const stage = Number(island?.dataset.currentStage) || 1;
  renderIslandPlants(stage, new Set(prevCollectibleKeys ?? []));
}

/* ---- settings ---------------------------------------------------------- */

function setRadio(name, value) {
  const el = document.querySelector(`input[name="${name}"][value="${value}"]`);
  if (el) el.checked = true;
}

function renderSettings(s, me) {
  $("account-email").value = me?.email ?? "";
  $("password-username").defaultValue = me?.username ?? "";
  $("target-weight").value = s.target_weight ?? "";
  $("height-cm").value = s.height_cm ?? "";
  $("tip-time").value = s.tip_time ?? "";
  $("reminder-time").value = s.reminder_time ?? "";
  $("reminder-weekday").value = s.reminder_weekday ?? 0;
  $("exercise-time").value = s.exercise_time ?? "";
  $("summary-push").checked = s.summary_push !== false;
  $("start-override").value = s.start_weight_override ?? "";
  // Per-user input units: each radio group opens in the saved preference
  // (kg / cm by default).
  setRadio("weight-unit", unitPref(s.weight_unit, "kg"));
  setRadio("height-unit", unitPref(s.height_unit, "cm"));
  setRadio("target-unit", unitPref(s.target_unit, "kg"));
  setRadio("weight-display", unitPref(s.weight_display, "lb"));
  // Appearance radio mirrors the same theme preference as the header toggle
  // (design §JS Theming Lifecycle): system/light/dark, default "system".
  setRadio("appearance", unitPref(s.theme, "system"));
  // Accent colour radio mirrors the server value (green = default).
  setRadio("accent", resolveAccent(s.accent));
  renderGoalsLifestyle(s);
  syncWeightUnitUi();
  syncHeightUnitUi();
  syncTargetUnitUi();
  renderGoalRangeHint();
}

/* Goals & lifestyle settings card (spec user-onboarding): prefill the Me
 * selects and check the persisted list values. The lists are free-form on
 * the backend, so a saved value outside the preset options is simply left
 * unchecked rather than dropped on the next save. */
function renderGoalsLifestyle(s) {
  $("primary-goal").value = s.primary_goal ?? "";
  $("activity-level").value = s.activity_level ?? "";
  const secondary = new Set(s.secondary_goals ?? []);
  for (const el of document.querySelectorAll('input[name="secondary-goals"]')) {
    el.checked = secondary.has(el.value);
  }
  const domains = new Set(s.health_domains ?? []);
  for (const el of document.querySelectorAll('input[name="health-domains"]')) {
    el.checked = domains.has(el.value);
  }
}

/* Healthy-range flag under the Goal & body form: reuses the summary's
 * healthy_min_kg/healthy_max_kg/target_status (weight-tracking spec keys) via
 * the same targetRangeHint helper the wizard uses. */
function renderGoalRangeHint() {
  const summary = chartData.weightSummary;
  const hint = targetRangeHint(
    summary?.target_kg ?? null,
    summary?.healthy_min_kg ?? null,
    summary?.healthy_max_kg ?? null,
    summary?.target_status ?? null
  );
  const el = $("goal-range-hint");
  if (!hint) {
    el.hidden = true;
    return;
  }
  el.textContent = hint.message;
  el.classList.toggle("target-out-of-range", hint.outOfRange);
  el.hidden = false;
}

const num = (id) => {
  const v = $(id).value.trim();
  return v === "" ? null : Number(v);
};
const time = (id) => {
  // Empty input disables the schedule (the "" sentinel); never null,
  // which would remove the override and restore the default instead.
  return $(id).value.trim();
};

async function saveAccount(ev) {
  ev.preventDefault();
  const email = $("account-email").value.trim();
  if (!email) return;
  try {
    await fetchJson("/api/auth/me", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email }),
    });
    toast("Email saved");
    await loadData();
  } catch (err) {
    toast(`Save failed: ${err.message}`);
  }
}

async function changePassword(ev) {
  ev.preventDefault();
  const form = ev.target;
  const password = $("password-new").value;
  const problem = validatePassword(password) ?? (password === $("password-confirm").value ? null : "Passwords do not match");
  if (problem) {
    toast(problem);
    return;
  }
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    await fetchJson("/api/auth/password", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current_password: $("password-current").value, new_password: password }),
    });
    form.reset();
    toast("Password changed");
  } catch (err) {
    toast(`Password not changed: ${err.message.replace(/^\d+: /, "")}`);
  } finally {
    button.disabled = false;
  }
}

async function deleteAccount(ev) {
  ev.preventDefault();
  if (!window.confirm("Delete your account and all your data? You cannot undo this.")) return;
  const button = ev.target.querySelector("button");
  button.disabled = true;
  try {
    await postJson("/api/auth/delete-account", { password: $("delete-password").value });
    localStorage.removeItem(recordsStorageKey);
    leaveAccount();
    toast("Your account is deleted");
  } catch (err) {
    toast(`Account not deleted: ${plainError(err)}`);
  } finally {
    button.disabled = false;
  }
}

async function saveGoal(ev) {
  ev.preventDefault();
  let heightCm;
  if (checkedRadio("height-unit") === "ft-in") {
    const ftRaw = $("height-ft").value.trim();
    const inRaw = $("height-in").value.trim();
    if (ftRaw === "" && inRaw === "") {
      heightCm = null; // height unset, same as an empty cm field
    } else if (ftRaw === "" || inRaw === "") {
      toast("Enter both feet and inches, or leave both empty to unset height");
      return;
    } else {
      const ft = Number(ftRaw);
      const inches = Number(inRaw);
      if (!(ft >= 0)) {
        toast("Feet must be 0 or more");
        return;
      }
      if (!(inches >= 0) || inches >= 12) {
        toast("Inches must be at least 0 and less than 12");
        return;
      }
      heightCm = ftInToCm(ft, inches);
    }
  } else {
    heightCm = num("height-cm");
  }
  let targetKg;
  if (checkedRadio("target-unit") === "st-lb") {
    const stoneRaw = $("target-stone").value.trim();
    const lbRaw = $("target-lb").value.trim();
    if (stoneRaw === "" || lbRaw === "") {
      toast("Enter both stone and pounds for the target");
      return;
    }
    const stone = Number(stoneRaw);
    const lb = Number(lbRaw);
    if (!Number.isInteger(stone) || stone < 0) {
      toast("Target stone must be a whole number, 0 or more");
      return;
    }
    if (!(lb >= 0) || lb >= 14) {
      toast("Target pounds must be at least 0 and less than 14");
      return;
    }
    if (stone === 0 && lb === 0) {
      toast("Target weight must be greater than 0");
      return;
    }
    targetKg = stoneLbToKg(stone, lb);
  } else {
    targetKg = num("target-weight");
  }
  try {
    await fetchJson("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        target_weight: targetKg,
        height_cm: heightCm,
        start_weight_override: num("start-override"),
      }),
    });
    toast("Goal saved");
    await loadData();
  } catch (err) {
    toast(`Save failed: ${err.message}`);
  }
}

async function saveGoalsLifestyle(ev) {
  ev.preventDefault();
  try {
    await fetchJson("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        primary_goal: $("primary-goal").value.trim() || null,
        secondary_goals: checkedValues("secondary-goals"),
        health_domains: checkedValues("health-domains"),
        activity_level: $("activity-level").value.trim() || null,
      }),
    });
    toast("Goals saved");
    await loadData();
  } catch (err) {
    toast(`Save failed: ${err.message}`);
  }
}

async function saveReminders(ev) {
  ev.preventDefault();
  try {
    await fetchJson("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tip_time: time("tip-time"),
        reminder_time: time("reminder-time"),
        reminder_weekday: Number($("reminder-weekday").value),
        exercise_time: time("exercise-time"),
        summary_push: $("summary-push").checked,
      }),
    });
    toast("Reminders saved");
    await loadData();
  } catch (err) {
    toast(`Save failed: ${err.message}`);
  }
}

/* ---- entries ----------------------------------------------------------- */

function todayLocal(d = new Date()) {
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${m}-${day}`;
}

function addEntry(ev) {
  ev.preventDefault();
  const date = $("entry-date").value || todayLocal();
  let weightKg;
  if (checkedRadio("weight-unit") === "st-lb") {
    const stoneRaw = $("entry-stone").value.trim();
    const lbRaw = $("entry-lb").value.trim();
    if (stoneRaw === "" || lbRaw === "") {
      showLogError("Enter both stone and pounds");
      return;
    }
    const stone = Number(stoneRaw);
    const lb = Number(lbRaw);
    if (!Number.isInteger(stone) || stone < 0) {
      showLogError("Stone must be a whole number, 0 or more");
      return;
    }
    if (!(lb >= 0) || lb >= 14) {
      showLogError("Pounds must be at least 0 and less than 14");
      return;
    }
    if (stone === 0 && lb === 0) {
      showLogError("Weight must be greater than 0");
      return;
    }
    weightKg = stoneLbToKg(stone, lb);
  } else {
    weightKg = Number($("entry-weight").value);
  }
  return saveLog(ev.target, "/api/weight", { date, weight_kg: weightKg, time: $("entry-time").value || null }, "Entry saved");
}

/* ---- push notifications ------------------------------------------------ */

function urlBase64ToUint8Array(base64) {
  const padding = "=".repeat((4 - (base64.length % 4)) % 4);
  const b64 = (base64 + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(b64);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

/* The user who turned notifications on in this browser. The app subscribes
 * again by itself only for this user, never for another one who logs in. */
const PUSH_USER_KEY = "push-user";

async function subscribePush(username) {
  const reg = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  const { public_key: publicKey } = await fetchJson("/api/push/vapid-public-key");
  const sub = await reg.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: urlBase64ToUint8Array(publicKey),
  });
  await fetchJson("/api/push/subscribe", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      endpoint: sub.endpoint,
      p256dh: btoa(String.fromCharCode(...new Uint8Array(sub.getKey("p256dh")))),
      auth: btoa(String.fromCharCode(...new Uint8Array(sub.getKey("auth")))),
    }),
  });
  localStorage.setItem(PUSH_USER_KEY, username);
}

async function enablePush() {
  try {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
      throw new Error("Push notifications are not supported in this browser");
    }
    const { username } = await fetchJson("/api/auth/me");
    await subscribePush(username);
    toast("Notifications enabled");
    setPushUi(true);
  } catch (err) {
    toast(`Could not enable notifications: ${err.message}`);
  }
}

async function disablePush() {
  try {
    localStorage.removeItem(PUSH_USER_KEY);
    const reg = await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.getSubscription();
    if (!sub) {
      setPushUi(false);
      toast("Notifications are already off");
      return;
    }
    await fetchJson("/api/push/unsubscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ endpoint: sub.endpoint }),
    });
    await sub.unsubscribe();
    toast("Notifications disabled");
    setPushUi(false);
  } catch (err) {
    toast(`Could not disable notifications: ${err.message}`);
  }
}

async function testPush() {
  try {
    const res = await fetchJson("/api/push/test", { method: "POST" });
    toast(`Test notification sent to ${res.sent} device${res.sent === 1 ? "" : "s"}`);
  } catch (err) {
    toast(`Test failed: ${err.message}`);
  }
}

function setPushUi(enabled) {
  $("enable-push").hidden = enabled;
  $("disable-push").hidden = !enabled;
  $("test-push").hidden = !enabled;
}

async function restorePushUi(username) {
  // On a fresh page load the buttons default to "not enabled"; check the
  // real subscription so an already-enabled device stays showing Disable/Test
  // instead of flipping back to Enable after every refresh.
  try {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
      setPushUi(false);
      return;
    }
    const reg = await navigator.serviceWorker.ready;
    let sub = await reg.pushManager.getSubscription();
    // A subscription from before PUSH_USER_KEY belongs to the current user.
    if (sub && !localStorage.getItem(PUSH_USER_KEY)) localStorage.setItem(PUSH_USER_KEY, username);
    // Subscriptions expire without a sign to the user, so renew on each load.
    if (Notification.permission === "granted" && localStorage.getItem(PUSH_USER_KEY) === username) {
      await subscribePush(username);
      sub = await reg.pushManager.getSubscription();
    }
    setPushUi(!!sub);
  } catch (_) {
    /* push stays optional; keep the Enable button */
    setPushUi(false);
  }
}

/* ---- init -------------------------------------------------------------- */

function checkedRadio(name) {
  return document.querySelector(`input[name="${name}"]:checked`)?.value || "";
}

function syncWeightUnitUi() {
  const stLb = checkedRadio("weight-unit") === "st-lb";
  $("entry-weight").hidden = stLb;
  $("entry-st-lb").hidden = !stLb;
  // Toggle required so the hidden field never blocks submit (a hidden
  // required input makes the browser refuse to submit the form with a
  // cryptic "invalid form control is not focusable" error).
  $("entry-weight").required = !stLb;
  $("entry-stone").required = stLb;
  $("entry-lb").required = stLb;
}

function syncHeightUnitUi() {
  const ftIn = checkedRadio("height-unit") === "ft-in";
  $("height-cm").hidden = ftIn;
  $("height-ft-in").hidden = !ftIn;
  // Toggle required so the hidden cm field never blocks submit (same
  // hidden-required pitfall as the weight unit).
  $("height-cm").required = !ftIn;
  $("height-ft").required = ftIn;
  $("height-in").required = ftIn;
}

function syncTargetUnitUi() {
  const stLb = checkedRadio("target-unit") === "st-lb";
  $("target-weight").hidden = stLb;
  $("target-st-lb").hidden = !stLb;
  $("target-weight").required = !stLb;
  $("target-stone").required = stLb;
  $("target-lb").required = stLb;
}

let _unitSaveTimer = null;

function currentWeightDisplay() {
  const checked = document.querySelector('input[name="weight-display"]:checked');
  return checked ? checked.value : displayUnit;
}

function refreshWeightLabels() {
  renderSummary(chartData.weightSummary);
  renderHistory(chartData.weightEntries);
  if (chartData.rewards) renderRewards(chartData.rewards);
  drawChart(chartData.weightEntries, chartData.weightSummary);
  renderTiles();
}

async function saveUnitPreference() {
  // Changing the weight/height unit anywhere is a preference change: persist
  // it immediately (debounced) so a reload keeps the chosen format. A failed
  // save is silent — the on-screen toggle already updated the UI.
  clearTimeout(_unitSaveTimer);
  _unitSaveTimer = setTimeout(async () => {
    try {
      await fetchJson("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          weight_unit: checkedRadio("weight-unit"),
          height_unit: checkedRadio("height-unit"),
          target_unit: checkedRadio("target-unit"),
          weight_display: currentWeightDisplay(),
        }),
      });
    } catch (_) {
      /* preference save is best-effort */
    }
  }, 300);
}

/* ---- theme preference (design §JS Theming Lifecycle) ------------------- */

let _themeSaveTimer = null;

function nextThemePref(pref) {
  // Header toggle cycles system -> light -> dark -> system (task 5.4). The
  // Settings radio sets the pref directly; both persist via the same PUT.
  if (pref === "system") return "light";
  if (pref === "light") return "dark";
  return "system";
}

async function saveThemePreference() {
  // Theme changes are preference changes: persist immediately (debounced) so
  // a reload keeps the choice; a failed save is silent — the DOM already
  // updated. Mirrors saveUnitPreference.
  clearTimeout(_themeSaveTimer);
  _themeSaveTimer = setTimeout(async () => {
    try {
      await fetchJson("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ theme: themePref, accent: accentPref }),
      });
    } catch (_) {
      /* preference save is best-effort */
    }
  }, 300);
}

function onThemeToggle() {
  themePref = nextThemePref(themePref);
  applyTheme(resolveTheme(themePref, systemPref()));
  saveThemePreference();
}

async function init() {
  authForm.addEventListener("submit", submitAuth);
  $("auth-toggle").addEventListener("click", () =>
    setAuthMode(authMode === "signup" ? "login" : "signup")
  );
  $("forgot-link").addEventListener("click", showForgotForm);
  $("forgot-back").addEventListener("click", showAuthForm);
  $("forgot-form").addEventListener("submit", submitForgot);
  $("reset-form").addEventListener("submit", submitReset);
  $("logout-btn").addEventListener("click", logout);
  $("add-btn").addEventListener("click", () => $("add-sheet").showModal());
  $("add-close").addEventListener("click", () => $("add-sheet").close());
  $("add-sheet").addEventListener("click", (ev) => {
    if (ev.target === ev.currentTarget) ev.currentTarget.close(); // the backdrop
    else onAddTile(ev);
  });
  $("theme-toggle").addEventListener("click", onThemeToggle);
  for (const btn of document.querySelectorAll(".tab-btn")) {
    btn.addEventListener("click", () => {
      switchTab(btn.dataset.tab);
      window.scrollTo(0, 0);
    });
  }
  for (const btn of document.querySelectorAll("[data-view]")) btn.addEventListener("click", () => openView(btn.dataset.view));
  for (const btn of document.querySelectorAll(".view-back")) {
    btn.addEventListener("click", () => {
      if (history.state?.view) history.back(); // popstate closes the view
      else leaveView();
    });
  }
  window.addEventListener("popstate", leaveView);
  $("entry-form").addEventListener("submit", addEntry);
  $("exercise-form").addEventListener("submit", addExercise);
  $("meal-form").addEventListener("submit", addMeal);
  for (const name of ["tell", "coach"]) $(`${name}-speak`).addEventListener("click", () => void speak(name));
  $("packet-pick").addEventListener("click", () => void scanPacket());
  $("packet-find").addEventListener("click", findTypedPacket);
  $("packet-code").addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter") return;
    ev.preventDefault(); // Enter would save the meal
    findTypedPacket();
  });
  $("packet-eaten").addEventListener("input", fillPacketCalories);
  document.addEventListener("visibilitychange", () => { if (document.hidden && scan) closePacketScan(); });
  $("recipe-pick").addEventListener("click", () => $("recipe-file").click());
  $("recipe-file").addEventListener("change", readRecipe);
  $("recipe-job-open").addEventListener("click", openRecipeJob);
  $("recipe-job-drop").addEventListener("click", dropRecipeJob);
  document.addEventListener("visibilitychange", checkRecipe);
  document.addEventListener("visibilitychange", loadSharedMeals);
  $("shared-meal-add").addEventListener("click", openSharedMeal);
  $("shared-meal-drop").addEventListener("click", () => dropSharedMeal(sharedMeals[0].id));
  $("shared-eaten").addEventListener("input", fillSharedCalories);
  $("meal-share").addEventListener("change", () => { $("meal-share-pick").hidden = !$("meal-share").checked; });
  $("plate-pick").addEventListener("click", () => showPlateAsk($("plate-ask").hidden));
  $("plate-choose").addEventListener("click", () => {
    if ($("plate-weight").reportValidity()) $("plate-file").click();
  });
  $("plate-file").addEventListener("change", readPlate);
  for (const id of ["recipe-makes", "recipe-eaten"]) $(id).addEventListener("input", fillRecipeCalories);
  $("meal-keep").addEventListener("change", () => { $("meal-name").required = $("meal-keep").checked; });
  $("account-form").addEventListener("submit", saveAccount);
  $("password-form").addEventListener("submit", changePassword);
  $("delete-form").addEventListener("submit", deleteAccount);
  $("friends-list").addEventListener("click", onFriendTap);
  $("pair-actions").addEventListener("click", onFriendTap);
  $("place-close").addEventListener("click", () => $("place").close());
  $("place").addEventListener("close", onPlaceClosed);
  $("place-nav").addEventListener("click", (ev) => openPlace(ev.target.closest("button")?.dataset.place));
  $("pair-close").addEventListener("click", () => $("friend-garden").close());
  $("friend-code-make").addEventListener("click", () => void makeFriendCode());
  $("friend-code-copy").addEventListener("click", () => void copyFriendCode());
  $("friend-code-stop").addEventListener("click", () => void stopFriendCode());
  $("friend-form").addEventListener("submit", checkFriendCode);
  $("friend-connect").addEventListener("click", () => void connectFriend());
  $("friend-cancel").addEventListener("click", () => askFriend(null));
  $("friend-choices").addEventListener("change", onFriendChoice);
  $("friend-choices").addEventListener("click", onFriendRemove);
  $("goal-form").addEventListener("submit", saveGoal);
  $("goals-lifestyle-settings-form").addEventListener("submit", saveGoalsLifestyle);
  $("reminders-form").addEventListener("submit", saveReminders);
  $("rest-today").addEventListener("click", () => {
    const resting = $("rest-today").dataset.resting === "true";
    void changeRestDay(resting ? "DELETE" : "POST", todayLocal());
  });
  $("quiet-today").addEventListener("click", () => void changeQuietDay());
  $("day-ease").addEventListener("click", () => void easeQuests());
  $("day-keep").addEventListener("click", keepQuests);
  $("rest-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    await changeRestDay("POST", $("rest-date").value);
    if ($("rest-error").hidden) $("rest-date").value = "";
  });
  $("rest-list").addEventListener("click", (ev) => {
    const btn = ev.target.closest(".rest-remove");
    if (btn) void changeRestDay("DELETE", btn.dataset.date);
  });
  $("import-create").addEventListener("click", () => {
    const replaces = !$("import-remove").hidden;
    if (replaces && !window.confirm("Replace the key? The phone stops sending until you give it the new key.")) return;
    void changeImportKey("POST");
  });
  $("import-remove").addEventListener("click", () => {
    if (window.confirm("Remove the key? The phone can then send no more data.")) void changeImportKey("DELETE");
  });
  $("log-close").addEventListener("click", () => {
    if (logStep > 0) showLogStep(logStep - 1);
    else $("log-flow").close();
  });
  $("log-flow").addEventListener("click", onLogClick);
  $("log-flow").addEventListener("close", onLogClosed);
  $("log-flow").addEventListener("cancel", (ev) => {
    if (tellSaving) ev.preventDefault();
  });
  $("tell-form").addEventListener("submit", readTell);
  $("coach-open").addEventListener("click", () => {
    openLog("log-coach");
    $("coach-text").focus();
  });
  $("coach-form").addEventListener("submit", askCoach);
  $("coach-yes").addEventListener("click", () => void acceptCoachOffer());
  $("coach-undo").addEventListener("click", () => void undoCoachQuietDay());
  $("coach-keep").addEventListener("click", closeLog);
  $("coach-wishes").addEventListener("click", (ev) => void onCoachWish(ev));
  for (const name of ["tell", "coach"]) {
    $(`${name}-text`).addEventListener("keydown", (ev) => {
      if (ev.key !== "Enter" || ev.isComposing) return;
      ev.preventDefault();
      $(`${name}-form`).requestSubmit();
    });
  }
  $("tell-feel").addEventListener("click", tellFeeling);
  $("tell-manual").addEventListener("click", () => {
    $("log-flow").close();
    $("add-sheet").showModal();
  });
  $("tell-check").addEventListener("submit", saveTell);
  $("tell-cards").addEventListener("click", onTellCards);
  $("tell-cards").addEventListener("input", onTellCards);
  // The browser can only show a field error when the field is visible.
  $("log-flow").addEventListener("invalid", (ev) => {
    const details = ev.target.closest("details");
    if (details) details.open = true;
  }, true);
  for (const kind of ["entry", "exercise", "meal"]) {
    for (const part of ["date", "time"]) $(`${kind}-${part}`).addEventListener("input", () => showLogWhen(kind));
  }
  $("garden-map").addEventListener("click", (ev) => onGardenTap(ev.target.closest(".garden-tap")));
  $("garden-map").addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter" && ev.key !== " ") return;
    ev.preventDefault();
    onGardenTap(ev.target.closest(".garden-tap"));
  });
  $("island-garden").addEventListener("click", (ev) => onIslandTap(ev.target.closest(".garden-plant")));
  $("island-garden").addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter" && ev.key !== " ") return;
    ev.preventDefault();
    onIslandTap(ev.target.closest(".garden-plant"));
  });
  $("island-plants").addEventListener("click", (ev) => onPlantTap(ev.target.closest(".island-plant")));
  $("island-plants").addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter" && ev.key !== " ") return;
    ev.preventDefault();
    onPlantTap(ev.target.closest(".island-plant"));
  });
  $("island-plants").addEventListener("animationend", (ev) => {
    const plant = ev.target.closest(".island-plant");
    freshPlants.delete(plant.dataset.plantKey);
    delete plant.dataset.fresh;
  });
  for (const id of SCENES) $(id).addEventListener("click", onSceneTap);
  $("wake-fox").addEventListener("click", () => {
    setFoxAsleep(false);
    $("plant-root").focus({ preventScroll: true }); // the button is gone
  });
  $("fox-bed").addEventListener("click", () => setFoxAsleep(!foxSleeps));
  $("fox-bedtime").value = foxBedtime();
  $("fox-bedtime").addEventListener("change", (ev) => {
    localStorage.setItem("fox-bedtime", ev.target.value);
    drawNight();
  });
  drawNight();
  const onMinute = () => {
    drawNight();
    refreshSky();
  };
  setInterval(onMinute, 60_000);
  document.addEventListener("visibilitychange", onMinute);
  renderSounds();
  document.addEventListener("pointerup", wakeSounds, true);
  document.addEventListener("keydown", wakeSounds, true);
  $("sound-effects").addEventListener("change", (ev) => chooseSounds(ev.target.checked));
  $("sound-island").addEventListener("change", (ev) => chooseIslandSounds(ev.target.checked));
  $("sound-volume").addEventListener("change", (ev) => {
    localStorage.setItem("sound-volume", ev.target.value);
    wakeSounds();
    playSound("quest");
  });
  $("sound-news-yes").addEventListener("click", () => {
    chooseSounds(true);
    chooseIslandSounds(true);
    $("fox-bed").focus({ preventScroll: true }); // the buttons are gone
  });
  $("sound-news-no").addEventListener("click", () => {
    chooseSounds(false);
    $("fox-bed").focus({ preventScroll: true });
  });
  $("sky-form").addEventListener("submit", findTowns);
  $("sky-phone").addEventListener("change", onPhoneChoice);
  $("sky-forget").addEventListener("click", () => changeSky(() => fetchJson("/api/sky/place", { method: "DELETE" })));
  $("valley").addEventListener("click", (ev) => openPlace(ev.target.closest(".valley-place")?.dataset.place));
  $("valley").addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter" && ev.key !== " ") return;
    ev.preventDefault();
    openPlace(ev.target.closest(".valley-place")?.dataset.place);
  });
  $("daily-plant").addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && selectedQuestId !== null) closeQuest();
  });
  new ResizeObserver(() => {
    fitGarden();
    selectQuest(selectedQuestId);
  }).observe($("daily-plant"));
  const bars = new ResizeObserver(measureBars);
  for (const bar of [$("topbar"), document.querySelector(".tabbar")]) bars.observe(bar);
  window.addEventListener("resize", measureBars);
  $("quests-list").addEventListener("click", (ev) => {
    const goto = ev.target.closest(".quest-goto");
    if (goto) {
      startQuest(goto.dataset.questKey);
      return;
    }
    const level = ev.target.closest(".quest-level");
    if (level) {
      void setQuestLevel(level);
      return;
    }
    const btn = ev.target.closest(".quest-action");
    if (!btn) return;
    mutateQuest(btn.dataset.questId, btn.dataset.action);
  });
  renderHabitChips();
  $("mood-form").addEventListener("submit", submitMood);
  $("mood-checkin").addEventListener("click", (ev) => {
    const btn = ev.target.closest(".checkin-mood");
    if (!btn || btn.disabled) return;
    for (const b of document.querySelectorAll(".checkin-mood")) {
      b.setAttribute("aria-pressed", b === btn ? "true" : "false");
    }
    $("mood-submit").disabled = false;
    $("mood-error").hidden = true;
    });
  $("habit-chips").addEventListener("click", (ev) => {
    const chip = ev.target.closest(".checkin-habit");
    if (!chip || chip.disabled) return;
    logHabit(chip.dataset.habitType);
  });
  $("enable-push").addEventListener("click", enablePush);
  $("disable-push").addEventListener("click", disablePush);
  $("test-push").addEventListener("click", testPush);
  renderExerciseTypes();
  for (const r of document.querySelectorAll('input[name="weight-unit"]')) {
    r.addEventListener("change", onWeightUnitChange);
  }
  for (const r of document.querySelectorAll('input[name="height-unit"]')) {
    r.addEventListener("change", () => {
      syncHeightUnitUi();
      saveUnitPreference();
    });
  }
  for (const r of document.querySelectorAll('input[name="target-unit"]')) {
    r.addEventListener("change", () => {
      syncTargetUnitUi();
      saveUnitPreference();
    });
  }
  for (const r of document.querySelectorAll('input[name="weight-display"]')) {
    r.addEventListener("change", () => {
      displayUnit = r.value;
      refreshWeightLabels();
      saveUnitPreference();
    });
  }
  for (const r of document.querySelectorAll('input[name="appearance"]')) {
    r.addEventListener("change", () => {
      themePref = r.value;
      applyTheme(resolveTheme(themePref, systemPref()));
      saveThemePreference();
    });
  }
  for (const r of document.querySelectorAll('input[name="accent"]')) {
    r.addEventListener("change", () => {
      accentPref = resolveAccent(r.value);
      applyAccent(accentPref);
      saveThemePreference();
    });
  }
  $("onboarding-form").addEventListener("submit", onWizardSubmit);
  for (const btn of document.querySelectorAll(".wizard-step [data-action]")) {
    btn.addEventListener("click", () => {
      if (btn.dataset.action === "next") wizardNext();
      else if (btn.dataset.action === "back") wizardBack();
      else if (btn.dataset.action === "finish") onWizardFinish();
    });
  }
  for (const r of document.querySelectorAll('input[name="ob-height-unit"]')) {
    r.addEventListener("change", () => {
      syncWizardHeightUnitUi();
      updateWizardRangeHint();
    });
  }
  for (const r of document.querySelectorAll('input[name="ob-weight-unit"]')) {
    r.addEventListener("change", syncWizardWeightUnitUi);
  }
  for (const r of document.querySelectorAll('input[name="ob-target-unit"]')) {
    r.addEventListener("change", () => {
      syncWizardTargetUnitUi();
      updateWizardRangeHint();
    });
  }
  for (const r of document.querySelectorAll('input[name="ob-target-mode"]')) {
    r.addEventListener("change", () => {
      syncWizardTargetModeUi();
      updateWizardRangeHint();
    });
  }
  for (const id of ["ob-target-weight", "ob-target-stone", "ob-target-lb", "ob-target-bmi"]) {
    $(id).addEventListener("input", updateWizardRangeHint);
  }
  syncWizardHeightUnitUi();
  syncWizardWeightUnitUi();
  syncWizardTargetUnitUi();
  syncWizardTargetModeUi();
  syncWeightUnitUi();
  syncHeightUnitUi();
  syncTargetUnitUi();

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      /* push stays optional */
    });
  }

  // A password-reset link (?reset=<token>) deep-links straight to the reset
  // form; strip the token from the URL so it is not left in the address bar.
  const params = new URLSearchParams(location.search);
  const reset = params.get("reset");
  if (reset) {
    resetToken = reset;
    history.replaceState(null, "", location.pathname);
  }

  let authenticated = false;
  let me = null;
  try {
    me = await fetchJson("/api/auth/me");
    authenticated = true;
  } catch (_) {
    /* 401 (or a network error) leaves the gate visible. No scary toast on a
       fresh visit — the auth form surfaces errors when the user submits. */
  }
  if (authenticated) {
    if (enterApp(me)) {
      try {
        await loadData();
      } catch (err) {
        toast(`Could not load data: ${err.message}`);
      }
      await restorePushUi(me.username);
    }
    // else: needs_onboarding — the wizard is showing and tracker data stays
    // hidden until the user completes it (submitOnboarding handles the rest).
  } else if (resetToken) {
    showResetForm();
  }
}

init();
void roam();

/* An installed app can stay open for days, so after an update a phone would keep
 * the old page. Coming back to the app loads the new one, but never while the
 * user is in the middle of something. */
const pageVersion = new URL(document.querySelector('script[src*="/app.js"]').src).searchParams.get("v");

async function refreshOldPage() {
  if (document.hidden || !pageVersion) return;
  try {
    const res = await fetch("/version", { cache: "no-store" });
    if (!res.ok || (await res.text()) === pageVersion) return;
  } catch {
    return; // no connection: try again next time
  }
  const inUse = trackerEl.hidden || document.querySelector("dialog[open]") || document.activeElement?.matches("input, textarea, select");
  if (!inUse) location.reload();
}
document.addEventListener("visibilitychange", refreshOldPage);
