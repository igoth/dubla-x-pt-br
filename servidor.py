#!/usr/bin/env python3
"""Servidor local do Dubla-X pt-BR, a extensão que dubla aulas ao vivo a partir das legendas.

Recebe o texto de uma legenda, traduz com o Google, gera a fala com o edge-tts
e devolve um WAV já no ritmo pedido pela extensão.
Normalmente só atende a própria máquina e pedidos vindos de extensões do navegador.
No modo Quest (servidor.py --quest PASTA...), também mostra o player das aulas
baixadas para a rede de casa, protegido por um código."""
import base64
import collections
import hmac
import importlib.util
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import wave
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 47231
MAX_TEMPO = 1.35
CACHE_SIZE = 150
BATCH_CHARS = 8000
TRANSLATORS = ["https://clients5.google.com/translate_a/t?client=dict-chrome-ex",
               "https://translate.googleapis.com/translate_a/t?client=gtx"]
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0 Safari/537.36"
TRANSLATIONS = os.path.expanduser("~/.cache/dubla-x-pt-br/traducoes.jsonl")
VOICES = ["pt-BR-AntonioNeural", "pt-BR-FranciscaNeural", "pt-BR-ThalitaMultilingualNeural"]
TRIM = ("silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05,areverse,"
        "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.15,areverse")
VIDEOS = (".mp4", ".m4v", ".webm", ".mkv", ".mov")
SUBTITLES = (".srt", ".vtt")
EXTENSIONS = ("chrome-extension://", "moz-extension://")
SKIP = ("lost+found", "$recycle.bin", "system volume information")
CONFIG = os.path.expanduser("~/.config/dubla-x-pt-br/quest.json")
HERE = os.path.dirname(os.path.abspath(__file__))
XPI = os.path.join(HERE, "dist", "dubla-x-pt-br.xpi")
PAGES = {"/": "player.html", "/player.js": "player.js", "/content.js": "content.js", "/web.js": "web.js"}
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mp4": "video/mp4",
         ".m4v": "video/mp4", ".webm": "video/webm", ".mkv": "video/x-matroska", ".mov": "video/quicktime",
         ".srt": "text/plain; charset=utf-8", ".vtt": "text/vtt; charset=utf-8", ".xpi": "application/x-xpinstall",
         ".zip": "application/zip"}
STYLE = ("body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#1c1d1f;"
         "color:#f1f1f1;font:18px/1.5 system-ui,sans-serif}main{max-width:560px;padding:24px}"
         "input,button,.botao{font:inherit;padding:10px 16px;border-radius:8px;border:1px solid #3e4143}"
         "input{width:7em;letter-spacing:.2em;background:#2d2f31;color:inherit}"
         "button,.botao{display:inline-block;background:#a435f0;color:#fff;border:0;cursor:pointer;text-decoration:none}"
         "a{color:#c58cf5}.erro{color:#ff8a8a}.ok{color:#7bd88f}")

os.environ["PATH"] = os.path.expanduser("~/.local/bin") + os.pathsep + os.environ.get("PATH", "")
cache = collections.OrderedDict()
cache_lock = threading.Lock()
translations = {}
translate_lock = threading.Lock()
pause = {"until": 0.0, "seconds": 0, "reason": ""}
quest = {}
failures = collections.defaultdict(list)
config_lock = threading.Lock()


class Paused(Exception):
    def __init__(self, reason, until):
        super().__init__(f"{reason}; tento de novo às {time.strftime('%H:%M:%S', time.localtime(until))}")
        self.retry_after = max(1, round(until - time.time()))


def google(texts, source, target):
    body = urllib.parse.urlencode([("sl", source), ("tl", target)] + [("q", text) for text in texts]).encode()
    errors = []
    for url in TRANSLATORS:
        request = urllib.request.Request(url, data=body, headers={
            "User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded;charset=utf-8"})
        try:
            with urllib.request.urlopen(request, timeout=10) as resp:
                data = json.load(resp)
            out = [item[0] if isinstance(item, list) else item for item in data]
            if len(out) == len(texts) and all(isinstance(item, str) for item in out):
                return [" ".join(item.split()) or text for item, text in zip(out, texts)]
            errors.append(f"{urllib.parse.urlsplit(url).hostname}: resposta inesperada")
        except Exception as exc:
            errors.append(f"{urllib.parse.urlsplit(url).hostname}: {exc}")
    raise RuntimeError("; ".join(errors))


