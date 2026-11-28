#!/usr/bin/env python3
"""Cria com o Whisper a legenda das aulas baixadas que não têm legenda.

A legenda nova fica ao lado do vídeo, com o nome dele e o idioma falado
(aula.mp4 vira aula.en.srt), e o player do Dubla-X passa a dublar a aula.
Aulas faladas em português ficam de fora, porque não precisam de dublagem.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time

VIDEO = re.compile(r"\.(mp4|m4v|webm|mkv|mov)$", re.I)
SUBTITLE = re.compile(r"\.(srt|vtt)$", re.I)
TAG = re.compile(r"[^\W\d_]+([ ._-][^\W\d_]+)?")
DUBBED = re.compile(r"\.ptbr$", re.I)
PROMPTS = {"en": "Hello, and welcome back. In this lecture, we're going to learn something new."}


def stem(name):
    return name.rsplit(".", 1)[0]


def natural(text):
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", text)]


def clock(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}"


def without_subtitles(root):
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted((d for d in dirs if not d.startswith(".")), key=natural)
        files = [f for f in files if not f.startswith(".")]
        videos = [stem(f) for f in files if VIDEO.search(f)]
        covered = set()
        for name in (stem(f) for f in files if SUBTITLE.search(f)):
            owners = [base for base in videos if name == base or (name.startswith(base) and name[len(base)] in " ._-")]
            if not owners:
                continue
            owner = max(owners, key=len)
            tag = name[len(owner) + 1:]
            if not tag or TAG.fullmatch(tag):
                covered.add(owner)
        for name in sorted((f for f in files if VIDEO.search(f)), key=natural):
            if stem(name) not in covered and not DUBBED.search(stem(name)):
                yield os.path.join(folder, name)


def duration(path):
    result = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                            capture_output=True, text=True)
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


def load_whisper():
    try:
        import whisper
        return whisper
    except ImportError:
        if os.environ.get("DUBLA_X_WHISPER"):
            sys.exit("Este Python não tem o Whisper. Instale com: pipx install openai-whisper")
    command = shutil.which("whisper") or os.path.expanduser("~/.local/bin/whisper")
    try:
        with open(command, "rb") as file:
            first = file.readline().decode(errors="replace").strip()
    except OSError:
        sys.exit("Não achei o Whisper. Instale com: pipx install openai-whisper")
    python = first[2:].strip() if first.startswith("#!") else ""
    if not os.access(python, os.X_OK):
        sys.exit(f"Não achei o Python do Whisper em {command}. Instale com: pipx install openai-whisper")
    os.environ["DUBLA_X_WHISPER"] = "1"
    os.execv(python, [python, "-I", os.path.abspath(__file__), *sys.argv[1:]])


def sentences(segments):
    cues = []
    for segment in segments:
        words = segment.get("words") or []
        if not words:
            cues.append((segment["start"], segment["end"], " ".join(segment["text"].split())))
            continue
        current = []
        for word in words:
            current.append(word)
            text = " ".join("".join(w["word"] for w in current).split())
            seconds = word["end"] - current[0]["start"]
            if (re.search(r"[.?!][\"')\]]*$", text) and len(text) >= 20) or (text.endswith(",") and (seconds > 12 or len(text) > 180)) or seconds > 25:
                cues.append((current[0]["start"], word["end"], text))
                current = []
        if current:
            cues.append((current[0]["start"], current[-1]["end"], " ".join("".join(w["word"] for w in current).split())))
    return [cue for cue in cues if cue[2]]


def stamp(seconds):
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def write(path, language, cues):
    folder, name = os.path.split(path)
    target = os.path.join(folder, f"{stem(name)}.{language}.srt")
    temporary = os.path.join(folder, f".{stem(name)}.{language}.srt.tmp")
    with open(temporary, "w", encoding="utf-8") as file:
        for index, (start, end, text) in enumerate(cues, 1):
            file.write(f"{index}\n{stamp(start)} --> {stamp(end)}\n{text}\n\n")
    os.replace(temporary, target)
    return target


def main():
    parser = argparse.ArgumentParser(description="Cria com o Whisper a legenda .srt das aulas que não têm legenda.")
    parser.add_argument("pastas", nargs="+", help="pastas dos cursos (pode ser a pasta com vários cursos)")
    parser.add_argument("--modelo", default="turbo", help="modelo do Whisper: tiny, base, small, medium, turbo ou large (padrão: turbo)")
    parser.add_argument("--idioma", help="idioma falado, por exemplo en; sem isso o Whisper descobre sozinho e pula as aulas em português")
    parser.add_argument("--threads", type=int, default=max(1, (os.cpu_count() or 2) // 2), help="threads da CPU (padrão: metade das CPUs)")
    parser.add_argument("--so-listar", action="store_true", help="só mostra as aulas sem legenda e o tempo total, sem transcrever")
    args = parser.parse_args()
    whisper = None if args.so_listar else load_whisper()

    pending = [path for root in args.pastas for path in without_subtitles(os.path.abspath(root))]
    lengths = {path: duration(path) for path in pending}
    left = sum(lengths.values())
    print(f"{len(pending)} aulas sem legenda, {clock(left)} de vídeo", flush=True)
    if args.so_listar:
        for path in pending:
            print(f"  {clock(lengths[path])}  {path}")
        return
    if not pending:
        return
    import torch
    torch.set_num_threads(args.threads)
    try:
        os.nice(10)
    except (AttributeError, OSError):
        pass
    print(f"Carregando o Whisper {args.modelo} ({args.threads} threads)…", flush=True)
    model = whisper.load_model(args.modelo, device="cpu")
    heard = spent = 0.0
    for number, path in enumerate(pending, 1):
        began = time.time()
        prefix = f"[{number}/{len(pending)}]"
        left -= lengths[path]
        try:
            audio = whisper.load_audio(path)
        except Exception as error:
            print(f"{prefix} não consegui ler o áudio ({error}): {path}", flush=True)
            continue
        language = args.idioma
        if not language:
            mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(audio), model.dims.n_mels).to(model.device)
            probabilities = model.detect_language(mel)[1]
            language = max(probabilities, key=probabilities.get)
            if language == "pt":
                print(f"{prefix} já está em português, pulei: {path}", flush=True)
                continue
        prompt = PROMPTS.get(language)
        result = model.transcribe(audio, language=language, fp16=False, verbose=None, condition_on_previous_text=False,
                                  initial_prompt=prompt, carry_initial_prompt=bool(prompt), word_timestamps=True)
        cues = sentences(result["segments"])
        heard += lengths[path]
        spent += time.time() - began
        eta = clock(left * spent / heard) if heard else "?"
        if not cues:
            print(f"{prefix} sem fala, nada gravado: {path}", flush=True)
            continue
        target = write(path, language, cues)
        print(f"{prefix} {target} ({len(cues)} falas; {clock(lengths[path])} de aula em {clock(time.time() - began)}; "
              f"faltam uns {eta})", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nParado. Rode de novo para continuar: as aulas que já ganharam legenda ficam de fora.")
