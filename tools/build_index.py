#!/usr/bin/env python3
"""
Genera el indice de un repositorio de extensiones compatible con
KitsuX / Aniyomi / Mihon a partir de una carpeta de APKs.

Uso:
    python build_index.py <dir_repo> [--kind auto|anime|manga]
                          [--build-tools RUTA] [--name NOMBRE] [--website URL]

Estructura de entrada:
    <dir_repo>/apk/*.apk        <- pon aqui los APKs que vas a publicar

Salida:
    <dir_repo>/index.min.json   <- indice que lee la app
    <dir_repo>/icon/<pkg>.png   <- iconos extraidos de cada APK
    <dir_repo>/repo.json        <- se crea si no existe, con el fingerprint real

Requisitos: Python 3.8+, Java, y Android SDK build-tools (aapt2 + apksigner).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

# ---------------------------------------------------------------- localizar SDK

def find_build_tools(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if (p / "aapt2.exe").exists() or (p / "aapt2").exists():
            return p
        sys.exit(f"No encuentro aapt2 en {p}")

    candidates: list[Path] = []
    for var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.environ.get(var):
            candidates.append(Path(os.environ[var]))

    # local.properties del proyecto (dos niveles arriba de este script)
    local_props = Path(__file__).resolve().parents[2] / "local.properties"
    if local_props.is_file():
        for line in local_props.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith("sdk.dir="):
                candidates.append(Path(line.split("=", 1)[1].strip().replace("\\\\", "\\")))

    candidates.append(Path.home() / "AppData/Local/Android/Sdk")
    candidates.append(Path.home() / "Android/Sdk")
    candidates.append(Path.home() / "Library/Android/sdk")

    for sdk in candidates:
        bt = sdk / "build-tools"
        if not bt.is_dir():
            continue
        versions = sorted(
            (d for d in bt.iterdir() if d.is_dir() and ((d / "aapt2.exe").exists() or (d / "aapt2").exists())),
            key=lambda d: [int(x) if x.isdigit() else 0 for x in d.name.split(".")],
        )
        if versions:
            return versions[-1]

    sys.exit("No encuentro Android SDK build-tools. Pasa --build-tools <ruta>.")


def run(cmd: list[str]) -> str:
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"Fallo: {' '.join(str(c) for c in cmd)}\n{res.stderr.strip()}")
    return res.stdout

# ------------------------------------------------------------------- lectura APK

RE_PACKAGE = re.compile(r"^package: name='([^']+)' versionCode='([^']*)' versionName='([^']*)'")
RE_LABEL = re.compile(r"^application-label:'(.*)'$")
# aapt2 lista las features indentadas dentro de `feature-group:`, y las de una
# extension son `uses-feature-not-required` (no son requisitos de hardware).
RE_FEATURE = re.compile(r"^\s*uses-feature(?:-not-required)?: name='([^']+)'")
RE_ICON = re.compile(r"^application-icon-(\d+):'([^']+)'")
RE_APP_LABEL = re.compile(r"^application: label='([^']*)'")


def read_badging(aapt2: Path, apk: Path) -> dict:
    out = run([str(aapt2), "dump", "badging", str(apk)])
    info: dict = {"features": [], "icons": {}}
    for line in out.splitlines():
        if m := RE_PACKAGE.match(line):
            info["pkg"], info["code"], info["version"] = m.group(1), m.group(2), m.group(3)
        elif m := RE_LABEL.match(line):
            info.setdefault("label", m.group(1))
        elif m := RE_FEATURE.match(line):
            info["features"].append(m.group(1))
        elif m := RE_ICON.match(line):
            info["icons"][int(m.group(1))] = m.group(2)
        elif m := RE_APP_LABEL.match(line):
            if m.group(1):
                info.setdefault("label", m.group(1))
    return info


RE_ELEM = re.compile(r"^(\s*)E: ([\w-]+)")
# aapt2 imprime el atributo como `android:name` o con el namespace completo
# (`http://schemas.android.com/apk/res/android:name`) segun la version.
RE_ATTR_NAME = re.compile(r'A: (?:\S+:)?name\([^)]*\)="([^"]*)"')
RE_ATTR_VAL_STR = re.compile(r'A: (?:\S+:)?value\([^)]*\)="([^"]*)"')
RE_ATTR_VAL_INT = re.compile(r"A: (?:\S+:)?value\([^)]*\)=\(type 0x10\)(0x[0-9a-fA-F]+)")


def read_meta_data(aapt2: Path, apk: Path) -> dict[str, str]:
    """Lee los <meta-data> del AndroidManifest (badging no los expone de forma fiable)."""
    out = run([str(aapt2), "dump", "xmltree", "--file", "AndroidManifest.xml", str(apk)])
    meta: dict[str, str] = {}
    current: dict | None = None
    indent = 0
    for line in out.splitlines():
        if m := RE_ELEM.match(line):
            if current is not None and len(m.group(1)) <= indent:
                if current.get("name"):
                    meta[current["name"]] = current.get("value", "")
                current = None
            if m.group(2) == "meta-data":
                current, indent = {}, len(m.group(1))
            continue
        if current is None:
            continue
        if m := RE_ATTR_NAME.search(line):
            current["name"] = m.group(1)
        elif m := RE_ATTR_VAL_STR.search(line):
            current["value"] = m.group(1)
        elif m := RE_ATTR_VAL_INT.search(line):
            current["value"] = str(int(m.group(1), 16))
    if current is not None and current.get("name"):
        meta[current["name"]] = current.get("value", "")
    return meta


RE_SHA256 = re.compile(r"certificate SHA-?256 digest:\s*([0-9a-fA-F]{64})")


def read_fingerprint(apksigner_jar: Path, apk: Path) -> str:
    """SHA-256 del certificado, en hex minuscula sin dos puntos.

    Es exactamente el formato que produce Hash.sha256(Signature.toByteArray())
    en el lado de la app, y el que va en repo.json -> meta.signingKeyFingerprint.
    """
    out = run(["java", "-jar", str(apksigner_jar), "verify", "--print-certs", str(apk)])
    found = RE_SHA256.findall(out)
    if not found:
        raise RuntimeError(f"{apk.name}: no pude leer el certificado (¿esta firmado?)")
    return found[0].lower()


def extract_icon(apk: Path, icons: dict[int, str], dest: Path) -> bool:
    with zipfile.ZipFile(apk) as zf:
        names = set(zf.namelist())
        for _, path in sorted(icons.items(), reverse=True):
            if path.lower().endswith(".png") and path in names:
                dest.write_bytes(zf.read(path))
                return True
        # icono adaptativo (solo XML): buscamos el PNG mas grande que parezca icono
        pngs = [
            n for n in names
            if n.lower().endswith(".png") and n.startswith("res/")
            and ("launcher" in n.lower() or "icon" in n.lower())
        ]
        if pngs:
            best = max(pngs, key=lambda n: zf.getinfo(n).file_size)
            dest.write_bytes(zf.read(best))
            return True
    return False


RE_LANG_IN_PKG = re.compile(r"\.(?:animeextension|extension)\.([a-z]{2}(?:-[a-z]{2})?|all)\.")

# Rango de extensions-lib aceptado por cada loader de la app. No es el mismo:
#   AnimeExtensionLoader.LIB_VERSION_MIN/MAX = 12 .. 16
#   MangaExtensionLoader.LIB_VERSION_MIN/MAX = 1.4 .. 1.6
LIB_RANGE = {"anime": (12.0, 16.0), "manga": (1.4, 1.6)}

# ------------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description="Genera index.min.json para un repo de extensiones")
    ap.add_argument("repo_dir", help="carpeta del repo (debe contener apk/)")
    ap.add_argument("--kind", choices=("auto", "anime", "manga"), default="auto")
    ap.add_argument("--build-tools", default=None)
    ap.add_argument("--name", default=None, help="nombre del repo para repo.json")
    ap.add_argument("--website", default=None, help="web del repo para repo.json")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="salir con codigo 1 si hay avisos o el fingerprint no cuadra (para CI)",
    )
    args = ap.parse_args()

    repo_dir = Path(args.repo_dir).resolve()
    apk_dir = repo_dir / "apk"
    if not apk_dir.is_dir():
        sys.exit(f"Falta la carpeta {apk_dir}. Pon ahi los APKs.")

    bt = find_build_tools(args.build_tools)
    aapt2 = bt / ("aapt2.exe" if (bt / "aapt2.exe").exists() else "aapt2")
    apksigner_jar = bt / "lib" / "apksigner.jar"
    if not apksigner_jar.is_file():
        sys.exit(f"Falta {apksigner_jar}")
    if not shutil.which("java"):
        sys.exit("Necesito 'java' en el PATH para ejecutar apksigner.")
    print(f"build-tools: {bt.name}\n")

    overrides: dict[str, dict] = {}
    ov_file = repo_dir / "overrides.json"
    if ov_file.is_file():
        overrides = json.loads(ov_file.read_text(encoding="utf-8"))
        print(f"overrides.json: {len(overrides)} entrada(s)\n")

    icon_dir = repo_dir / "icon"
    icon_dir.mkdir(exist_ok=True)

    entries: list[dict] = []
    fingerprints: dict[str, list[str]] = {}
    kinds: set[str] = set()
    problems: list[str] = []   # rompen el repo; con --strict devuelven 1
    notices: list[str] = []    # solo informativos

    for apk in sorted(apk_dir.glob("*.apk")):
        try:
            b = read_badging(aapt2, apk)
            meta = read_meta_data(aapt2, apk)
            fp = read_fingerprint(apksigner_jar, apk)
        except RuntimeError as e:
            problems.append(str(e))
            continue

        pkg = b.get("pkg")
        if not pkg:
            problems.append(f"{apk.name}: no pude leer el package")
            continue

        if "tachiyomi.animeextension" in b["features"]:
            kind = "anime"
        elif "tachiyomi.extension" in b["features"]:
            kind = "manga"
        else:
            problems.append(f"{apk.name}: sin <uses-feature> de extension; la app lo ignorara")
            continue
        kinds.add(kind)

        version = b.get("version", "")
        try:
            lib = float(version.rsplit(".", 1)[0])
        except ValueError:
            lib = -1.0
        lo, hi = LIB_RANGE[kind]
        if not lo <= lib <= hi:
            problems.append(
                f"{apk.name}: versionName '{version}' -> lib {lib}; fuera del rango "
                f"{lo}..{hi} que acepta el loader de {kind}, la app lo descartara al cargar"
            )

        ov = overrides.get(pkg, {})
        lang = ov.get("lang")
        if not lang:
            m = RE_LANG_IN_PKG.search(pkg)
            lang = m.group(1) if m else "all"
            if not m:
                problems.append(f"{pkg}: no deduje el idioma, uso 'all' (ponlo en overrides.json)")

        nsfw_key = f"tachiyomi.{'animeextension' if kind == 'anime' else 'extension'}.nsfw"
        nsfw = int(ov.get("nsfw", meta.get(nsfw_key, "0") or "0"))

        entry = {
            "name": ov.get("name", b.get("label", pkg)),
            "pkg": pkg,
            "apk": apk.name,
            "lang": lang,
            "code": int(b.get("code") or 0),
            "version": version,
            "nsfw": 1 if nsfw else 0,
        }
        if "sources" in ov:
            entry["sources"] = ov["sources"]
        entries.append(entry)

        fingerprints.setdefault(fp, []).append(pkg)
        if not extract_icon(apk, b["icons"], icon_dir / f"{pkg}.png"):
            notices.append(f"{pkg}: sin icono en el APK (la app mostrara un hueco)")

        print(f"  + {entry['name']}  [{kind}/{lang}]  v{version} (code {entry['code']})")

    if not entries:
        print("\nNo se genero ninguna entrada.")
        if problems:
            print("\nMotivos:")
            for msg in problems:
                print(f"  - {msg}")
        return 1

    if args.kind != "auto":
        kinds = {args.kind}
    elif len(kinds) > 1:
        sys.exit(
            "\nHay extensiones de anime y de manga mezcladas. La app guarda los repos "
            "de anime y de manga en tablas distintas: crea un repo para cada tipo."
        )

    entries.sort(key=lambda e: e["name"].lower())
    index_path = repo_dir / "index.min.json"
    index_path.write_text(
        json.dumps(entries, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    print(f"\n{index_path}  ({len(entries)} extensiones, tipo {kinds.pop()})")

    print("\nFirmas encontradas:")
    for fp, pkgs in fingerprints.items():
        print(f"  {fp}  -> {len(pkgs)} apk(s)")
    if len(fingerprints) > 1:
        print(
            "\n  AVISO: repo.json solo admite UN signingKeyFingerprint. Las extensiones\n"
            "  firmadas con otra clave pediran confirmacion manual al instalarse."
        )

    main_fp = max(fingerprints.items(), key=lambda kv: len(kv[1]))[0]
    fingerprint_mismatch = False
    repo_json = repo_dir / "repo.json"
    if repo_json.is_file():
        actual = json.loads(repo_json.read_text(encoding="utf-8")).get("meta", {}).get("signingKeyFingerprint")
        if actual != main_fp:
            fingerprint_mismatch = True
            print(
                f"\n  AVISO: repo.json dice\n    {actual}\n  pero los APKs estan firmados con\n    {main_fp}\n"
                f"  Con el valor equivocado, la app no auto-confiara en ninguna extension."
            )
        else:
            print("\nrepo.json: fingerprint correcto.")
    else:
        repo_json.write_text(
            json.dumps(
                {
                    "meta": {
                        "name": args.name or "Mi repo de extensiones",
                        "shortName": None,
                        "website": args.website or "https://example.com",
                        "signingKeyFingerprint": main_fp,
                    }
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"\n{repo_json}  (creado; revisa name y website)")

    if problems:
        print("\nAvisos:")
        for msg in problems:
            print(f"  - {msg}")

    if notices:
        print("\nInformativo:")
        for msg in notices:
            print(f"  - {msg}")

    if args.strict and (problems or fingerprint_mismatch):
        print("\n--strict: hay avisos sin resolver.")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