def translate(text, ahead, source, target):
    with translate_lock:
        if (source, target, text) not in translations and time.time() >= pause["until"]:
            batch, size = [text], len(text)
            for item in ahead:
                if not item or item in batch or (source, target, item) in translations:
                    continue
                if size + len(item) > BATCH_CHARS:
                    break
                batch.append(item)
                size += len(item)
            started = time.time()
            try:
                out = google(batch, source, target)
            except Exception as exc:
                pause["seconds"] = min(pause["seconds"] * 2 or 15, 600)
                pause["until"] = time.time() + pause["seconds"]
                pause["reason"] = "o Google limitou as traduções" if "429" in str(exc) else "o Google Tradutor não respondeu"
                print(f"{time.strftime('%H:%M:%S')} a tradução falhou, pausa de {pause['seconds']} s: {exc}", flush=True)
            else:
                pause["seconds"] = 0
                print(f"{time.strftime('%H:%M:%S')} traduzi {len(batch)} falas em {time.time() - started:.1f}s", flush=True)
                os.makedirs(os.path.dirname(TRANSLATIONS), exist_ok=True)
                with open(TRANSLATIONS, "a", encoding="utf-8") as fh:
                    for item, result in zip(batch, out):
                        translations[source, target, item] = result
                        fh.write(json.dumps([source, target, item, result], ensure_ascii=False) + "\n")
        if (source, target, text) not in translations:
            raise Paused(pause["reason"], pause["until"])
        result = translations[source, target, text]
    return re.sub(r"\b([Pp])alestra(s?)\b", lambda m: ("A" if m.group(1) == "P" else "a") + "ula" + m.group(2), result)


def ffmpeg(src, dst, filt):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af", filt, "-ac", "1", "-ar", "24000",
                    "-c:a", "pcm_s16le", "-map_metadata", "-1", dst], check=True)


def synthesize(text, voice, rate, tmp):
    txt, mp3, wav = (os.path.join(tmp, name) for name in ("fala.txt", "fala.mp3", "fala.wav"))
    with open(txt, "w", encoding="utf-8") as fh:
        fh.write(text)
    error = ""
    for attempt in range(3):
        result = subprocess.run(["edge-tts", "--voice", voice, f"--rate={rate}", "--file", txt, "--write-media", mp3],
                                capture_output=True, text=True)
        if result.returncode == 0 and os.path.isfile(mp3) and os.path.getsize(mp3) > 0:
            ffmpeg(mp3, wav, TRIM)
            with open(wav, "rb") as fh:
                return fh.read()
        error = ((result.stderr or result.stdout).strip().splitlines() or [""])[-1]
        time.sleep(1 + attempt)
    raise RuntimeError(f"o edge-tts falhou ({error})")


def seconds(audio):
    with wave.open(io.BytesIO(audio), "rb") as fh:
        return fh.getnframes() / fh.getframerate()


