# kitsux-repos

Dos repositorios de extensiones para KitsuX en un solo repositorio de GitHub:
`anime/` y `manga/`. Van separados porque la app guarda los repos de anime y de
manga en **tablas distintas** — cada uno se añade por su cuenta en la app.

Ahora mismo contiene las dos extensiones de demostración del propio proyecto
(`test-extension-anime` y `test-extension`), para probar el circuito completo.

**¿Quieres escribir una extensión desde cero?** → [CREAR-EXTENSION.md](CREAR-EXTENSION.md).
Cubre manga y anime, con el código completo de las dos demos, las constantes de
cada tipo y los diez errores que ya cometimos aquí.

```
.
├── CREAR-EXTENSION.md                  cómo escribir una extensión (manga y anime)
├── .github/workflows/build-index.yml   regenera los índices al subir un APK
├── .nojekyll                           que Pages sirva los archivos tal cual
├── tools/build_index.py                el generador
├── anime/
│   ├── repo.json                       metadatos + huella de la clave
│   ├── index.min.json                  catálogo (lo genera el script)
│   ├── overrides.json                  idioma y nombre por paquete
│   ├── apk/kitsux-demo-anime-v16.0.3.apk
│   └── icon/                           iconos extraídos de los APK
└── manga/
    └── ...igual
```

## Publicar

1. `git init && git add . && git commit -m "repo inicial"`
2. Crea el repositorio en GitHub y haz push a `main`.
3. Settings → General → **Change visibility** → Public. Imprescindible: ver abajo.
4. Opcional, Settings → Pages → **Deploy from branch** → `main` / `/ (root)`.
   Solo cambia la URL que pegas; con `raw.githubusercontent.com` ya funciona.

Las URLs quedan así:

El repositorio **tiene que ser publico**. La app pide `repo.json` con su propio
OkHttp y sin credenciales de GitHub: en un repositorio privado recibe un 404, y
`AnimeExtensionApi.getExtensions()` se lo come con un `logcat` y devuelve lista
vacia. No sale ningun error en pantalla, solo un repo que no trae nada.

Sin tocar Pages, estas URLs ya funcionan en cuanto el repositorio sea publico:

| Lado de la app | URL a pegar |
|---|---|
| Anime | `https://raw.githubusercontent.com/JsanabriaSan/kitsux-repos/main/anime` |
| Manga | `https://raw.githubusercontent.com/JsanabriaSan/kitsux-repos/main/manga` |

Con Pages activado (paso 3) valen igual estas:

| Lado de la app | URL a pegar |
|---|---|
| Anime | `https://jsanabriasan.github.io/kitsux-repos/anime` |
| Manga | `https://jsanabriasan.github.io/kitsux-repos/manga` |

**No pegues la de anime en el lado de manga.** No da error: el índice se descarga,
se parsea y la lista sale vacía, porque ninguna entrada pasa el filtro de
`libVersion` de ese lado.

## Añadirlo en la app

Ajustes → Explorar → Repos de extensiones → pegar la URL. Si la pegas sin
`/index.min.json`, la app te lo añade sola.

Estos APK están firmados con la **clave de debug de Android**, no con una clave
propia. Funciona igual —el `signingKeyFingerprint` de `repo.json` es el real,
leído del APK— pero esa clave la comparte todo lo que compiles en este equipo.
Para un repo de verdad, genera una clave propia con `keytool`, firma los APK
release con ella y pon su huella en los dos `repo.json`:

```
keytool -genkey -v -keystore kitsux-ext.jks -alias ext -keyalg RSA -validity 10000
```

La huella que va en `repo.json` es la que imprime
`apksigner verify --print-certs <apk>` como `certificate SHA-256 digest`,
en minusculas y sin dos puntos. El `.jks` y su contrasena **no** van al repositorio.

## Añadir más extensiones

Copia el APK a `anime/apk/` o `manga/apk/`, haz push y el workflow regenera el
índice y los iconos. Borra antes la versión anterior del mismo paquete: el
generador coge `apk/*.apk` y dos APKs del mismo `pkg` producen dos entradas.
En local:

```
python tools/build_index.py anime --strict
```

Para **escribir** la extensión, no sólo publicarla, está
[CREAR-EXTENSION.md](CREAR-EXTENSION.md).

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
