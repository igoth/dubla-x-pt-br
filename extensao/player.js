(() => {
  const VIDEO = /\.(mp4|m4v|webm|mkv|mov)$/i;
  const SUBTITLE = /\.(srt|vtt)$/i;
  const SAVE_EVERY = 5000;
  const SEEN = 0.9;
  const BACK = 3;
  const WEB = Boolean(window.DUBLA_X_WEB);
  const order = new Intl.Collator("pt-BR", { numeric: true, sensitivity: "base" }).compare;
  const $ = (id) => document.getElementById(id);
  const stem = (name) => name.replace(/\.[^.]+$/, "");
  const count = (n, one, many) => n + " " + (n === 1 ? one : many);
  const pathOf = (lesson) => (lesson.video.webkitRelativePath || lesson.video.name).split("/").slice(1).join("/");
  const heading = (text) => Object.assign(document.createElement("h3"), { textContent: text });
  const clock = (time) => {
    const s = Math.floor(time);
    const m = Math.floor(s / 60);
    return (m >= 60 ? Math.floor(m / 60) + ":" + String(m % 60).padStart(2, "0") : m) + ":" + String(s % 60).padStart(2, "0");
  };
  let lessons = [];
  let current = -1;
  let playing = 0;
  let picks = 0;
  let course = "";
  let courseName = "";
  let coursePath = "";
  let browsed = "";
  let memory = { aula: "", tempo: 0, vistas: [] };
  let saved = 0;

  function languageOf(tag) {
    if (/(^|[ ._-])(pt|por|portuguese|portugu[eê]s)([ ._-]|$)/i.test(tag)) return "pt";
    if (/(^|[ ._-])(en|eng|english)([ ._-]|$)/i.test(tag)) return "en";
    return "";
  }

  function lessonsOf(files) {
    const folders = new Map();
    for (const file of files) {
      const path = file.webkitRelativePath || file.name;
      const kind = VIDEO.test(file.name) ? "videos" : SUBTITLE.test(file.name) ? "subtitles" : null;
      if (!kind || path.split("/").some((part) => part.startsWith("."))) continue;
      const folder = path.slice(0, path.length - file.name.length);
      if (!folders.has(folder)) folders.set(folder, { videos: [], subtitles: [] });
      folders.get(folder)[kind].push(file);
    }
    const result = [];
    for (const [folder, { videos, subtitles }] of folders) {
      const found = new Map(videos.map((video) => [video, []]));
      for (const subtitle of subtitles) {
        const name = stem(subtitle.name);
        const owner = videos.map((video) => stem(video.name))
          .filter((base) => name === base || (name.startsWith(base) && /[ ._-]/.test(name[base.length])))
          .sort((a, b) => b.length - a.length)[0];
        if (owner === undefined) continue;
        const tag = name.slice(owner.length + 1);
        if (tag && !/^\p{L}+([ ._-]\p{L}+)?$/u.test(tag)) continue;
        found.get(videos.find((video) => stem(video.name) === owner)).push({ file: subtitle, tag: tag, lang: languageOf(tag) });
      }
      const rank = (sub) => (sub.lang === "en" ? 0 : !sub.tag ? 1 : sub.lang === "pt" ? 2 : 3);
      for (const [video, subs] of found) {
        result.push({ video: video, folder: folder.split("/").slice(1, -1).join(" / "), subtitles: subs.sort((a, b) => rank(a) - rank(b)) });
      }
    }
    return result.sort((a, b) => order(a.video.webkitRelativePath || a.video.name, b.video.webkitRelativePath || b.video.name));
  }

  function button(text, className, action) {
    const element = Object.assign(document.createElement("button"), { textContent: text, className: className });
    element.addEventListener("click", action);
    return element;
  }

  function render() {
    const nav = $("aulas");
    nav.textContent = "";
    let group = null;
    lessons.forEach((lesson, index) => {
      if (lesson.folder !== group) {
        group = lesson.folder;
        nav.appendChild(heading(group || "Aulas"));
      }
      const item = button(stem(lesson.video.name), "", () => {
        const resume = pathOf(lesson) === memory.aula && !item.classList.contains("vista");
        play(index, 0, resume ? Math.max(0, memory.tempo - BACK) : 0);
      });
      item.title = lesson.subtitles.length ? "Legenda: " + lesson.subtitles[0].file.name : "Sem legenda: não dá para dublar";
      item.classList.toggle("sem", !lesson.subtitles.length);
      item.classList.toggle("vista", memory.vistas.includes(pathOf(lesson)));
      item.classList.toggle("atual", index === current);
      nav.appendChild(item);
      lesson.item = item;
    });
    summary();
  }

  function summary() {
    if (!lessons.length) {
      $("resumo").textContent = "Nenhum vídeo nesta pasta.";
      return;
    }
    const dubbable = lessons.filter((lesson) => lesson.subtitles.length).length;
    const seen = lessons.filter((lesson) => memory.vistas.includes(pathOf(lesson))).length;
    $("resumo").textContent = count(lessons.length, "aula", "aulas") + ", " + dubbable + " com legenda, " + count(seen, "vista", "vistas");
  }

  function save(lesson, time) {
    if (!course) return;
    saved = Date.now();
    Object.assign(memory, { aula: pathOf(lesson), tempo: Math.floor(time), total: lessons.length, quando: saved, nome: courseName });
    if (coursePath) memory.pasta = coursePath;
    chrome.storage.local.set({ ["curso:" + course]: memory });
  }

  function remember(lesson, video) {
    if (video.duration && video.currentTime >= video.duration * SEEN) markSeen(lesson);
    save(lesson, video.currentTime);
  }

  function flush() {
    const video = $("tela").querySelector("video");
    if (video && lessons[current]) remember(lessons[current], video);
  }

  function markSeen(lesson) {
    if (memory.vistas.includes(pathOf(lesson))) return;
    memory.vistas.push(pathOf(lesson));
    lesson.item.classList.add("vista");
    summary();
  }

  function showRecent() {
    chrome.storage.local.get(null, (all) => {
      const recent = Object.keys(all).filter((name) => name.startsWith("curso:") && all[name].aula)
        .map((name) => Object.assign({ name: name.slice(6) }, all[name]))
        .sort((a, b) => b.quando - a.quando).slice(0, 10);
      if (!recent.length || lessons.length) return;
      const box = document.createDocumentFragment();
      box.appendChild(heading("Continue de onde parou"));
      for (const entry of recent) {
        const item = button("", "recente", () => (WEB && entry.pasta ? openFolder(entry.pasta) : $("pasta").click()));
        item.title = WEB && entry.pasta ? "Abrir este curso" : "Escolha a pasta deste curso para continuar";
        const day = new Date(entry.quando).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
        const where = stem(entry.aula.split("/").pop()) + " · " + clock(entry.tempo) + " · " + entry.vistas.length + " de " + entry.total + " vistas · " + day;
        item.append(Object.assign(document.createElement("strong"), { textContent: entry.nome || entry.name }), document.createElement("br"),
          Object.assign(document.createElement("small"), { textContent: where }));
        box.appendChild(item);
      }
      $("aulas").prepend(box);
    });
  }

  const free = (video) => [video, ...video.querySelectorAll("track")].forEach((node) => {
    if (node.src.startsWith("blob:")) URL.revokeObjectURL(node.src);
  });

  function unload() {
    const old = $("tela").querySelector("video");
    if (!old) return;
    old.pause();
    free(old);
    old.remove();
  }

  async function read(file) {
    let bytes;
    if (file.url) {
      const response = await fetch(file.url);
      if (!response.ok) throw new Error("HTTP " + response.status);
      bytes = await response.arrayBuffer();
    } else {
      bytes = await file.arrayBuffer();
    }
    try {
      return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch (error) {
      return new TextDecoder("windows-1252").decode(bytes);
    }
  }

  function toVtt(text) {
    const clean = text.replace(/^\uFEFF/, "").replace(/\r/g, "").replace(/\{\\[^}]*\}/g, "");
    return clean.startsWith("WEBVTT") ? clean : "WEBVTT\n\n" + clean.replace(/(\d+:\d\d:\d\d),(\d\d\d)/g, "$1.$2");
  }

  async function play(index, choice, start, autoplay = true) {
    const lesson = lessons[index];
    if (!lesson) return;
    flush();
    const token = ++playing;
    if (lessons[current]) lessons[current].item.classList.remove("atual");
    current = index;
    summary();
    lesson.item.classList.add("atual");
    lesson.item.scrollIntoView({ block: "nearest" });
    $("titulo").textContent = stem(lesson.video.name);
    const select = $("legenda");
    select.textContent = "";
    lesson.subtitles.forEach((sub, i) => select.add(new Option((sub.tag || "sem idioma") + " (" + sub.file.name.split(".").pop() + ")", String(i))));
    select.value = String(choice);
    select.disabled = lesson.subtitles.length < 2;
    const video = Object.assign(document.createElement("video"), { controls: true, autoplay: autoplay, src: lesson.video.url || URL.createObjectURL(lesson.video) });
    const sub = lesson.subtitles[choice];
    if (sub) {
      try {
        const track = Object.assign(document.createElement("track"), { kind: "subtitles", srclang: sub.lang, label: sub.tag || "sem idioma" });
        track.src = URL.createObjectURL(new Blob([toVtt(await read(sub.file))], { type: "text/vtt" }));
        video.appendChild(track);
      } catch (error) {
        $("resumo").textContent = "Não consegui ler a legenda " + sub.file.name + ": " + error.message;
      }
    }
    if (token !== playing) return free(video);
    if (start) video.addEventListener("loadedmetadata", () => { video.currentTime = start; }, { once: true });
    video.addEventListener("timeupdate", () => {
      if (token === playing && !video.paused && Date.now() - saved >= SAVE_EVERY) remember(lesson, video);
    });
    video.addEventListener("pause", () => {
      if (token === playing) remember(lesson, video);
    });
    video.addEventListener("ended", () => {
      if (token === playing) play(index + 1, 0, 0);
    });
    unload();
    $("tela").appendChild(video);
  }

  function open(files, key, name, folder) {
    const pick = ++picks;
    flush();
    playing++;
    unload();
    $("titulo").textContent = "";
    $("legenda").textContent = "";
    $("legenda").disabled = true;
    course = key;
    courseName = name;
    coursePath = folder;
    lessons = lessonsOf(files);
    current = -1;
    chrome.storage.local.get({ ["curso:" + course]: null }, (stored) => {
      if (pick !== picks) return;
      memory = Object.assign({ aula: "", tempo: 0, vistas: [] }, stored["curso:" + course]);
      render();
      const last = lessons.findIndex((lesson) => pathOf(lesson) === memory.aula);
      if (last < 0) return;
      play(last, 0, Math.max(0, memory.tempo - BACK), false);
      $("resumo").textContent += " · você parou em " + clock(memory.tempo) + " de " + stem(lessons[last].video.name);
    });
  }

  async function api(url) {
    const response = await fetch(url);
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.error || "HTTP " + response.status);
    return body;
  }

  async function post(url, body) {
    const response = await fetch(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "HTTP " + response.status);
    return result;
  }

  async function places(folder) {
    let data;
    try {
      data = await api("/api/lugares?p=" + encodeURIComponent(folder));
    } catch (error) {
      $("resumo").textContent = "Não consegui abrir a pasta: " + error.message;
      return;
    }
    const nav = $("aulas");
    nav.textContent = "";
    if (lessons.length) nav.appendChild(button("Voltar às aulas de " + courseName, "voltar", render));
    nav.appendChild(button("Voltar às pastas fixadas", "voltar", () => browse("")));
    if (!data.caminho) {
      nav.appendChild(heading("Discos e pastas do PC"));
      data.lugares.forEach((entry) => nav.appendChild(button(entry.nome + (entry.fixada ? " (fixada)" : ""), "pasta", () => places(entry.caminho))));
      $("resumo").textContent = "Entre na pasta que você quer ver no Quest e toque em “Fixar esta pasta”.";
      return;
    }
    nav.appendChild(heading(data.nome));
    nav.appendChild(button(data.pai ? "Pasta de cima" : "Discos e pastas do PC", "voltar", () => places(data.pai)));
    if (data.fixada) nav.appendChild(button("Esta pasta já está fixada: abrir", "abrir", () => browse(data.caminho)));
    else nav.appendChild(button("Fixar esta pasta", "fixar", () => pin(data.caminho, data.nome)));
    data.pastas.forEach((entry) => nav.appendChild(button(entry.nome, "pasta", () => places(entry.caminho))));
    $("resumo").textContent = (data.videos ? count(data.videos, "vídeo", "vídeos") + " nesta pasta. " : "")
      + "Fixe a pasta para ela aparecer entre as pastas do PC.";
  }

  async function pin(folder, name) {
    try {
      await post("/api/fixar", { caminho: folder });
      await browse("");
      $("resumo").textContent = "Pasta fixada: " + name + ".";
    } catch (error) {
      $("resumo").textContent = "Não consegui fixar a pasta: " + error.message;
    }
  }

  async function unpin(folder, name) {
    if (!confirm("Desafixar " + name + "? Os arquivos continuam no PC, só deixam de aparecer aqui.")) return;
    try {
      await post("/api/desafixar", { caminho: folder });
      await browse("");
      $("resumo").textContent = "Pasta desafixada: " + name + ".";
    } catch (error) {
      $("resumo").textContent = "Não consegui desafixar a pasta: " + error.message;
    }
  }

  async function openFolder(folder) {
    $("resumo").textContent = "Lendo a pasta do curso…";
    try {
      const data = await api("/api/curso?p=" + encodeURIComponent(folder));
      const files = data.arquivos.map((rel) => ({ name: rel.split("/").pop(), webkitRelativePath: data.nome + "/" + rel,
        url: "/arquivo?p=" + encodeURIComponent(data.caminho + "/" + rel) }));
      open(files, data.caminho, data.nome, data.caminho);
    } catch (error) {
      $("resumo").textContent = "Não consegui abrir o curso: " + error.message;
    }
  }

  async function browse(folder) {
    let data;
    try {
      data = await api("/api/pastas?p=" + encodeURIComponent(folder));
    } catch (error) {
      $("resumo").textContent = "Não consegui abrir a pasta: " + error.message;
      return;
    }
    browsed = data.caminho || "";
    const nav = $("aulas");
    nav.textContent = "";
    if (lessons.length) nav.appendChild(button("Voltar às aulas de " + courseName, "voltar", render));
    if (data.caminho) {
      nav.appendChild(heading(data.nome));
      nav.appendChild(button(data.pai ? "Pasta de cima" : "Pastas fixadas do PC", "voltar", () => browse(data.pai)));
      nav.appendChild(button("Abrir esta pasta como curso", "abrir", () => openFolder(data.caminho)));
      if (!data.pai) nav.appendChild(button("Desafixar esta pasta", "desafixar", () => unpin(data.caminho, data.nome)));
    } else {
      nav.appendChild(heading("Pastas fixadas do PC"));
    }
    data.pastas.forEach((entry) => nav.appendChild(button(entry.nome, "pasta", () => browse(entry.caminho))));
    if (!data.caminho) {
      nav.appendChild(button("Fixar outra pasta do PC", "fixar", () => places("")));
      nav.appendChild(heading("Udemy no Quest"));
      nav.appendChild(button("Instalar a extensão e conectar ao PC", "link", () => { location.href = "/dubla-x/parear"; }));
    }
    if (!lessons.length) {
      $("resumo").textContent = data.caminho ? "Entre na pasta do curso e toque em “Abrir esta pasta como curso”."
        : "Escolha a pasta de um curso. Os vídeos vêm do PC pela rede de casa. Para um curso guardado neste aparelho, toque em “Pasta deste aparelho”.";
    }
  }

  $("pasta").addEventListener("change", (event) => {
    const files = Array.from(event.target.files);
    const name = files.length ? (files[0].webkitRelativePath || "").split("/")[0] : "";
    open(files, name, name, "");
  });
  $("legenda").addEventListener("change", (event) => {
    const video = $("tela").querySelector("video");
    play(current, Number(event.target.value), video ? video.currentTime : 0, !video || !video.paused);
  });
  const showList = (show) => {
    document.body.classList.toggle("sem-lista", !show);
    $("lista").title = show ? "Esconder a lista de aulas" : "Mostrar a lista de aulas";
    localStorage.setItem("lista", show ? "mostrar" : "esconder");
  };
  $("lista").addEventListener("click", () => showList(document.body.classList.contains("sem-lista")));
  showList(localStorage.getItem("lista") !== "esconder");
  if (WEB) {
    document.body.classList.add("web");
    const pick = document.querySelector("label.pick");
    pick.firstChild.nodeValue = "Pasta deste aparelho";
    pick.title = "Abrir um curso guardado neste aparelho, como o Quest";
    $("cursos").textContent = "Cursos do PC";
    $("cursos").hidden = false;
    $("cursos").addEventListener("click", () => browse(browsed));
    browse("").then(showRecent);
  } else {
    showRecent();
  }
})();