def speak(req):
    text = " ".join(str(req.get("text", "")).split())[:1000]
    if not text:
        raise ValueError("texto vazio")
    voice = req.get("voice") if req.get("voice") in VOICES else VOICES[0]
    rate = str(req.get("rate") or "+0%")
    source = str(req.get("source") or "auto")
    target = str(req.get("target") or "pt")
    ahead = [" ".join(str(item).split())[:1000] for item in req.get("ahead") or []]
    key = (text, voice, rate, source, target, bool(req.get("translate", True)))
    with cache_lock:
        hit = cache.get(key)
        if hit:
            cache.move_to_end(key)
    with tempfile.TemporaryDirectory(prefix="dublagem-") as tmp:
        if hit:
            spoken, audio = hit
        else:
            spoken = translate(text, ahead, source, target) if key[-1] else text
            audio = synthesize(spoken, voice, rate, tmp)
            with cache_lock:
                cache[key] = (spoken, audio)
                while len(cache) > CACHE_SIZE:
                    cache.popitem(last=False)
        base = min(max(float(req.get("base_tempo") or 1.0), 0.5), 3.0)
        tempo = base
        if req.get("max_seconds"):
            tempo = min(max(base, seconds(audio) / max(float(req["max_seconds"]), 0.3)), base * MAX_TEMPO)
        if abs(tempo - 1.0) > 0.01:
            src, dst = os.path.join(tmp, "base.wav"), os.path.join(tmp, "tempo.wav")
            with open(src, "wb") as fh:
                fh.write(audio)
            ffmpeg(src, dst, f"atempo={tempo:.4f}")
            with open(dst, "rb") as fh:
                audio = fh.read()
    return {"text": spoken, "tempo": round(tempo, 3), "duration": round(seconds(audio), 3),
            "cached": bool(hit), "audio": base64.b64encode(audio).decode()}


def roots():
    return [os.path.realpath(folder) for folder in quest.get("pastas", [])]


def places():
    home = os.path.realpath(os.path.expanduser("~"))
    user = os.path.basename(home)
    found = [home]
    for base in (f"/run/media/{user}", f"/media/{user}", "/media", "/mnt"):
        try:
            with os.scandir(base) as entries:
                found += [entry.path for entry in entries
                          if entry.name != user and readable(entry.name) and os.path.ismount(entry.path)]
        except OSError:
            pass
    result = []
    for path in found:
        real = os.path.realpath(path)
        if real not in result and os.path.isdir(real):
            result.append(real)
    return result


def place_label(real):
    if real == os.path.realpath(os.path.expanduser("~")):
        return "Pasta pessoal"
    if os.path.isdir(os.path.join(real, "Windows")) and os.path.isdir(os.path.join(real, "Users")):
        return "Disco do Windows"
    return os.path.basename(real) or real


def label(root):
    parent, name = os.path.split(root.rstrip(os.sep))
    return f"{os.path.basename(parent)} › {name}" if os.path.basename(parent) else (name or root)


def within(path, bases):
    real = os.path.realpath(path) if path else ""
    for base in bases:
        if real == base or real.startswith(base.rstrip(os.sep) + os.sep):
            if not any(part.startswith(".") for part in os.path.relpath(real, base).split(os.sep) if part != "."):
                return real
    return None


def inside(path):
    return within(path, roots())


def natural(text):
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", text)]


def readable(name):
    try:
        name.encode("utf-8")
        return not name.startswith(".") and name.lower() not in SKIP
    except UnicodeEncodeError:
        return False


def folders(path):
    if not path:
        return {"pastas": [{"nome": label(root), "caminho": root} for root in roots() if os.path.isdir(root)]}
    real = inside(path)
    if not real or not os.path.isdir(real):
        raise LookupError("esta pasta não está entre as pastas dos cursos")
    names, videos = [], 0
    with os.scandir(real) as entries:
        for entry in entries:
            if not readable(entry.name):
                continue
            if entry.is_dir() and inside(entry.path):
                names.append(entry.name)
            elif entry.name.lower().endswith(VIDEOS):
                videos += 1
    return {"nome": os.path.basename(real), "caminho": real, "pai": "" if real in roots() else os.path.dirname(real),
            "videos": videos, "pastas": [{"nome": name, "caminho": os.path.join(real, name)} for name in sorted(names, key=natural)]}


def browse_places(path):
    bases, pinned = places(), roots()
    if not path:
        return {"lugares": [{"nome": place_label(base), "caminho": base, "fixada": base in pinned} for base in bases]}
    real = within(path, bases)
    if not real or not os.path.isdir(real):
        raise LookupError("esta pasta não pode ser aberta pelo Quest")
    names, videos = [], 0
    try:
        with os.scandir(real) as entries:
            for entry in entries:
                try:
                    if not readable(entry.name):
                        continue
                    if entry.is_dir() and within(entry.path, bases):
                        names.append(entry.name)
                    elif entry.name.lower().endswith(VIDEOS):
                        videos += 1
                except OSError:
                    continue
    except PermissionError:
        raise LookupError("o PC não deixa ler esta pasta")
    return {"nome": place_label(real) if real in bases else os.path.basename(real), "caminho": real,
            "pai": "" if real in bases else os.path.dirname(real), "videos": videos, "fixada": real in pinned,
            "pastas": [{"nome": name, "caminho": os.path.join(real, name)} for name in sorted(names, key=natural)]}


