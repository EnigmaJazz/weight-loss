/* The sounds of the app. Most are made from notes and noise; some are recordings
 * in static/sounds (SOURCES.md there has where each one is from). EFFECTS and
 * CALLS play one time; LAYERS are the background of the island. One row adds a
 * sound. app.js decides when a sound plays. */
(() => {
  "use strict";

  /* A note: f (Hz, and `to` where it goes), at and len (seconds), level (0 to 1).
   * rise and fall: how long it takes to come and go. wave: the shape of the tone,
   * or "white" or "brown" for noise around f. through: [Hz, q] of a filter.
   * shake: [times a second, Hz]. beat: how often a second it gets quiet. */
  const note = (f, at, len, level, more = {}) => ({ f, at, len, level, ...more });
  const again = (times, every, make) => Array.from({ length: times }, (_, i) => make(i * every, i)).flat();

  /* ---- the instruments ---------------------------------------------------- */

  const TONES = {
    wood: (f, at, len, level) => [note(f, at, len, level, { rise: 0.004 }), note(f * 3.98, at, len * 0.22, level * 0.22), note(f * 9.1, at, 0.04, level * 0.06)],
    glass: (f, at, len, level) => [note(f * 2, at, len * 1.9, level * 0.5), note(f * 5.4, at, len * 0.7, level * 0.09), note(f * 2.006, at, len * 1.9, level * 0.25)],
    harp: (f, at, len, level) => [note(f, at, len * 1.5, level * 0.75, { wave: "triangle", rise: 0.006 }), note(f * 2, at, len * 0.8, level * 0.2), note(f * 3, at, len * 0.4, level * 0.08)],
  };
  const C = 523.25;
  const step = (half) => C * 2 ** (half / 12);

  /* [half steps from C, when, how long, how loud] */
  const EFFECTS = {
    quest: [[0, 0, 0.5, 0.5], [7, 0.13, 0.8, 0.5]],
    save: [[-5, 0, 0.22, 0.28]],
    plant: [[0, 0, 0.5, 0.42], [4, 0.12, 0.5, 0.42], [7, 0.24, 0.5, 0.42], [12, 0.36, 1, 0.5], [7, 0.58, 0.4, 0.25], [12, 0.7, 1.3, 0.42]],
    level: [[-5, 0, 0.5, 0.42], [0, 0.15, 0.5, 0.42], [4, 0.3, 0.5, 0.42], [7, 0.45, 1.4, 0.36], [0, 0.45, 1.4, 0.2], [4, 0.45, 1.4, 0.2]],
    bed: [[4, 0, 0.9, 0.34], [2, 0.35, 0.9, 0.3], [0, 0.7, 0.9, 0.27], [-5, 1.1, 1.8, 0.25]],
    wake: [[-5, 0, 0.5, 0.3], [0, 0.2, 0.5, 0.34], [2, 0.4, 0.5, 0.36], [4, 0.6, 1.2, 0.4]],
  };

  /* ---- the animals -------------------------------------------------------- */

  const puff = (f, at, len, level, more) => note(f, at, len, level, { wave: "white", ...more });
  const reed = (f, at, len, level, more) => note(f, at, len, level, { wave: "sawtooth", rise: 0.03, fall: 0.08, ...more });
  const CALLS = {
    hare: again(3, 0.19, (at) => note(330, at, 0.14, 0.8, { to: 150 })),
    kestrel: again(6, 0.15, (at, i) => note(2500 + i * 30, at, 0.1, 0.22, { to: 3000, wave: "triangle", rise: 0.02, fall: 0.04 })),
    robin: [[3400, 4300], [4700, 3900], [3900, 5200], [5200, 4600], [4300, 3300], [3600, 3900], [5000, 4100]].map(([f, to], i) => note(f, i * 0.11 + (i > 3 ? 0.12 : 0), 0.1, 0.2, { to, rise: 0.02, fall: 0.05 })),
    hedgehog: again(5, 0.17, (at, i) => puff(i % 2 ? 1100 : 800, at, 0.11, 0.55, { q: 2.5, rise: 0.03 })),
    squirrel: again(4, 0.17, (at) => [puff(2200, at, 0.05, 0.5, { q: 2 }), note(1100, at, 0.07, 0.25, { to: 650, wave: "triangle" })]),
    owl: [note(410, 0, 0.7, 0.5, { to: 385, rise: 0.08, fall: 0.25 }), note(395, 1.3, 0.14, 0.35, { rise: 0.04 }), note(400, 1.55, 1.1, 0.5, { to: 380, rise: 0.1, fall: 0.4, shake: [7, 12] })],
    frog: [0, 0.5].flatMap((at) => [reed(170, at, 0.14, 0.6, { to: 210, through: [800, 2], beat: 38 }), reed(230, at + 0.16, 0.18, 0.6, { to: 330, through: [1200, 2], beat: 44 })]),
    duck: again(3, 0.27, (at, i) => reed(330 - i * 15, at, 0.18, 0.6 - i * 0.12, { to: 230, through: [1250, 3] })),
    puffin: [reed(105, 0, 0.75, 0.8, { to: 135, through: [480, 1.5], beat: 17, rise: 0.12 }), reed(130, 0.8, 0.55, 0.7, { to: 88, through: [420, 1.5], beat: 14, fall: 0.25 })],
    seal: again(3, 0.42, (at, i) => reed(280 - i * 12, at, 0.27, 0.6, { to: 205, through: [680, 1.8], beat: 31 })),
    deer: [note(560, 0, 0.45, 0.3, { to: 470, wave: "triangle", rise: 0.06, fall: 0.2, shake: [9, 14] })],
    butterfly: again(2, 0.5, (at) => puff(620, at, 0.4, 0.4, { q: 1.5, beat: 15, rise: 0.1, fall: 0.2 })),
    badger: again(4, 0.21, (at, i) => reed(92 + (i % 2) * 14, at, 0.15, 0.9, { to: 76, through: [480, 1.5], beat: 27 })),
    otter: again(4, 0.19, (at, i) => note(1500 + (i % 2) * 300, at, 0.13, 0.24, { to: 2300, wave: "triangle", rise: 0.03, fall: 0.05 })),
    crab: [0, 0.09, 0.3, 0.39, 0.48].map((at) => puff(2700, at, 0.035, 0.9, { q: 5 })),
    sheep: [reed(345, 0, 0.95, 0.5, { to: 300, through: [950, 1.6], beat: 8, rise: 0.07, fall: 0.3, shake: [8, 9] })],
    snail: [note(290, 0, 0.6, 0.35, { to: 520, rise: 0.15, fall: 0.3 }), note(520, 0.65, 0.5, 0.25, { to: 400, rise: 0.1, fall: 0.3 })],
    bat: again(7, 0.08, (at) => note(6200, at, 0.045, 0.16, { to: 3900 })),
    swan: [reed(370, 0, 0.3, 0.45, { to: 430, through: [820, 2] }), reed(430, 0.4, 0.5, 0.45, { to: 350, through: [820, 2], fall: 0.25 })],
    octopus: [0, 0.14, 0.24, 0.45, 0.56].map((at, i) => note(280 + i * 60, at, 0.1, 0.45, { to: 720 + i * 90, rise: 0.02 })),
  };

  /* The animals with a recording: static/sounds/call-<animal>.mp3. Their notes play
   * only when the file does not load. */
  const RECORDED = ["robin", "owl", "duck", "frog", "hedgehog", "seal", "deer", "sheep", "bat", "swan"];

  /* All sounds are about equally loud, also on the small speaker of a phone. */
  const LOUD = { hedgehog: 4, squirrel: 2.2, owl: 0.45, frog: 2.5, duck: 2.2, puffin: 1.3, seal: 1.7, butterfly: 3.5, badger: 1.4, crab: 3.5, sheep: 1.7, snail: 0.5, bat: 1.6, swan: 1.5, robin: 0.8, kestrel: 0.8, crickets: 2.5, wind: 0.5, snow: 0.55, pond: 2.2, garden: 1.7, lookout: 1.6 };

  /* ---- the background ------------------------------------------------------ */

  /* file: a recording that goes round, and the seconds of one round. Its last half
   * second is the start again, so no silence of the file format is in the loop.
   * bed: noise that always plays; sway: [seconds of one wave, how much it goes up
   * and down (0 to 1), how far the filter moves (Hz)]. now: some notes and the
   * seconds until the next ones; r(a, b) gives a number between a and b. */
  const CHIMES = [0, 2, 4, 7, 9, 12, 14];
  const LAYERS = {
    birds: { file: "birds", seconds: 26 },
    crickets: { far: 0.3, now: (r) => ({ notes: again(Math.round(r(2, 4)), 0.5, (at) => again(3, 0.042, (t) => note(4300 + r(-40, 40), at + t, 0.032, 0.07, { rise: 0.008 }))), wait: r(1.4, 2.4) }) },
    wind: { bed: [{ noise: "brown", type: "bandpass", f: 380, q: 0.9, level: 1.1, sway: [9, 0.6, 160] }, { noise: "white", type: "bandpass", f: 900, q: 1.4, level: 0.045, sway: [6.3, 0.8, 320] }] },
    rain: { file: "rain", seconds: 36 },
    thunder: { far: 0.6, now: (r) => ({ notes: [note(230, 0, 5, 0.9, { wave: "brown", type: "lowpass", rise: 0.5, fall: 3.8, beat: 2.3 }), note(130, 1.1, 4, 0.9, { wave: "brown", type: "lowpass", rise: 0.8, fall: 3 })], wait: r(14, 28) }) },
    snow: { bed: [{ noise: "brown", type: "bandpass", f: 260, q: 0.7, level: 0.6, sway: [12, 0.6, 70] }] },
    fog: { far: 0.8, now: (r) => ({ notes: [note(196, 0, 2.6, 0.2, { to: 188, wave: "triangle", rise: 0.5, fall: 1.1 }), note(294, 0, 2.6, 0.08, { to: 282, rise: 0.5, fall: 1.1 })], wait: r(13, 20) }) },
    harbour: { file: "waves", seconds: 36 },
    pond: { bed: [{ noise: "white", type: "bandpass", f: 1500, q: 0.8, level: 0.03, sway: [5, 0.3, 200] }], now: (r) => { const f = r(380, 1100); return { notes: [note(f, 0, r(0.04, 0.11), r(0.04, 0.13), { to: f * r(1.3, 1.9), rise: 0.01 })], wait: r(0.05, 0.28) }; } },
    garden: { now: (r) => ({ notes: [note(r(175, 215), 0, r(2.5, 4), 0.14, { to: r(185, 230), wave: "sawtooth", through: [700, 0.7], rise: 1.1, fall: 1.2, shake: [5, 7] })], wait: r(4, 8) }) },
    cabin: { file: "fire", seconds: 25 },
    lookout: { far: 0.5, now: (r) => ({ notes: again(Math.round(r(1, 4)), r(0.18, 0.5), (at) => TONES.glass(step(CHIMES[Math.floor(r(0, CHIMES.length))]), at, 1.5, r(0.07, 0.15))), wait: r(3, 7) }) },
  };

  const WET = ["rain", "thunder"];

  /** The layers of this moment, each with its level. `place` is the open
   * place, or null for the whole island. */
  function layersNow({ night, weather, windy, place }) {
    const wet = WET.includes(weather);
    const snow = weather === "snow";
    const layers = {};
    if (!wet && !snow) layers[night ? "crickets" : "birds"] = 1;
    if (wet) layers.rain = 1;
    if (weather === "thunder" || snow || weather === "fog") layers[weather] = 1;
    if (windy && !snow) layers.wind = 1;
    if (!place) layers.harbour = 0.5; // the sea is far away
    else if (place !== "garden" || !(wet || snow || night)) layers[place] = 1; // the bees stay at home
    return layers;
  }

  /* ---- how a sound is made ------------------------------------------------- */

  const SILENT = 0.0001;
  const LOOP_FROM = 0.25;
  const between = (a, b) => a + Math.random() * (b - a);

  function noiseBuffer(ctx, seconds, kind) {
    const buffer = ctx.createBuffer(1, Math.round(seconds * ctx.sampleRate), ctx.sampleRate);
    const data = buffer.getChannelData(0);
    let last = 0;
    for (let i = 0; i < data.length; i += 1) {
      const white = Math.random() * 2 - 1;
      last = (last + 0.02 * white) / 1.02;
      data[i] = kind === "brown" ? last * 3.5 : white;
    }
    const seam = Math.round(0.05 * ctx.sampleRate); // the end goes into the start, so a loop has no click
    for (let i = 0; i < seam; i += 1) data[data.length - seam + i] = (data[data.length - seam + i] * (seam - i) + data[i] * i) / seam;
    return buffer;
  }

  /** What makes sound in an audio context. `out` is where all of it goes. */
  function createSounds(ctx, out = ctx.destination) {
    const master = ctx.createDynamicsCompressor(); // many sounds together are never too loud
    master.threshold.value = -14;
    master.connect(out);
    const noise = { white: noiseBuffer(ctx, 3, "white"), brown: noiseBuffer(ctx, 5, "brown") };
    /* A valley around the sound: an echo that gets quiet. */
    const echo = ctx.createConvolver();
    const hall = ctx.createBuffer(2, Math.round(1.8 * ctx.sampleRate), ctx.sampleRate);
    for (const side of [0, 1]) {
      const data = hall.getChannelData(side);
      for (let i = 0; i < data.length; i += 1) data[i] = (Math.random() * 2 - 1) * (1 - i / data.length) ** 3.5;
    }
    echo.buffer = hall;
    echo.connect(master);

    const gain = (value, to) => {
      const node = ctx.createGain();
      node.gain.value = value;
      node.connect(to);
      return node;
    };
    const filter = (type, f, q, to) => {
      const node = ctx.createBiquadFilter();
      Object.assign(node, { type });
      node.frequency.value = f;
      node.Q.value = q;
      node.connect(to);
      return node;
    };
    const wobble = (rate, depth, param, from, until) => {
      const lfo = ctx.createOscillator();
      lfo.frequency.value = rate;
      lfo.connect(gain(depth, param));
      lfo.start(from);
      if (until) lfo.stop(until);
      return lfo;
    };
    const files = new Map();
    const load = (file) => {
      const url = `/static/sounds/${file}.mp3`;
      if (!files.has(url)) {
        files.set(url, fetch(url).then((res) => (res.ok ? res.arrayBuffer() : Promise.reject(new Error(`${url}: ${res.status}`)))).then((data) => ctx.decodeAudioData(data)));
        files.get(url).catch(() => files.delete(url)); // the next start tries again
      }
      return files.get(url);
    };
    const source = (kind) => {
      const node = ctx.createBufferSource();
      Object.assign(node, { buffer: noise[kind], loop: true });
      return node;
    };

    function sing(notes, to, start) {
      for (const n of notes) {
        const at = start + n.at;
        const end = at + n.len;
        const rise = Math.min(n.rise ?? 0.005, n.len / 2);
        const env = gain(0, to);
        env.gain.setValueAtTime(0, at);
        env.gain.linearRampToValueAtTime(n.level, at + rise);
        env.gain.setValueAtTime(n.level, Math.max(at + rise, end - (n.fall ?? n.len)));
        env.gain.exponentialRampToValueAtTime(SILENT, end);
        let input = env;
        if (n.beat) {
          input = gain(0.55, env);
          wobble(n.beat, 0.45, input.gain, at, end);
        }
        let voice;
        let pitch;
        if (noise[n.wave]) {
          input = filter(n.type ?? "bandpass", n.f, n.q ?? 1, input);
          pitch = input.frequency;
          voice = source(n.wave);
        } else {
          if (n.through) input = filter("bandpass", ...n.through, input);
          voice = ctx.createOscillator();
          voice.type = n.wave ?? "sine";
          pitch = voice.frequency;
        }
        pitch.setValueAtTime(n.f, at);
        if (n.to) pitch.exponentialRampToValueAtTime(n.to, end);
        if (n.shake) wobble(...n.shake, pitch, at, end);
        voice.connect(input);
        voice.start(at, noise[n.wave] ? Math.random() * 2 : undefined);
        voice.stop(end + 0.02);
      }
    }

    /** One sound: an effect in a tone, or the call of an animal. */
    function play(name, { tone = "wood", level = 1, at = ctx.currentTime + 0.02 } = {}) {
      const notes = EFFECTS[name]?.flatMap(([half, when, len, loud]) => TONES[tone](step(half), when, len, loud)) ?? CALLS[name];
      if (!notes) return;
      const made = (loud) => {
        const to = gain(level * loud, master);
        to.connect(gain(0.12, echo));
        return to;
      };
      const sung = () => sing(notes, made(LOUD[name] ?? 1), Math.max(at, ctx.currentTime));
      if (!RECORDED.includes(name)) return void sung();
      load(`call-${name}`).then((buffer) => {
        const voice = ctx.createBufferSource();
        voice.buffer = buffer;
        voice.connect(made(1));
        voice.start(Math.max(at, ctx.currentTime));
      }, sung);
    }

    /** A layer of the background. It comes in `fade` seconds; the answer stops it. */
    function startLayer(name, { fade = 6, level = 1, plan = null } = {}) {
      const { file, seconds: round, bed = [], now, far = 0 } = LAYERS[name];
      const start = ctx.currentTime;
      const to = gain(0, master);
      to.gain.setValueAtTime(0, start);
      to.gain.linearRampToValueAtTime(level * (LOUD[name] ?? 1), start + fade);
      if (far) to.connect(gain(far, echo));
      const running = bed.flatMap(({ noise: kind, type, f, q, level: loud, sway }) => {
        const amp = gain(loud, to);
        const tone = filter(type, f, q, amp);
        const voice = source(kind);
        voice.connect(tone);
        voice.start(start, Math.random() * 2);
        if (!sway) return [voice];
        const [seconds, depth, move] = sway;
        return [voice, wobble(1 / seconds, loud * depth, amp.gain, start), wobble(1 / seconds, move, tone.frequency, start)];
      });
      let stopped = false;
      if (file) {
        load(file).then((buffer) => {
          if (stopped) return;
          const voice = ctx.createBufferSource();
          Object.assign(voice, { buffer, loop: true, loopStart: LOOP_FROM, loopEnd: LOOP_FROM + round });
          voice.connect(to);
          to.gain.cancelScheduledValues(ctx.currentTime);
          to.gain.setValueAtTime(0, ctx.currentTime);
          to.gain.linearRampToValueAtTime(level * (LOUD[name] ?? 1), ctx.currentTime + fade);
          voice.start(0, between(LOOP_FROM, round));
          running.push(voice);
        }, () => {}); // without the file this layer is quiet
      }
      let timer = null;
      const next = (at) => {
        const { notes, wait } = now(between);
        sing(notes, to, at);
        return at + wait;
      };
      if (now && plan) for (let at = start + 0.3; at < plan; ) at = next(at); // all at once, for a test
      else if (now) {
        let at = start + between(0.2, 1.5);
        const look = () => {
          if (at < ctx.currentTime) at = ctx.currentTime + 0.05; // the page was away
          while (at < ctx.currentTime + 1) at = next(at);
          timer = setTimeout(look, 400);
        };
        look();
      }
      return (gone = fade) => {
        stopped = true;
        clearTimeout(timer);
        const t = ctx.currentTime;
        to.gain.cancelScheduledValues(t);
        to.gain.setValueAtTime(to.gain.value, t);
        to.gain.linearRampToValueAtTime(0, t + gone);
        for (const voice of running) voice.stop(t + gone + 0.1);
        setTimeout(() => to.disconnect(), (gone + 6) * 1000);
      };
    }

    return { play, startLayer };
  }

  const api = { TONES, EFFECTS, CALLS, RECORDED, LAYERS, layersNow, createSounds };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else globalThis.Sounds = api;
})();
