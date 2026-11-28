#!/usr/bin/env python3
"""Servidor local do Dubla-X pt-BR, a extensão que dubla aulas ao vivo a partir das legendas.

Recebe o texto de uma legenda, traduz com o Google, gera a fala com o edge-tts
e devolve um WAV já no ritmo pedido pela extensão.
Só aceita conexões da própria máquina e pedidos vindos de extensões do Chrome."""
import base64
import collections
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import wave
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

os.environ["PATH"] = os.path.expanduser("~/.local/bin") + os.pathsep + os.environ.get("PATH", "")
cache = collections.OrderedDict()
cache_lock = threading.Lock()
translations = {}
translate_lock = threading.Lock()
pause = {"until": 0.0, "seconds": 0, "reason": ""}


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


class Handler(BaseHTTPRequestHandler):
    def allowed(self):
        origin = self.headers.get("Origin")
        return origin is None or origin.startswith("chrome-extension://")

    def reply(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if self.headers.get("Origin") and self.allowed():
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        if not self.allowed():
            return self.reply(403, {"error": "origem não permitida"})
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
        self.send_header("Access-Control-Allow-Methods", "GET, POST")
        self.send_header("Access-Control-Allow-Headers", "content-type")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.end_headers()

    def do_GET(self):
        if self.path != "/status" or not self.allowed():
            return self.reply(404, {"error": "não encontrado"})
        self.reply(200, {"ok": True, "voices": VOICES})

    def do_POST(self):
        if self.path != "/speak" or not self.allowed():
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


def main():
    missing = [cmd for cmd in ("edge-tts", "ffmpeg") if not any(
        os.access(os.path.join(d, cmd), os.X_OK) for d in os.environ["PATH"].split(os.pathsep))]
    if missing:
        sys.exit("Faltam os comandos: " + ", ".join(missing))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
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
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