def save_quest():
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    temp = CONFIG + ".tmp"
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        json.dump(quest, fh, ensure_ascii=False, indent=2)
    os.replace(temp, CONFIG)


def pin(path):
    real = within(path, places())
    if not real or not os.path.isdir(real):
        raise LookupError("esta pasta não pode ser fixada")
    with config_lock:
        if real not in roots():
            quest["pastas"] = quest.get("pastas", []) + [real]
            save_quest()
    print(f"{time.strftime('%H:%M:%S')} pasta fixada pelo Quest: {real}", flush=True)
    return folders("")


def unpin(path):
    real = os.path.realpath(path) if path else ""
    with config_lock:
        left = [folder for folder in quest.get("pastas", []) if os.path.realpath(folder) != real]
        if len(left) == len(quest.get("pastas", [])):
            raise LookupError("esta pasta não está fixada")
        if not left:
            raise ValueError("deixe pelo menos uma pasta fixada")
        quest["pastas"] = left
        save_quest()
    print(f"{time.strftime('%H:%M:%S')} pasta desafixada pelo Quest: {real}", flush=True)
    return folders("")


def course(path):
    real = inside(path)
    if not real or not os.path.isdir(real):
        raise LookupError("esta pasta não está entre as pastas dos cursos")
    found = []
    for folder, dirs, files in os.walk(real):
        dirs[:] = [name for name in dirs if readable(name)]
        found += [os.path.relpath(os.path.join(folder, name), real).replace(os.sep, "/") for name in files
                  if readable(name) and name.lower().endswith(VIDEOS + SUBTITLES)]
    return {"nome": os.path.basename(real), "caminho": real, "arquivos": found}


def blocked(ip):
    now = time.time()
    failures[ip] = [moment for moment in failures[ip] if now - moment < 900]
    return len(failures[ip]) >= 5


def page(title, body):
    return ("<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width, initial-scale=1'><title>{title}</title><style>{STYLE}</style></head>"
            f"<body><main>{body}</main></body></html>")


def login_page(target, problem=""):
    note = f"<p class='erro'>{escape(problem)}</p>" if problem else ""
    return page("Dubla-X · código", "<h1>Dubla-X</h1><p>Digite o código de 6 números que o PC mostrou.</p>" + note +
                f"<form method='post' action='/entrar?volta={urllib.parse.quote(target)}'>"
                "<input name='codigo' inputmode='numeric' autocomplete='off' maxlength='6' autofocus required> "
                "<button>Entrar</button></form>")


def pairing_page():
    wolvic = ("<li>No Wolvic, <a href='/dubla-x.xpi'>instale a versão assinada para o Wolvic</a>.</li>"
              if os.path.isfile(XPI) else "")
    return page("Dubla-X · extensão no Quest", "<h1>Extensão no Quest</h1>"
                f"<p id='dubla-x-parear' class='erro' data-chave='{escape(quest['segredo'])}'>A extensão ainda não está "
                "conectada a este PC neste navegador.</p>"
                "<p>Para dublar a Udemy no Quest, use um navegador que aceite extensões do Chrome, como o Titanium Browser.</p>"
                "<ol><li><a class='botao' href='/dubla-x-pt-br.zip'>Baixar a extensão (ZIP)</a></li>"
                "<li>No Titanium, instale o ZIP pelas opções da Titanium Extension, ou descompacte o ZIP e use "
                "<b>Carregar sem compactação</b> em chrome://extensions.</li>"
                "<li>Volte para esta página. Ela se recarrega sozinha e se conecta a este PC assim que a extensão "
                "estiver instalada.</li>" + wolvic + "</ol>"
                "<p><a href='/'>Ir para o player das aulas baixadas</a></p>"
                "<script>setTimeout(function () { var box = document.getElementById('dubla-x-parear'), "
                "tries = Number(sessionStorage.getItem('dublax-parear') || 0); "
                "if (box && box.className !== 'ok' && tries < 60) { sessionStorage.setItem('dublax-parear', tries + 1); "
                "location.reload(); } }, 5000);</script>")


