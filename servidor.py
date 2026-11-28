#!/usr/bin/env python3
"""Servidor local da dublagem pt-BR ao vivo (usado pela extensão da Udemy).

Recebe o texto de uma legenda, traduz com o Google, gera a fala com o edge-tts
(as mesmas vozes do dub_ptbr) e devolve um WAV já no ritmo pedido pela extensão.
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
VOICES = ["pt-BR-AntonioNeural", "pt-BR-FranciscaNeural", "pt-BR-ThalitaMultilingualNeural"]
TRIM = ("silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05,areverse,"
        "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.15,areverse")

os.environ["PATH"] = os.path.expanduser("~/.local/bin") + os.pathsep + os.environ.get("PATH", "")
cache = collections.OrderedDict()
cache_lock = threading.Lock()


def translate(text, source, target):
    query = urllib.parse.urlencode({"client": "gtx", "sl": source, "tl": target, "dt": "t", "q": text})
    error = "resposta vazia"
    for attempt in range(3):
        try:
            with urllib.request.urlopen("https://translate.googleapis.com/translate_a/single?" + query, timeout=10) as resp:
                data = json.load(resp)
            out = " ".join("".join(part[0] for part in data[0] if part and part[0]).split())
            if out:
                return re.sub(r"\b([Pp])alestra(s?)\b", lambda m: ("A" if m.group(1) == "P" else "a") + "ula" + m.group(2), out)
        except Exception as exc:
            error = exc
        time.sleep(1 + attempt)
    raise RuntimeError(f"a tradução falhou ({error})")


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
    key = (text, voice, rate, source, target, bool(req.get("translate", True)))
    with cache_lock:
        hit = cache.get(key)
        if hit:
            cache.move_to_end(key)
    with tempfile.TemporaryDirectory(prefix="dublagem-") as tmp:
        if hit:
            spoken, audio = hit
        else:
            spoken = translate(text, source, target) if key[-1] else text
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
    server.daemon_threads = True
    print(f"Servidor da dublagem em http://127.0.0.1:{PORT} (Ctrl+C para parar)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
