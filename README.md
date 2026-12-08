# kitsux-repos

Dos repositorios de extensiones para KitsuX en un solo repositorio de GitHub:
`anime/` y `manga/`. Van separados porque la app guarda los repos de anime y de
manga en **tablas distintas** — cada uno se añade por su cuenta en la app.

Ahora mismo contiene las dos extensiones de demostración del propio proyecto
(`test-extension-anime` y `test-extension`), para probar el circuito completo.

**¿Quieres hacer tu propio APK?** → [plantilla/](plantilla/) tiene dos módulos
que compilan tal cual, uno de manga y otro de anime, y
[plantilla/README.md](plantilla/README.md) los pasos del uno al siete: copiar,
registrar, renombrar, compilar, comprobar, instalar, depurar. Más la firma de
release, que es lo que hace falta para publicar.

**¿Quieres entender por qué cada archivo dice lo que dice?** →
[CREAR-EXTENSION.md](CREAR-EXTENSION.md). Cubre manga y anime, con el código
completo de las dos demos, las constantes de cada tipo y los diez errores que ya
cometimos aquí.

```
.
├── CREAR-EXTENSION.md                  cómo escribir una extensión (manga y anime)
├── .github/workflows/build-index.yml   regenera los índices al subir un APK
├── .nojekyll                           que Pages sirva los archivos tal cual
├── tools/build_index.py                el generador de indices
├── tools/check_extension.py            comprueba un APK antes de publicarlo
├── plantilla/                          módulos copiables que ya compilan
│   ├── README.md                       los pasos para sacar el APK
│   ├── manga/                          módulo Gradle + manifest + fuente
│   └── anime/                          igual, con las constantes de anime
├── anime/
│   ├── repo.json                       metadatos + huella de la clave
│   ├── index.min.json                  catálogo (lo genera el script)
│   ├── overrides.json                  idioma y nombre por paquete
│   ├── apk/kitsux-demo-anime-v16.0.3.apk
│   └── icon/                           iconos extraídos de los APK
└── manga/
    └── ...igual
```

## Comprobar antes de publicar

Un APK de extensión puede estar perfectamente firmado, instalado y **no
funcionar**, sin un solo mensaje en pantalla: la app rechaza o ignora en
silencio casi todos los errores de empaquetado. `tools/check_extension.py`
los busca desde fuera, leyendo el APK:

```
python tools/check_extension.py ruta/al.apk
python tools/check_extension.py --repo manga --strict
python tools/check_extension.py --repo anime --offline --strict
```

Sin `objetivos`, `--repo X` comprueba todos los APK de `X/apk/`. Devuelve
código 1 si hay fallos (y con `--strict`, también si hay avisos), así que sirve
tal cual en CI.

Lo que mira:

| Comprobación | Por qué, si falla |
|---|---|
| `<uses-feature>` del tipo correcto | sin `tachiyomi.extension` / `tachiyomi.animeextension` el `PackageManager` no la ve: la extensión no existe para la app |
| `versionName` dentro del rango de lib | `1.4..1.6` manga, `12..16` anime; fuera de rango se descarta con un `warn` en logcat y nada más |
| la clase de `extension.class` está **definida** en el dex | lee los `class_def_item` del dex; si falta, `Class.forName()` revienta al cargar |
| no se empaquetan clases del host | `source-api` y `core.common` van `compileOnly`; incluirlas da `LinkageError` o cuelga el `ClassLoader` |
| firma SHA-256 del APK | debe cuadrar con `signingKeyFingerprint` de `repo.json`, o la app pide confirmación en cada instalación |
| `versionCode` frente al del índice | la app sólo ofrece actualización si `nuevo > instalado`; repetir el code deja la vieja puesta |
| idioma deducible (`lang`) | con el idioma mal, la fuente no sale en Explorar — ver la sección de abajo |
| las URL del dex responden | status, `Content-Type` y, en los MP4, **pista de audio**; se salta con `--offline` |

Las dos últimas filas son los bugs que ya pagamos aquí: los MP4 de muestra de
Google devolvían `403` y los clips de `test-videos.co.uk` daban `200` pero
venían **sin audio**. Un `HTTP 200` no prueba nada; por eso el script mira
también el contenido.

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
python tools/check_extension.py --repo anime --strict
python tools/build_index.py anime --strict
```

Para **hacer** el APK, no sólo publicarlo: [plantilla/](plantilla/) para
empezar copiando algo que ya funciona, y
[CREAR-EXTENSION.md](CREAR-EXTENSION.md) para el detalle de cada decisión.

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