def android_zip():
    spec = importlib.util.spec_from_file_location("empacotar", os.path.join(HERE, "empacotar.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.pack("android")


class Handler(BaseHTTPRequestHandler):
    def local(self):
        return ipaddress.ip_address(self.client_address[0]).is_loopback

    def host_ok(self):
        host = (urllib.parse.urlsplit("//" + (self.headers.get("Host") or "")).hostname or "").lower()
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            name = socket.gethostname().lower()
            return host in ("localhost", name, name + ".local")

    def origin_ok(self):
        origin = self.headers.get("Origin")
        return origin is None or origin.startswith(EXTENSIONS) or origin == "http://" + (self.headers.get("Host") or "")

    def keyed(self):
        if not quest or not self.host_ok():
            return False
        jar = dict(part.strip().split("=", 1) for part in (self.headers.get("Cookie") or "").split(";") if "=" in part)
        offered = self.headers.get("X-Dubla-X-Chave") or jar.get("dublax", "")
        return hmac.compare_digest(offered.encode(), quest["segredo"].encode())

    def may_dub(self):
        origin = self.headers.get("Origin")
        if self.local() and (origin is None or origin.startswith(EXTENSIONS)):
            return True
        return self.keyed() and self.origin_ok()

    def may_view(self):
        return self.keyed() and self.origin_ok() and self.headers.get("Sec-Fetch-Site", "none") in ("same-origin", "none")

    def send(self, code, body, kind, extra=()):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in extra:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def reply(self, code, payload):
        origin = self.headers.get("Origin") or ""
        extra = [("Access-Control-Allow-Origin", origin)] if origin.startswith(EXTENSIONS) else []
        self.send(code, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8",
                  extra + [("Cache-Control", "no-store")])

    def page(self, code, text):
        self.send(code, text.encode(), "text/html; charset=utf-8", [("Cache-Control", "no-store")])

    def do_OPTIONS(self):
        origin = self.headers.get("Origin") or ""
        if not origin.startswith(EXTENSIONS):
            return self.reply(403, {"error": "origem não permitida"})
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Methods", "GET, POST")
        self.send_header("Access-Control-Allow-Headers", "content-type, x-dubla-x-chave")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.end_headers()

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/status":
            if not self.may_dub():
                return self.reply(403, {"error": "não permitido"})
            return self.reply(200, {"ok": True, "voices": VOICES})
        if not quest:
            return self.reply(404, {"error": "não encontrado"})
        if not self.may_view():
            if url.path in ("/", "/dubla-x/parear") and self.host_ok():
                return self.page(401, login_page(url.path))
            return self.reply(401, {"error": "digite o código do PC primeiro"})
        where = (urllib.parse.parse_qs(url.query).get("p") or [""])[0]
        try:
            if url.path in PAGES:
                with open(os.path.join(HERE, "extensao", PAGES[url.path]), "rb") as fh:
                    return self.send(200, fh.read(), TYPES[os.path.splitext(PAGES[url.path])[1]], [("Cache-Control", "no-cache")])
            if url.path == "/api/pastas":
                return self.reply(200, folders(where))
            if url.path == "/api/curso":
                return self.reply(200, course(where))
            if url.path == "/api/lugares":
                return self.reply(200, browse_places(where))
            if url.path == "/arquivo":
                return self.stream(where)
            if url.path == "/dubla-x/parear":
                return self.page(200, pairing_page())
            if url.path == "/dubla-x-pt-br.zip":
                return self.send(200, android_zip(), TYPES[".zip"], [("Cache-Control", "no-store"),
                                 ("Content-Disposition", "attachment; filename=dubla-x-pt-br.zip")])
            if url.path == "/dubla-x.xpi" and os.path.isfile(XPI):
                with open(XPI, "rb") as fh:
                    return self.send(200, fh.read(), TYPES[".xpi"],
                                     [("Content-Disposition", "attachment; filename=dubla-x-pt-br.xpi")])
        except LookupError as exc:
            return self.reply(403, {"error": str(exc)})
        return self.reply(404, {"error": "não encontrado"})

    def stream(self, where):
        real = inside(where)
        if not real or not os.path.isfile(real) or not real.lower().endswith(VIDEOS + SUBTITLES):
            raise LookupError("este arquivo não está entre as pastas dos cursos")
        size = os.path.getsize(real)
        start, end, partial = 0, size - 1, False
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", (self.headers.get("Range") or "").strip())
        if match and (match.group(1) or match.group(2)):
            partial = True
            if match.group(1):
                start = int(match.group(1))
                end = min(int(match.group(2)), size - 1) if match.group(2) else size - 1
            else:
                start = max(0, size - int(match.group(2)))
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", TYPES.get(os.path.splitext(real)[1].lower(), "application/octet-stream"))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "private, max-age=3600")
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with open(real, "rb") as fh:
            fh.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = fh.read(min(left, 1 << 18))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def login(self):
        ip = self.client_address[0]
        target = (urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("volta") or ["/"])[0]
        if not target.startswith("/") or target.startswith("//"):
            target = "/"
        if not quest or not self.host_ok() or not self.origin_ok():
            return self.reply(403, {"error": "não permitido"})
        if blocked(ip):
            return self.page(429, login_page(target, "Muitos códigos errados. Espere 15 minutos e tente de novo."))
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= 1024:
            return self.reply(413, {"error": "pedido grande demais"})
        code = (urllib.parse.parse_qs(self.rfile.read(length).decode(errors="replace")).get("codigo") or [""])[0].strip()
        if not hmac.compare_digest(code.encode(), quest["codigo"].encode()):
            failures[ip].append(time.time())
            print(f"{time.strftime('%H:%M:%S')} código errado vindo de {ip}", flush=True)
            return self.page(401, login_page(target, "Código errado. Confira o código no PC."))
        failures.pop(ip, None)
        print(f"{time.strftime('%H:%M:%S')} {ip} entrou com o código", flush=True)
        self.send_response(303)
        self.send_header("Set-Cookie", f"dublax={quest['segredo']}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict")
        self.send_header("Location", target)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def change_pins(self, path):
        if not quest or not self.may_view():
            return self.reply(401, {"error": "digite o código do PC primeiro"})
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= 4096:
            return self.reply(413, {"error": "pedido grande demais"})
        try:
            body = json.loads(self.rfile.read(length))
        except ValueError:
            return self.reply(400, {"error": "pedido inválido"})
        where = body.get("caminho") if isinstance(body, dict) else None
        if not isinstance(where, str) or not where:
            return self.reply(400, {"error": "diga a pasta"})
        try:
            return self.reply(200, pin(where) if path == "/api/fixar" else unpin(where))
        except LookupError as exc:
            return self.reply(403, {"error": str(exc)})
        except ValueError as exc:
            return self.reply(409, {"error": str(exc)})

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/entrar":
            return self.login()
        if path in ("/api/fixar", "/api/desafixar"):
            return self.change_pins(path)
        if path != "/speak" or not self.may_dub():
            return self.reply(403, {"error": "não permitido"})
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= 65536:
            return self.reply(413, {"error": "pedido grande demais"})
        started = time.time()
        try:
            result = speak(json.loads(self.rfile.read(length)))
        except Paused as exc:
            return self.reply(503, {"error": str(exc), "retry_after": exc.retry_after})
        except Exception as exc:
            print(f"{time.strftime('%H:%M:%S')} erro: {exc}", flush=True)
            return self.reply(502, {"error": str(exc)})
        print(f"{time.strftime('%H:%M:%S')} {result['duration']:.1f}s x{result['tempo']:.2f} "
              f"{'cache' if result['cached'] else f'{time.time() - started:.1f}s'} {result['text'][:70]}", flush=True)
        self.reply(200, result)

    def log_message(self, *args):
        pass


def load_quest():
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        print(f"Não consegui ler {CONFIG} ({exc}); o modo Quest fica desligado", flush=True)
        return {}
    if (isinstance(data.get("pastas"), list) and data["pastas"] and re.fullmatch(r"\d{6}", str(data.get("codigo")))
            and len(str(data.get("segredo") or "")) >= 20):
        return data
    print(f"{CONFIG} está incompleto; o modo Quest fica desligado", flush=True)
    return {}


def lan_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("8.8.8.8", 53))
            return probe.getsockname()[0]
        except OSError:
            return socket.gethostname()


def configure(args):
    if args == ["--sem-quest"]:
        if os.path.exists(CONFIG):
            os.remove(CONFIG)
        subprocess.run(["systemctl", "--user", "restart", "dubla-x-pt-br"], check=False)
        print("Modo Quest desligado: o servidor volta a atender só este computador.")
        return
    if not args or args[0] != "--quest":
        sys.exit("Uso:\n"
                 "  servidor.py --quest PASTA [PASTA...]   liga o modo Quest com as pastas dos cursos\n"
                 "  servidor.py --quest                    mostra o endereço e o código\n"
                 "  servidor.py --quest --novo-codigo      troca o código e desconecta os aparelhos\n"
                 "  servidor.py --sem-quest                desliga o modo Quest")
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    before = json.dumps(data, sort_keys=True)
    rest = [arg for arg in args[1:] if arg != "--novo-codigo"]
    if "--novo-codigo" in args:
        data.pop("codigo", None)
        data.pop("segredo", None)
    if rest:
        data["pastas"] = []
        for folder in rest:
            real = os.path.realpath(os.path.expanduser(folder))
            if not os.path.isdir(real):
                sys.exit(f"Não achei a pasta {folder}")
            data["pastas"].append(real)
    if not data.get("pastas"):
        sys.exit('Diga as pastas dos cursos, por exemplo:\n  python3 servidor.py --quest "/media/cursos"')
    data.setdefault("codigo", f"{secrets.randbelow(10 ** 6):06d}")
    data.setdefault("segredo", secrets.token_urlsafe(32))
    if json.dumps(data, sort_keys=True) != before:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with os.fdopen(os.open(CONFIG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.chmod(CONFIG, 0o600)
        if subprocess.run(["systemctl", "--user", "restart", "dubla-x-pt-br"], check=False).returncode:
            print("Reinicie o servidor do Dubla-X para a mudança valer.")
    print(f"Modo Quest ligado. No navegador do Quest, abra http://{lan_address()}:{PORT} e digite o código {data['codigo']}.")
    print(f"Para dublar a Udemy no Quest com a extensão, abra http://{lan_address()}:{PORT}/dubla-x/parear")
    print("Pastas dos cursos:")
    for folder in data["pastas"]:
        print("  " + folder)


def main():
    if len(sys.argv) > 1:
        return configure(sys.argv[1:])
    missing = [cmd for cmd in ("edge-tts", "ffmpeg") if not any(
        os.access(os.path.join(d, cmd), os.X_OK) for d in os.environ["PATH"].split(os.pathsep))]
    if missing:
        sys.exit("Faltam os comandos: " + ", ".join(missing))
    quest.update(load_quest())
    try:
        server = ThreadingHTTPServer(("0.0.0.0" if quest else "127.0.0.1", PORT), Handler)
    except OSError as exc:
        sys.exit(f"Não consegui abrir a porta {PORT}: {exc}. O servidor já está rodando?")
    if os.path.isfile(TRANSLATIONS):
        with open(TRANSLATIONS, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    source, target, text, result = json.loads(line)
                    translations[source, target, text] = result
                except (ValueError, TypeError):
                    pass
    server.daemon_threads = True
    print(f"Servidor do Dubla-X em http://127.0.0.1:{PORT}, com {len(translations)} traduções guardadas "
          "(Ctrl+C para parar)", flush=True)
    if quest:
        print(f"Modo Quest ligado: no Quest, abra http://{lan_address()}:{PORT} e digite o código {quest['codigo']}",
              flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
