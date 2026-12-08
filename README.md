# kitsux-repos

Dos repositorios de extensiones para KitsuX en un solo repositorio de GitHub:
`anime/` y `manga/`. Van separados porque la app guarda los repos de anime y de
manga en **tablas distintas** — cada uno se añade por su cuenta en la app.

Ahora mismo contiene las dos extensiones de demostración del propio proyecto
(`test-extension-anime` y `test-extension`), para probar el circuito completo.

```
.
├── .github/workflows/build-index.yml   regenera los índices al subir un APK
├── .nojekyll                           que Pages sirva los archivos tal cual
├── tools/build_index.py                el generador
├── anime/
│   ├── repo.json                       metadatos + huella de la clave
│   ├── index.min.json                  catálogo (lo genera el script)
│   ├── overrides.json                  idioma y nombre por paquete
│   ├── apk/kitsux-demo-anime-v16.0.0.apk
│   └── icon/                           iconos extraídos de los APK
└── manga/
    └── ...igual
```

## Publicar

1. `git init && git add . && git commit -m "repo inicial"`
2. Crea el repositorio en GitHub y haz push a `main`.
3. Settings → Pages → **Deploy from branch** → `main` / `/ (root)`.
4. Edita el `website` de los dos `repo.json` con tu URL real (es solo el enlace
   "ver sitio web" de la ficha del repo en la app; no afecta al funcionamiento).

Las URLs quedan así:

| Lado de la app | URL a pegar |
|---|---|
| Anime | `https://TU-USUARIO.github.io/kitsux-repos/anime/index.min.json` |
| Manga | `https://TU-USUARIO.github.io/kitsux-repos/manga/index.min.json` |

**No pegues la de anime en el lado de manga.** No da error: el índice se descarga,
se parsea y la lista sale vacía, porque ninguna entrada pasa el filtro de
`libVersion` de ese lado.

## Añadirlo en la app

Ajustes → Explorar → Repos de extensiones → pegar la URL. Si la pegas sin
`/index.min.json`, la app te lo añade sola.

Estos APK están firmados con la **clave de debug de Android**, no con una clave
propia. Funciona igual —el `signingKeyFingerprint` de `repo.json` es el real,
leído del APK— pero esa clave la comparte todo lo que compiles en este equipo.
Para un repo de verdad, genera una clave tuya (ver el README de
`tools/extension-repo/` en KitsuX).

## Añadir más extensiones

Copia el APK a `anime/apk/` o `manga/apk/`, haz push y el workflow regenera el
índice y los iconos. En local:

```
python tools/build_index.py anime --strict
```

### El idioma importa más de lo que parece

Los dos paquetes de demo (`io.kitsux.ext.demoanime`, `io.kitsux.ext.demo`) no
llevan el idioma en el nombre, así que está declarado a mano en `overrides.json`
como `"all"`.

No es cosmético. Cuando una entrada del índice no trae `sources[]`,
`GetAnimeExtensionsByType` decide así si mostrarla:

```kotlin
if (ext.sources.isEmpty()) {
    return@flatMap if (ext.lang in enabledLanguages) listOf(ext) else emptyList()
}
```

Y los idiomas activos por defecto son `setOf("all", "en", idioma del dispositivo)`
(`LocaleHelper.getDefaultEnabledLanguages`). O sea: con `lang` mal puesto —un `pt`
donde tocaba `pt-BR`— la extensión **no aparece** y no hay ningún mensaje que lo
explique. Por eso `--strict` falla cuando el script no puede deducirlo.
