(() => {
  const DEFAULTS = { enabled: false, voice: "pt-BR-AntonioNeural", origVolume: 0.2, position: null, minimized: false };
  const VOICES = [["pt-BR-AntonioNeural", "Antonio"], ["pt-BR-FranciscaNeural", "Francisca"], ["pt-BR-ThalitaMultilingualNeural", "Thalita"]];
  const MAX_BLOCK = 7;
  const MAX_CHARS = 220;
  const MERGE_GAP = 1;
  const PREFETCH = 40;
  const AHEAD = 50;
  const PARALLEL = 3;
  const MAX_LAG = 4;
  const CAPTION = "[data-purpose='captions-cue-text']";
  const UDEMY = /(^|\.)udemy\.com$/.test(location.hostname);

  let settings = Object.assign({}, DEFAULTS);
  let video = null;
  let route = null;
  let generation = 0;
  let mode = "";
  let lang = "auto";
  let label = "";
  let blocks = [];
  let cursor = 0;
  let lastStart = -1;
  let track = null;
  let trackCount = 0;
  let domText = "";
  let domObserver = null;
  let inflight = 0;
  let ctx = null;
  let gain = null;
  let current = null;
  let savedVolume = null;
  let appliedVolume = null;
  let problem = "";
  let ui = null;
  const clips = new Map();

  const log = (...args) => console.debug("[dublagem]", ...args);
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const tidy = (text) => text.replace(/\[[^\]]*\]|♪/g, " ").replace(/\s+/g, " ").trim();
  const clean = (html) => tidy(new DOMParser().parseFromString(html, "text/html").body.textContent || "");
  const toSeconds = (stamp) => stamp.split(":").reduce((total, part) => total * 60 + parseFloat(part.replace(",", ".")), 0);
  const language = (code) => String(code || "auto").split(/[_-]/)[0].toLowerCase();

  function send(message) {
    return new Promise((resolve, reject) => {
      try {
        chrome.runtime.sendMessage(message, (response) => {
          const error = chrome.runtime.lastError ? chrome.runtime.lastError.message : response && response.error;
          if (error) reject(Object.assign(new Error(error), { retryAfter: response && response.retryAfter }));
          else resolve(response);
        });
      } catch (error) {
        reject(error);
      }
    });
  }

  function parseVtt(text) {
    const lines = text.replace(/\r/g, "").split("\n");
    const cues = [];
    for (let i = 0; i < lines.length; i++) {
      const match = lines[i].match(/^\s*((?:\d+:)?\d+:\d+[.,]\d+)\s+-->\s+((?:\d+:)?\d+:\d+[.,]\d+)/);
      if (!match) continue;
      const body = [];
      while (i + 1 < lines.length && lines[i + 1].trim()) body.push(lines[++i]);
      const words = clean(body.join(" "));
      if (words) cues.push({ start: toSeconds(match[1]), end: toSeconds(match[2]), text: words });
    }
    return cues;
  }

  function buildBlocks(cues) {
    const result = [];
    for (const cue of cues.slice().sort((a, b) => a.start - b.start)) {
      const last = result[result.length - 1];
      if (last && cue.start - last.end <= MERGE_GAP && cue.end - last.start <= MAX_BLOCK
          && last.text.length + 1 + cue.text.length <= MAX_CHARS
          && !(/[.!?]["')\]]*$/.test(last.text) && last.end - last.start >= 4)) {
        last.end = Math.max(last.end, cue.end);
        last.text += " " + cue.text;
      } else {
        result.push({ start: cue.start, end: cue.end, text: cue.text });
      }
    }
    return result;
  }

  function firstFrom(time) {
    const index = blocks.findIndex((block) => block.start >= time);
    return index < 0 ? blocks.length : index;
  }

  function windowOf(index) {
    const block = blocks[index];
    if (block.live) return null;
    const next = blocks[index + 1];
    return Math.max((next ? next.start : block.end + 1.5) - block.start, block.end - block.start, 0.3);
  }

  function show() {
    if (!ui) return;
    let text = "desligada";
    if (settings.enabled) {
      if (problem) text = problem;
      else if (!video) text = "esta página não tem vídeo";
      else if (!mode) text = "procurando a legenda…";
      else if (mode === "none") text = "este vídeo não tem legenda para dublar";
      else if (mode === "dom") text = document.querySelector(CAPTION) ? "dublando a legenda da tela" : "ligue a legenda (CC) do player";
      else text = "dublando · legenda " + label + " (" + blocks.length + " falas)";
    }
    ui.status.textContent = text;
    ui.toggle.classList.toggle("on", settings.enabled);
    ui.mini.classList.toggle("on", settings.enabled);
    ui.mini.title = "Dubla-X: " + text + ". Clique para abrir";
  }

  function fail(error) {
    const message = String((error && error.message) || error);
    let offline = "servidor desligado: rode systemctl --user start dubla-x-pt-br";
    if (window.DUBLA_X_WEB) offline = "o PC não respondeu: confira se ele está ligado e com o Dubla-X rodando";
    else if (/Android/i.test(navigator.userAgent)) {
      offline = "não achei o PC: abra http://IP-DO-PC:47231/dubla-x/parear neste navegador e espere aparecer Pronto";
    }
    problem = /Failed to fetch|NetworkError|ECONNREFUSED/i.test(message)
      ? offline
      : (error && error.retryAfter ? "" : "erro: ") + message;
    log("erro", message);
    show();
  }

  function ensureAudio() {
    if (ctx) return;
    ctx = new AudioContext({ sampleRate: 24000 });
    gain = ctx.createGain();
    gain.connect(ctx.destination);
  }

  function decode(base64) {
    const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
    return ctx.decodeAudioData(bytes.buffer);
  }

  function request(block, seconds) {
    const rate = video.playbackRate || 1;
    const key = [settings.voice, rate, seconds ? seconds.toFixed(1) : "", block.text].join("|");
    block.key = key;
    if (clips.has(key)) return;
    const clip = { state: "pending" };
    clips.set(key, clip);
    inflight++;
    const index = blocks.indexOf(block);
    send({
      type: "speak",
      request: {
        text: block.text, ahead: blocks.slice(index + 1, index + 1 + AHEAD).map((item) => item.text),
        source: lang, target: "pt", translate: !/^pt/.test(lang), voice: settings.voice,
        rate: "+0%", base_tempo: rate, max_seconds: seconds ? seconds / rate : null,
      },
    })
      .then((response) => decode(response.audio).then((buffer) => {
        Object.assign(clip, { buffer: buffer, text: response.text, tempo: response.tempo, state: "ready" });
        if (problem) {
          problem = "";
          show();
        }
      }))
      .catch((error) => {
        clip.state = "error";
        setTimeout(() => { if (clips.get(key) === clip) clips.delete(key); }, Math.max(3, error.retryAfter || 0) * 1000);
        fail(error);
      })
      .finally(() => { inflight--; });
  }

  function play(block, clip, now) {
    const node = ctx.createBufferSource();
    node.buffer = clip.buffer;
    node.connect(gain);
    node.onended = () => {
      if (current && current.node === node) current = null;
      clips.delete(block.key);
      if (block.originalKey) clips.delete(block.originalKey);
    };
    node.start();
    current = { node: node, block: block };
    lastStart = block.start;
    ui.said.textContent = clip.text;
    log("fala", block.start.toFixed(2), "vídeo", now.toFixed(2), "atraso", (now - block.start).toFixed(2),
      "x" + clip.tempo, clip.buffer.duration.toFixed(2) + "s", ctx.state, clip.text);
  }

  function stop() {
    if (!current) return;
    const node = current.node;
    current = null;
    try {
      node.stop();
    } catch (error) {
      log("parar", error.message);
    }
  }

  function tick() {
    if (!settings.enabled || !video || !ctx || !mode) return;
    if (mode === "track") refreshTrack();
    const now = video.currentTime;
    for (let i = cursor; i < blocks.length && inflight < PARALLEL; i++) {
      if (blocks[i].start > now + PREFETCH) break;
      if (!blocks[i].key || !clips.has(blocks[i].key)) request(blocks[i], windowOf(i));
    }
    if (video.paused || current) return;
    while (cursor < blocks.length) {
      const block = blocks[cursor];
      if (block.start > now + 0.05) return;
      if (now - block.start > Math.max(MAX_LAG, (block.end - block.start) / 2)) {
        log("pulei", block.start.toFixed(2));
        cursor++;
        continue;
      }
      const clip = block.key && clips.get(block.key);
      const ready = clip && clip.state === "ready" ? clip
        : block.original && (!clip || clip.state === "error" || now - block.retried > 1) ? block.original : null;
      if (!ready) return;
      const next = blocks[cursor + 1];
      const rate = video.playbackRate || 1;
      if (!block.original && !block.live && next && now - block.start > 0.3
          && ready.buffer.duration > (next.start - now) / rate + 0.15 && ready.tempo < rate * 1.34) {
        block.original = ready;
        block.originalKey = block.key;
        block.retried = now;
        request(block, next.start - now);
        return;
      }
      play(block, ready, now);
      cursor++;
      return;
    }
  }

  function refreshTrack() {
    const count = track && track.cues ? track.cues.length : 0;
    if (count === trackCount) return;
    trackCount = count;
    blocks = buildBlocks(Array.from(track.cues, (cue) => ({ start: cue.startTime, end: cue.endTime, text: clean(cue.text) }))
      .filter((cue) => cue.text));
    cursor = firstFrom(Math.max(lastStart + 0.01, video.currentTime - 0.5));
  }

  function choose(list, languageOf, trusted) {
    const best = (pattern) => list.filter((item) => pattern.test(languageOf(item) || ""))
      .sort((a, b) => trusted(b) - trusted(a))[0];
    const pt = best(/^pt/i);
    return (pt && trusted(pt) ? pt : null) || best(/^en/i) || pt || list.find(trusted) || list[0];
  }

  async function udemyJson(path) {
    const url = location.origin + path;
    try {
      return (await send({ type: "fetch", as: "json", url: url })).data;
    } catch (error) {
      log("API pelo background falhou, tentando direto:", error.message);
      const response = await fetch(url, { credentials: "include", headers: { accept: "application/json, text/plain, */*" } });
      if (!response.ok) throw error;
      return response.json();
    }
  }

  async function captionsFromApi() {
    const lecture = (location.pathname.match(/\/lecture\/(\d+)/) || [])[1];
    if (!UDEMY || !lecture) return null;
    let course = null;
    const holder = document.querySelector("[data-module-id='course-taking'][data-module-args]");
    if (holder) {
      try {
        course = JSON.parse(holder.getAttribute("data-module-args")).courseId;
      } catch (error) {
        log("data-module-args", error.message);
      }
    }
    if (!course) {
      const slug = (location.pathname.match(/\/course\/([^/]+)/) || [])[1];
      if (!slug) return null;
      const info = await udemyJson("/api-2.0/courses/" + slug + "/?fields[course]=id");
      course = info && info.id;
    }
    if (!course) return null;
    const lectureInfo = await udemyJson("/api-2.0/users/me/subscribed-courses/" + course + "/lectures/" + lecture
      + "/?fields[lecture]=asset&fields[asset]=captions");
    const asset = (lectureInfo && lectureInfo.asset) || {};
    const captions = (asset.captions || []).filter((caption) => caption.url);
    const caption = choose(captions, (item) => item.locale_id,
      (item) => item.source !== "auto" && !/auto/i.test(item.video_label || ""));
    if (!caption) return null;
    const file = await send({ type: "fetch", as: "text", url: caption.url });
    const cues = parseVtt(file.data || "");
    if (!cues.length) return null;
    return { mode: "api", cues: cues, lang: language(caption.locale_id), label: caption.video_label || caption.locale_id };
  }

  function wistiaId() {
    const host = video && video.getRootNode().host;
    const holder = (host && host.matches("wistia-player[media-id]") && host)
      || (video && video.closest("[class*='wistia_async_']"))
      || document.querySelector("wistia-player[media-id], [class*='wistia_async_']");
    if (!holder) return null;
    return holder.getAttribute("media-id") || (String(holder.className).match(/wistia_async_([a-z0-9]+)/) || [])[1] || null;
  }

  async function captionsFromWistia() {
    const id = wistiaId();
    if (!id) return null;
    const response = await fetch("https://fast.wistia.com/embed/captions/" + id + ".json");
    if (!response.ok) throw new Error("HTTP " + response.status + " nas legendas do Wistia");
    const tag = (item) => item.bcp47LanguageTag || item.iso639_2_language_code || "";
    const caption = choose((await response.json()).captions || [], tag, (item) => !/^pt/i.test(tag(item)) || /^pt-br$/i.test(tag(item)));
    const lines = (caption && caption.hash && caption.hash.lines) || [];
    const cues = lines.map((line) => ({ start: line.start, end: line.end, text: clean([].concat(line.text).join(" ")) }))
      .filter((cue) => cue.text);
    if (!cues.length) return null;
    return { mode: "api", cues: cues, lang: language(tag(caption)), label: caption.name || caption.english_name || tag(caption) };
  }

  async function captionsFromTracks() {
    if (!video) return null;
    const tracks = Array.from(video.textTracks || []).filter((item) => item.kind === "captions" || item.kind === "subtitles");
    tracks.forEach((item) => { if (item.mode === "disabled") item.mode = "hidden"; });
    for (let i = 0; i < 10 && !tracks.some((item) => item.cues && item.cues.length); i++) await sleep(100);
    const found = choose(tracks.filter((item) => item.cues && item.cues.length), (item) => item.language,
      (item) => !/auto/i.test(item.label || ""));
    if (!found) return null;
    return { mode: "track", track: found, lang: language(found.language), label: found.label || found.language || "do player" };
  }

  async function loadCaptions() {
    const id = ++generation;
    mode = "";
    blocks = [];
    cursor = 0;
    lastStart = -1;
    track = null;
    trackCount = 0;
    domText = "";
    watchDom(false);
    show();
    let found = null;
    try {
      found = await captionsFromApi();
    } catch (error) {
      log("API da Udemy falhou:", error.message);
    }
    if (id !== generation) return;
    if (!found) {
      try {
        found = await captionsFromWistia();
      } catch (error) {
        log("legenda do Wistia falhou:", error.message);
      }
    }
    if (id !== generation) return;
    if (!found) found = await captionsFromTracks();
    if (id !== generation) return;
    mode = found ? found.mode : UDEMY ? "dom" : "none";
    lang = found ? found.lang : "auto";
    label = found ? found.label : "";
    if (mode === "none") duck(false);
    if (mode === "api") blocks = buildBlocks(found.cues);
    if (mode === "track") {
      track = found.track;
      refreshTrack();
    }
    cursor = firstFrom(video ? video.currentTime - MAX_LAG : 0);
    watchDom(mode === "dom");
    log("legenda", mode, lang, blocks.length + " falas");
    show();
  }

  function watchDom(on) {
    if (domObserver) domObserver.disconnect();
    domObserver = null;
    if (!on) return;
    let queued = false;
    domObserver = new MutationObserver(() => {
      if (queued) return;
      queued = true;
      setTimeout(() => {
        queued = false;
        readDom();
      }, 80);
    });
    domObserver.observe(document.body, { subtree: true, childList: true, characterData: true });
    readDom();
  }

  function readDom() {
    if (!settings.enabled || mode !== "dom" || !video) return;
    const element = document.querySelector(CAPTION);
    const text = element ? tidy(element.textContent || "") : "";
    if (text === domText) return;
    domText = text;
    if (!text) return;
    blocks.push({ start: video.currentTime, end: video.currentTime + 2, text: text, live: true });
    request(blocks[blocks.length - 1], null);
    show();
  }

  function duck(on) {
    if (!video) return;
    if (on) {
      if (appliedVolume === null) savedVolume = video.volume;
      appliedVolume = settings.origVolume;
      video.volume = appliedVolume;
    } else if (appliedVolume !== null) {
      if (Math.abs(video.volume - appliedVolume) < 0.01 && savedVolume !== null) video.volume = savedVolume;
      appliedVolume = null;
      savedVolume = null;
    }
  }

  function forget(keep) {
    if (!keep) clips.clear();
    blocks.forEach((block) => {
      if (block.originalKey || !(keep && keep(block))) {
        clips.delete(block.key);
        clips.delete(block.originalKey);
        block.key = null;
      }
      block.original = null;
      block.originalKey = null;
    });
  }

  const handlers = {
    pause: () => { if (ctx) ctx.suspend(); },
    waiting: () => { if (ctx) ctx.suspend(); },
    play: () => { if (ctx && settings.enabled) ctx.resume(); },
    playing: () => { if (ctx && settings.enabled) ctx.resume(); },
    seeking: () => {
      stop();
      const now = video.currentTime;
      if (mode === "dom") {
        forget();
        blocks = [];
        domText = "";
      } else {
        forget((block) => block.start >= now - 0.2 && block.start <= now + PREFETCH);
      }
      lastStart = -1;
      cursor = firstFrom(now - 0.2);
    },
    ratechange: () => forget(),
  };

  function attach(element) {
    if (video) Object.keys(handlers).forEach((name) => video.removeEventListener(name, handlers[name]));
    video = element;
    if (video) Object.keys(handlers).forEach((name) => video.addEventListener(name, handlers[name]));
    appliedVolume = null;
    savedVolume = null;
    if (video && !video.paused && ctx && settings.enabled) ctx.resume();
  }

  function findVideo() {
    const direct = document.querySelector("video");
    if (direct) return direct;
    for (const player of document.querySelectorAll("wistia-player")) {
      const inner = player.shadowRoot && player.shadowRoot.querySelector("video");
      if (inner) return inner;
    }
    return null;
  }

  function watchPage() {
    const element = findVideo();
    const changed = element !== video;
    if (changed) attach(element);
    if (changed || location.pathname !== route) {
      route = location.pathname;
      stop();
      clips.clear();
      if (settings.enabled) {
        duck(true);
        loadCaptions();
      }
    }
    show();
  }

  function setEnabled(on) {
    settings.enabled = on;
    chrome.storage.local.set({ enabled: on });
    document.documentElement.toggleAttribute("data-dubla-x", on);
    problem = "";
    if (on) {
      ensureAudio();
      ctx.resume();
      duck(true);
      send({ type: "status" }).catch(fail);
      loadCaptions();
    } else {
      generation++;
      stop();
      clips.clear();
      watchDom(false);
      mode = "";
      duck(false);
      if (ctx) ctx.suspend();
    }
    show();
  }

  function createUi() {
    const make = (tag, className, text) => {
      const element = document.createElement(tag);
      if (className) element.className = className;
      if (text) element.textContent = text;
      return element;
    };
    const host = make("div");
    host.id = "dublagem-ptbr";
    host.style.cssText = "position:fixed;left:16px;bottom:16px;z-index:2147483647";
    ["keydown", "keyup", "keypress"].forEach((name) => host.addEventListener(name, (event) => event.stopPropagation()));
    const root = host.attachShadow({ mode: "open" });
    const style = make("style");
    style.textContent = [
      ".box{font:13px/1.35 system-ui,sans-serif;color:#fff;background:rgba(28,29,31,.92);border-radius:10px;padding:8px 10px;box-shadow:0 2px 10px rgba(0,0,0,.35);max-width:360px}",
      ".row{display:flex;align-items:center;gap:8px}",
      "button{font:inherit;color:inherit;background:#3e4143;border:0;border-radius:6px;padding:4px 10px;cursor:pointer}",
      "button.on{background:#a435f0}",
      ".mini{font:700 12px/1 system-ui,sans-serif;color:#fff;width:34px;height:34px;padding:0;box-shadow:0 2px 10px rgba(0,0,0,.35);touch-action:none}",
      ".grip{cursor:grab;opacity:.6;user-select:none;touch-action:none}",
      ".status{opacity:.85;flex:1}",
      ".panel{margin-top:8px;display:grid;gap:6px}",
      ".panel[hidden]{display:none}",
      "label{display:flex;align-items:center;gap:6px}",
      ".said{opacity:.75;font-size:12px}",
    ].join("");
    const box = make("div", "box");
    const row = make("div", "row");
    const grip = make("span", "grip", "⠿");
    grip.title = "Arraste para mudar de lugar";
    const toggle = make("button", "toggle", "Dublar pt-BR");
    toggle.title = "Ligar ou desligar a dublagem";
    const status = make("span", "status");
    const gear = make("button", "gear", "⚙");
    gear.title = "Ajustes";
    const fold = make("button", "fold", "–");
    fold.title = "Minimizar";
    const panel = make("div", "panel");
    panel.hidden = true;
    const voiceLabel = make("label", "", "Voz ");
    const voice = make("select", "voice");
    VOICES.forEach(([value, name]) => {
      const option = make("option", "", name);
      option.value = value;
      voice.appendChild(option);
    });
    voiceLabel.appendChild(voice);
    const origLabel = make("label", "", "Volume do original ");
    const orig = make("input", "orig");
    Object.assign(orig, { type: "range", min: "0", max: "100", step: "5" });
    const origValue = make("span", "origv");
    origLabel.append(orig, origValue);
    const said = make("div", "said");
    panel.append(voiceLabel, origLabel, said);
    row.append(grip, toggle, status, gear, fold);
    box.append(row, panel);
    const mini = make("button", "mini", "DX");
    box.hidden = settings.minimized;
    mini.hidden = !settings.minimized;
    root.append(style, box, mini);
    document.documentElement.appendChild(host);

    const place = (x, y) => {
      host.style.left = "0px";
      const left = Math.max(0, Math.min(x, window.innerWidth - host.offsetWidth));
      const top = Math.max(0, Math.min(y, window.innerHeight - host.offsetHeight));
      Object.assign(host.style, { left: left + "px", top: top + "px", bottom: "auto" });
      return [left, top];
    };
    if (settings.position) place(settings.position[0], settings.position[1]);
    window.addEventListener("resize", () => { if (settings.position) place(settings.position[0], settings.position[1]); });
    let dragged = false;
    [grip, mini].forEach((handle) => handle.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      const rect = host.getBoundingClientRect();
      const dx = event.clientX - rect.left;
      const dy = event.clientY - rect.top;
      dragged = false;
      handle.setPointerCapture(event.pointerId);
      handle.onpointermove = (move) => {
        dragged = dragged || Math.abs(move.clientX - event.clientX) + Math.abs(move.clientY - event.clientY) > 3;
        if (dragged) settings.position = place(move.clientX - dx, move.clientY - dy);
      };
      handle.onpointerup = handle.onpointercancel = () => {
        handle.onpointermove = null;
        if (dragged) chrome.storage.local.set({ position: settings.position });
      };
    }));

    voice.value = settings.voice;
    orig.value = String(Math.round(settings.origVolume * 100));
    origValue.textContent = orig.value + "%";
    toggle.addEventListener("click", () => setEnabled(!settings.enabled));
    const minimize = (on) => {
      settings.minimized = on;
      chrome.storage.local.set({ minimized: on });
      box.hidden = on;
      mini.hidden = !on;
      if (settings.position) place(settings.position[0], settings.position[1]);
    };
    fold.addEventListener("click", () => minimize(true));
    mini.addEventListener("click", () => {
      if (!dragged) minimize(false);
      dragged = false;
    });
    gear.addEventListener("click", () => {
      panel.hidden = !panel.hidden;
      if (settings.position) place(settings.position[0], settings.position[1]);
    });
    voice.addEventListener("change", () => {
      settings.voice = voice.value;
      chrome.storage.local.set({ voice: voice.value });
      forget();
    });
    orig.addEventListener("input", () => {
      settings.origVolume = Number(orig.value) / 100;
      origValue.textContent = orig.value + "%";
      chrome.storage.local.set({ origVolume: settings.origVolume });
      if (settings.enabled) duck(true);
    });
    return { toggle: toggle, status: status, said: said, mini: mini };
  }

  ["pointerdown", "keydown"].forEach((name) => window.addEventListener(name, () => {
    if (ctx && settings.enabled && ctx.state === "suspended" && video && !video.paused) ctx.resume();
  }, true));

  chrome.storage.local.get(DEFAULTS, (stored) => {
    settings = Object.assign({}, DEFAULTS, stored);
    document.documentElement.toggleAttribute("data-dubla-x", settings.enabled);
    ui = createUi();
    if (settings.enabled) ensureAudio();
    watchPage();
    setInterval(watchPage, 1000);
    setInterval(tick, 50);
  });
})();
