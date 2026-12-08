#!/usr/bin/env python3
"""Monta a extensão do Dubla-X para os navegadores do Meta Quest.

  python3 empacotar.py             monta dist/dubla-x-pt-br-android.zip, para navegadores Chromium de Android
                                   que aceitam extensões (Titanium Browser, Vivaldi), e
                                   dist/dubla-x-pt-br-firefox.zip, para o Wolvic e o Firefox
  python3 empacotar.py --assinar   também assina a versão do Firefox na Mozilla, gerando dist/dubla-x-pt-br.xpi
                                   (precisa das chaves em AMO_JWT_ISSUER e AMO_JWT_SECRET)

No modo Quest, o servidor monta o pacote de Android sozinho e oferece ele em /dubla-x/parear.
Os dois pacotes trazem o parear.js, que liga a extensão ao servidor do PC pela rede de casa.
"""
import glob
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "extensao")
DIST = os.path.join(HERE, "dist")
XPI = os.path.join(DIST, "dubla-x-pt-br.xpi")
ID = "dubla-x-pt-br@igoth.github.io"
KINDS = ("android", "firefox")


def manifest(kind):
    with open(os.path.join(SOURCE, "manifest.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    data["host_permissions"].append("http://*/*")
    data["content_scripts"].append({"matches": ["http://*/dubla-x/parear*"], "js": ["parear.js"], "run_at": "document_idle"})
    data["action"]["default_title"] = "Dubla-X: abrir o player das aulas do PC"
    if kind == "firefox":
        data.pop("minimum_chrome_version", None)
        data["background"] = {"scripts": ["background.js"]}
        data["browser_specific_settings"] = {"gecko": {
            "id": ID, "strict_min_version": "128.0", "data_collection_permissions": {"required": ["websiteContent"]}}}
    return data


def files(kind):
    found = {}
    for name in sorted(os.listdir(SOURCE)):
        path = os.path.join(SOURCE, name)
        if os.path.isfile(path) and not name.startswith(".") and name != "manifest.json":
            with open(path, "rb") as fh:
                found[name] = fh.read()
    found["manifest.json"] = (json.dumps(manifest(kind), ensure_ascii=False, indent=2) + "\n").encode()
    return found


def pack(kind):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in sorted(files(kind).items()):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, body, zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def build(kind):
    folder = os.path.join(DIST, kind)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    for name, body in files(kind).items():
        with open(os.path.join(folder, name), "wb") as fh:
            fh.write(body)
    target = os.path.join(DIST, f"dubla-x-pt-br-{kind}.zip")
    with open(target, "wb") as fh:
        fh.write(pack(kind))
    print(f"Montei {target} (versão {manifest(kind)['version']})")


def sign():
    issuer, secret = os.environ.get("AMO_JWT_ISSUER"), os.environ.get("AMO_JWT_SECRET")
    if not issuer or not secret:
        sys.exit("Para assinar, defina AMO_JWT_ISSUER e AMO_JWT_SECRET com as chaves criadas em "
                 "https://addons.mozilla.org/developers/addon/api/key/")
    artifacts = os.path.join(DIST, "assinadas")
    env = dict(os.environ, WEB_EXT_API_KEY=issuer, WEB_EXT_API_SECRET=secret)
    subprocess.run(["npx", "--yes", "web-ext@8", "sign", "--channel=unlisted", "--source-dir", os.path.join(DIST, "firefox"),
                    "--artifacts-dir", artifacts], check=True, env=env)
    signed = max(glob.glob(os.path.join(artifacts, "*.xpi")), key=os.path.getmtime)
    shutil.copyfile(signed, XPI)
    print(f"Extensão assinada em {XPI}. No modo Quest, o servidor oferece ela em /dubla-x/parear.")


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--assinar"]):
        sys.exit(__doc__)
    for kind in KINDS:
        build(kind)
    if sys.argv[1:] == ["--assinar"]:
        sign()
