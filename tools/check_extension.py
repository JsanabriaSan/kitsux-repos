#!/usr/bin/env python3
"""
Comprueba un APK de extension de KitsuX / Aniyomi / Mihon antes de instalarlo
o de publicarlo en un repo.

Uso:
    python check_extension.py <apk|carpeta> [...] [opciones]

Opciones:
    --repo DIR        comprueba ademas que repo.json e index.min.json cuadren
    --url URL         comprueba esta URL (repetible); ver la nota de abajo
    --offline         no toca la red
    --strict          devuelve 1 tambien con avisos informativos
    --build-tools RUTA

Que revisa:
    1. Lo que mira el loader de la app, que rechaza en silencio: la marca
       <uses-feature>, el rango de extensions-lib de su tipo, la clase declarada
       en el manifest y que esa clase **exista** en el dex, y la firma.
    2. Que el APK no empaquete las clases del host. Es el error de poner
       `implementation` donde va `compileOnly`, y se paga con un LinkageError
       en runtime, no al compilar.
    3. Las URLs completas que lleva dentro: codigo, content-type, soporte de
       Range y, en los videos, si traen pista de audio.
    4. Con --repo: huella, nombre del APK, versionCode y version del indice.

Nota sobre las URLs: Kotlin compila `"$baseUrl/x/$y"` como concatenacion, asi
que en el dex quedan **trozos** ("https://host", "/x/") y no la URL final. El
script comprueba las que estan completas y lista los trozos sin intentar
adivinar. Las URLs de medios conviene pasarlas a mano con --url.

Requisitos: Python 3.8+, Java y Android SDK build-tools (aapt2 + apksigner).
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_index import (  # noqa: E402
    LIB_RANGE,
    find_build_tools,
    read_badging,
    read_fingerprint,
    read_meta_data,
)

UA = "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Mobile Safari/537.36"

# Clases que las aporta el host. Si alguna esta DEFINIDA en el APK, se compilo
# con `implementation` en vez de `compileOnly`.
CLASES_DEL_HOST = (
    "Leu/kanade/tachiyomi/source/online/HttpSource;",
    "Leu/kanade/tachiyomi/source/model/SMangaImpl;",
    "Leu/kanade/tachiyomi/animesource/online/AnimeHttpSource;",
    "Leu/kanade/tachiyomi/animesource/model/SAnimeImpl;",
    "Leu/kanade/tachiyomi/network/NetworkHelper;",
)

URL_RUIDO = ("schemas.android.com", "www.w3.org", "xml.org", "java.sun.com", "json-schema.org")

# ----------------------------------------------------------------- lectura dex


def _uleb128(data: bytes, pos: int) -> tuple[int, int]:
    valor = desplazamiento = 0
    while True:
        byte = data[pos]
        pos += 1
        valor |= (byte & 0x7F) << desplazamiento
        if not byte & 0x80:
            return valor, pos
        desplazamiento += 7


def leer_dex(data: bytes) -> tuple[set[str], list[str]]:
    """Devuelve (descriptores de las clases DEFINIDAS, todas las cadenas).

    Se lee la seccion class_defs de verdad en vez de buscar texto a pelo: una
    clase del host aparece como *referencia* en cualquier extension que herede
    de ella, asi que buscar su nombre daria un falso positivo.
    """
    (
        string_ids_size, string_ids_off,
        type_ids_size, type_ids_off,
    ) = struct.unpack_from("<IIII", data, 56)
    class_defs_size, class_defs_off = struct.unpack_from("<II", data, 96)

    cadenas: list[str] = []
    for i in range(string_ids_size):
        (off,) = struct.unpack_from("<I", data, string_ids_off + 4 * i)
        largo, pos = _uleb128(data, off)
        cadenas.append(data[pos:pos + largo].decode("utf-8", "replace"))

    tipos = [
        cadenas[struct.unpack_from("<I", data, type_ids_off + 4 * i)[0]]
        for i in range(type_ids_size)
    ]

    definidas = {
        tipos[struct.unpack_from("<I", data, class_defs_off + 32 * i)[0]]
        for i in range(class_defs_size)
    }
    return definidas, cadenas


def leer_apk(apk: Path) -> tuple[set[str], list[str]]:
    definidas: set[str] = set()
    cadenas: list[str] = []
    with zipfile.ZipFile(apk) as zf:
        for nombre in zf.namelist():
            if re.fullmatch(r"classes\d*\.dex", nombre):
                d, c = leer_dex(zf.read(nombre))
                definidas |= d
                cadenas += c
    return definidas, cadenas


def a_descriptor(clase: str) -> str:
    return "L" + clase.replace(".", "/") + ";"


# ------------------------------------------------------------------------- red


def pedir(url: str, rango: str) -> tuple[int, str, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Range": rango})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.headers.get("Content-Type", "") or "", r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", "") or "", b""
    except Exception as e:  # DNS, TLS, timeout...
        return -1, str(e)[:60], b""


def tiene_audio(url: str, cabeza: bytes) -> bool | None:
    """True/False, o None si no se pudo decidir."""
    if b"mp4a" in cabeza or b"soun" in cabeza or b"Opus" in cabeza or b"vorbis" in cabeza:
        return True
    # En un MP4 sin faststart el moov esta al final: mirar tambien la cola.
    estado, _, cola = pedir(url, "bytes=-262144")
    if estado not in (200, 206) or not cola:
        return None
    if b"mp4a" in cola or b"soun" in cola or b"Opus" in cola or b"vorbis" in cola:
        return True
    return False if b"avc1" in cabeza or b"avc1" in cola else None


def comprobar_url(url: str) -> tuple[bool, str]:
    estado, tipo, cuerpo = pedir(url, "bytes=0-262143")
    if estado == -1:
        return False, f"sin respuesta ({tipo})"
    if estado >= 400:
        return False, f"HTTP {estado}"
    detalle = f"HTTP {estado} {tipo.split(';')[0] or '?'}"
    if estado != 206:
        detalle += ", sin Range"
    if tipo.startswith("video/"):
        audio = tiene_audio(url, cuerpo)
        if audio is False:
            return False, detalle + ", SIN PISTA DE AUDIO"
        detalle += ", con audio" if audio else ", audio indeterminado"
    return True, detalle


# ----------------------------------------------------------------------- APK


def revisar(
    apk: Path, aapt2: Path, apksigner_jar: Path, args,
) -> tuple[list[str], list[str], list[str], dict]:
    problemas: list[str] = []
    avisos: list[str] = []
    datos: list[str] = []      # informativo: no cuenta para --strict
    info: dict = {}

    b = read_badging(aapt2, apk)
    meta = read_meta_data(aapt2, apk)
    pkg = b.get("pkg") or ""
    info["pkg"] = pkg
    info["code"] = int(b.get("code") or 0)
    info["version"] = b.get("version", "")

    # --- 1. la marca y el tipo
    if "tachiyomi.animeextension" in b["features"]:
        tipo = "anime"
    elif "tachiyomi.extension" in b["features"]:
        tipo = "manga"
    else:
        problemas.append(
            "sin <uses-feature> de extension: isPackageAnExtension() devuelve false "
            "y la app no lo vera nunca"
        )
        return problemas, avisos, datos, info
    info["tipo"] = tipo
    prefijo = "tachiyomi.animeextension" if tipo == "anime" else "tachiyomi.extension"

    # --- 1b. el rango de extensions-lib de SU tipo
    try:
        lib = float(info["version"].rsplit(".", 1)[0])
    except ValueError:
        lib = -1.0
    lo, hi = LIB_RANGE[tipo]
    info["lib"] = lib
    if not lo <= lib <= hi:
        problemas.append(
            f"versionName '{info['version']}' -> lib {lib}, fuera de {lo}..{hi} "
            f"({tipo}); el loader lo descarta con un warning en logcat y nada en pantalla"
        )

    # --- 1c. la clase declarada, y que exista
    definidas, cadenas = leer_apk(apk)
    declaradas = [c.strip() for c in (meta.get(f"{prefijo}.class") or "").split(";") if c.strip()]
    if not declaradas:
        problemas.append(f"falta el <meta-data> {prefijo}.class")
    for clase in declaradas:
        completa = pkg + clase if clase.startswith(".") else clase
        if a_descriptor(completa) not in definidas:
            problemas.append(
                f"la clase declarada {completa} no esta en el dex; "
                "Class.forName() fallara al cargar"
            )
    info["clases"] = declaradas

    # --- 1d. firma e icono
    try:
        info["fingerprint"] = read_fingerprint(apksigner_jar, apk)
    except RuntimeError as e:
        problemas.append(str(e))
        info["fingerprint"] = None
    if not b["icons"]:
        avisos.append("sin icono: la app mostrara un hueco en la lista")

    nsfw = meta.get(f"{prefijo}.nsfw")
    if nsfw is None:
        avisos.append(f"sin <meta-data> {prefijo}.nsfw (se asume 0)")

    # --- 2. clases del host empaquetadas
    for descriptor in CLASES_DEL_HOST:
        if descriptor in definidas:
            problemas.append(
                f"{descriptor} viene DEFINIDA en el APK: se compilo con "
                "implementation en vez de compileOnly, y al cargar dara LinkageError"
            )

    # --- 3. URLs
    if not args.offline:
        explicitas = set(args.url or [])
        urls = {c for c in cadenas if c.startswith(("http://", "https://"))} | explicitas
        # Una URL pasada con --url se comprueba siempre, aunque sea solo el host.
        completas = sorted(
            u for u in urls
            if u in explicitas or (
                not any(r in u for r in URL_RUIDO) and u.count("/") > 2 and not u.endswith("/")
            )
        )
        trozos = sorted(urls - set(completas))
        for u in completas:
            ok, detalle = comprobar_url(u)
            if ok:
                datos.append(f"url ok    {u}  {detalle}")
            else:
                problemas.append(f"URL MAL   {u}  {detalle}")
        for u in trozos:
            datos.append(f"url base  {u}  (Kotlin la concatena en runtime, no comprobable)")

    return problemas, avisos, datos, info


def revisar_repo(repo: Path, info: dict) -> list[str]:
    problemas: list[str] = []
    meta_file = repo / "repo.json"
    index_file = repo / "index.min.json"
    if not meta_file.is_file() or not index_file.is_file():
        return [f"{repo}: falta repo.json o index.min.json"]

    huella = json.loads(meta_file.read_text(encoding="utf-8")).get("meta", {}).get("signingKeyFingerprint")
    if info.get("fingerprint") and huella != info["fingerprint"]:
        problemas.append(
            f"repo.json dice {huella} pero el APK esta firmado con {info['fingerprint']}: "
            "la app no auto-confiara en la extension"
        )

    entradas = json.loads(index_file.read_text(encoding="utf-8"))
    entrada = next((e for e in entradas if e.get("pkg") == info["pkg"]), None)
    if entrada is None:
        return problemas + [f"{info['pkg']} no esta en index.min.json: ejecuta build_index.py"]

    if entrada.get("code") != info["code"]:
        problemas.append(f"index dice code {entrada.get('code')} y el APK trae {info['code']}")
    if entrada.get("version") != info["version"]:
        problemas.append(f"index dice version {entrada.get('version')} y el APK trae {info['version']}")
    if not (repo / "apk" / (entrada.get("apk") or "")).is_file():
        problemas.append(f"el index apunta a apk/{entrada.get('apk')} y ese archivo no existe")
    if entrada.get("lang") not in ("all", "en"):
        problemas.append(
            f"lang '{entrada.get('lang')}' en el index: Explorar filtra por enabledLanguages, "
            "que por defecto es {'all', 'en', idioma del dispositivo}, asi que puede no aparecer"
        )
    if not (repo / "icon" / f"{info['pkg']}.png").is_file():
        problemas.append(f"falta icon/{info['pkg']}.png")
    return problemas


# ----------------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser(description="Comprueba APKs de extension de KitsuX")
    ap.add_argument(
        "objetivos",
        nargs="*",
        help="APKs o carpetas con APKs; si se omite, el apk/ de --repo",
    )
    ap.add_argument("--repo", default=None, help="carpeta del repo (anime/ o manga/)")
    ap.add_argument("--url", action="append", help="URL extra a comprobar (repetible)")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--build-tools", default=None)
    args = ap.parse_args()

    objetivos = list(args.objetivos)
    if not objetivos and args.repo:
        objetivos = [str(Path(args.repo) / "apk")]
    if not objetivos:
        ap.error("da un APK, una carpeta, o --repo")

    apks: list[Path] = []
    for objetivo in objetivos:
        p = Path(objetivo)
        apks += sorted(p.glob("*.apk")) if p.is_dir() else [p]
    apks = [a for a in apks if a.is_file()]
    if not apks:
        sys.exit("No encontre ningun APK.")

    bt = find_build_tools(args.build_tools)
    aapt2 = bt / ("aapt2.exe" if (bt / "aapt2.exe").exists() else "aapt2")
    apksigner_jar = bt / "lib" / "apksigner.jar"
    if not apksigner_jar.is_file():
        sys.exit(f"Falta {apksigner_jar}")
    print(f"build-tools: {bt.name}\n")

    total_problemas = total_avisos = 0
    for apk in apks:
        print(f"=== {apk.name}")
        problemas, avisos, datos, info = revisar(apk, aapt2, apksigner_jar, args)
        if args.repo:
            problemas += revisar_repo(Path(args.repo), info)

        if "tipo" in info:
            print(
                f"    {info['pkg']}  {info['tipo']}  v{info['version']} "
                f"(code {info['code']}, lib {info['lib']})"
            )
            if info.get("clases"):
                print(f"    clase: {', '.join(info['clases'])}")
            if info.get("fingerprint"):
                print(f"    firma: {info['fingerprint']}")

        for m in datos:
            print(f"    {m}")
        for m in problemas:
            print(f"  FALLO  {m}")
        for m in avisos:
            print(f"  aviso  {m}")
        if not problemas and not avisos:
            print("  OK, nada que objetar.")
        print()
        total_problemas += len(problemas)
        total_avisos += len(avisos)

    print(f"\n{len(apks)} apk(s): {total_problemas} fallo(s), {total_avisos} aviso(s)")
    if total_problemas or (args.strict and total_avisos):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
