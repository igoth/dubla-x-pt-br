(() => {
  const VIDEO = /\.(mp4|m4v|webm|mkv|mov)$/i;
  const SUBTITLE = /\.(srt|vtt)$/i;
  const order = new Intl.Collator("pt-BR", { numeric: true, sensitivity: "base" }).compare;
  const $ = (id) => document.getElementById(id);
  const stem = (name) => name.replace(/\.[^.]+$/, "");
  let lessons = [];
  let current = -1;
  let playing = 0;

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

  function render() {
    const nav = $("aulas");
    nav.textContent = "";
    let group = null;
    lessons.forEach((lesson, index) => {
      if (lesson.folder !== group) {
        group = lesson.folder;
        nav.appendChild(Object.assign(document.createElement("h3"), { textContent: group || "Aulas" }));
      }
      const item = Object.assign(document.createElement("button"), { textContent: stem(lesson.video.name) });
      item.title = lesson.subtitles.length ? "Legenda: " + lesson.subtitles[0].file.name : "Sem legenda: não dá para dublar";
      item.classList.toggle("sem", !lesson.subtitles.length);
      item.addEventListener("click", () => play(index, 0, 0));
      nav.appendChild(item);
      lesson.item = item;
    });
    const dubbable = lessons.filter((lesson) => lesson.subtitles.length).length;
    $("resumo").textContent = lessons.length ? lessons.length + " aulas, " + dubbable + " com legenda" : "Nenhum vídeo nesta pasta.";
  }

  const free = (video) => [video, ...video.querySelectorAll("track")].forEach((node) => URL.revokeObjectURL(node.src));

  function unload() {
    const old = $("tela").querySelector("video");
    if (!old) return;
    old.pause();
    free(old);
    old.remove();
  }

  async function read(file) {
    const bytes = await file.arrayBuffer();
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

  async function play(index, choice, start) {
    const lesson = lessons[index];
    if (!lesson) return;
    const token = ++playing;
    if (lessons[current]) lessons[current].item.classList.remove("atual");
    current = index;
    lesson.item.classList.add("atual");
    lesson.item.scrollIntoView({ block: "nearest" });
    $("titulo").textContent = stem(lesson.video.name);
    const select = $("legenda");
    select.textContent = "";
    lesson.subtitles.forEach((sub, i) => select.add(new Option((sub.tag || "sem idioma") + " (" + sub.file.name.split(".").pop() + ")", String(i))));
    select.value = String(choice);
    select.disabled = lesson.subtitles.length < 2;
    const video = Object.assign(document.createElement("video"), { controls: true, autoplay: true, src: URL.createObjectURL(lesson.video) });
    const sub = lesson.subtitles[choice];
    if (sub) {
      const track = Object.assign(document.createElement("track"), { kind: "subtitles", srclang: sub.lang, label: sub.tag || "sem idioma" });
      track.src = URL.createObjectURL(new Blob([toVtt(await read(sub.file))], { type: "text/vtt" }));
      video.appendChild(track);
    }
    if (token !== playing) return free(video);
    if (start) video.addEventListener("loadedmetadata", () => { video.currentTime = start; }, { once: true });
    video.addEventListener("ended", () => play(index + 1, 0, 0));
    unload();
    $("tela").appendChild(video);
  }

  $("pasta").addEventListener("change", (event) => {
    playing++;
    unload();
    $("titulo").textContent = "";
    $("legenda").textContent = "";
    $("legenda").disabled = true;
    lessons = lessonsOf(Array.from(event.target.files));
    current = -1;
    render();
  });
  $("legenda").addEventListener("change", (event) => {
    const video = $("tela").querySelector("video");
    play(current, Number(event.target.value), video ? video.currentTime : 0);
  });
})();
