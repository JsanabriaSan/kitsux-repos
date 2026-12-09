# Cómo se hace una extensión para KitsuX

Guía escrita a partir de las dos extensiones de demostración de este repo, que
son módulos del propio proyecto KitsuX:

| | Módulo en KitsuX | Clase | Paquete |
|---|---|---|---|
| Manga | `test-extension/` | `DemoSource` | `io.kitsux.ext.demo` |
| Anime | `test-extension-anime/` | `DemoAnimeSource` | `io.kitsux.ext.demoanime` |

Una extensión **no es un plugin interno**: es un **APK independiente**. KitsuX no
la importa, la *descubre* preguntándole al sistema por los paquetes instalados y
cargando sus clases con un `ClassLoader`. Por eso sólo hacen falta tres archivos.

```
test-extension/
├── build.gradle.kts                 (1) cómo se compila y qué versión declara
└── src/main/
    ├── AndroidManifest.xml          (2) la marca y la clase a cargar
    ├── java/io/kitsux/ext/demo/
    │   └── DemoSource.kt            (3) la fuente
    └── res/mipmap-xxhdpi/
        └── ic_launcher.png              opcional: el icono de la lista
```

---

## Lo primero: manga y anime NO comparten constantes

Es la causa número uno de "instalé la extensión y no aparece". Son dos loaders
distintos con dos juegos de constantes distintos.

| | **Manga** | **Anime** |
|---|---|---|
| `<uses-feature>` | `tachiyomi.extension` | `tachiyomi.animeextension` |
| meta-data de la clase | `tachiyomi.extension.class` | `tachiyomi.animeextension.class` |
| meta-data nsfw | `tachiyomi.extension.nsfw` | `tachiyomi.animeextension.nsfw` |
| versión de lib aceptada | **1.4 – 1.6** | **12 – 16** |
| `versionName` válido | `1.5.2` | `16.0.3` |
| prefijo del label | `Tachiyomi: ` | `Aniyomi: ` |
| clase base | `HttpSource` / `ParsedHttpSource` | `AnimeHttpSource` / `ParsedAnimeHttpSource` |
| loader | `MangaExtensionLoader` | `AnimeExtensionLoader` |
| sub-repo aquí | `manga/` | `anime/` |

Y hay una tercera consecuencia: **la app guarda los repos de anime y de manga en
tablas distintas**. Por eso este repositorio tiene dos carpetas y cada URL se
añade por separado en la app. Si pegas la de anime en el lado de manga no da
error: el índice se descarga, se parsea y la lista sale vacía, porque `16.0` no
pasa el filtro `1.4..1.6`.

---

## (1) El módulo Gradle

`test-extension/build.gradle.kts`, íntegro:

```kotlin
plugins {
    id("com.android.application")
    kotlin("android")
}

android {
    namespace = "io.kitsux.ext.demo"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.kitsux.ext.demo"
        minSdk = 26
        targetSdk = 34
        versionCode = 3
        versionName = "1.5.2"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildTypes {
        release { isMinifyEnabled = false }
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    compileOnly(projects.sourceApi)
    compileOnly(projects.core.common)
}
```

Y una línea en `settings.gradle.kts` de KitsuX:

```kotlin
include(":test-extension")
```

Tres decisiones de ese archivo no son cosmética:

**`versionName` ES la versión de la lib, no la de tu extensión.** El loader hace
`versionName.substringBeforeLast('.')` y exige que el resultado caiga en el
rango de su tipo. `"1.5.2"` → `1.5` ✔. `"1.0.0"` → `1.0` ✘, y la extensión se
descarta **sin ningún mensaje en pantalla**, sólo un warning en logcat.

**`compileOnly`, nunca `implementation`.** Compilas contra `HttpSource`,
`SManga`, `GET`, OkHttp… pero no los empaquetas: en runtime los aporta KitsuX a
través de su `ChildFirstPathClassLoader`. Con `implementation` el APK traería su
propia copia, el loader "child-first" preferiría ésa, y tu `SManga` no sería el
mismo tipo que el del host → `LinkageError`.

Se comprueba sobre el APK ya compilado: `SMangaImpl` **no** debe aparecer en
ningún dex (`python tools/check_extension.py tu.apk` lo mira por ti).

En *este* proyecto, además, el cambio no llega ni a runtime: probado,
`implementation(projects.sourceApi)` rompe el build en
`:test-extension:checkDebugAarMetadata` con "3 issues were found when checking
AAR metadata", porque `source-api` es una librería Android y sus metadatos no
cuadran con los del módulo de la extensión. El `LinkageError` es lo que te
espera cuando la dependencia sí se deja empaquetar — un jar suelto, otro
proyecto. Dicho de otro modo: aquí Gradle te salva, pero no cuentes con ello.

```
python tools/check_extension.py app.apk
```

Mira **todos** los dex, no sólo `classes.dex`: estos APKs salen multidex
(`classes.dex`, `classes2.dex`, `classes3.dex`) y las clases de la extensión
caen en el último, así que un `grep` sobre el primero no prueba nada.

**`applicationId` == el paquete Kotlin**, si en el manifest escribes la clase con
punto inicial. El loader hace literalmente `pkgInfo.packageName + ".DemoSource"`.
Si no quieres ese acoplamiento, pon el nombre completo en el manifest.

No uses los convention plugins `mihon.*` del proyecto: arrastran NDK y spotless
que tu extensión no necesita.

---

## (2) El AndroidManifest

```xml
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">

    <uses-feature
        android:name="tachiyomi.extension"
        android:required="false" />

    <application
        android:icon="@mipmap/ic_launcher"
        android:label="Tachiyomi: Demo KitsuX">

        <meta-data
            android:name="tachiyomi.extension.class"
            android:value=".DemoSource" />

        <meta-data
            android:name="tachiyomi.extension.nsfw"
            android:value="0" />
    </application>

</manifest>
```

Nada de esto hace nada funcional en Android. Es puro **descriptor de plugin**:

- El `<uses-feature>` es sólo una etiqueta. `isPackageAnExtension()` hace
  `pkgInfo.reqFeatures.any { it.name == EXTENSION_FEATURE }`. Déjalo con
  `required="false"`: una feature inexistente marcada como requerida puede
  hacer que el sistema considere el paquete incompatible con el dispositivo.
- `android:label` se muestra en la lista, pero el loader le quita el prefijo con
  `substringAfter("Tachiyomi: ")`. De ahí la convención del nombre.
- El `meta-data` de la clase admite **varias separadas por `;`**, y acepta tanto
  `.MiClase` como el nombre completo.
- `android:icon` es opcional. Sin él la app muestra un hueco, y el generador de
  este repo avisa con "sin icono en el APK".

---

## (3a) La fuente de manga

Hereda de `HttpSource`. Lo único obligatorio son cuatro propiedades; el resto
tiene implementación por defecto.

```kotlin
package io.kitsux.ext.demo

import eu.kanade.tachiyomi.source.model.FilterList
import eu.kanade.tachiyomi.source.model.MangasPage
import eu.kanade.tachiyomi.source.model.Page
import eu.kanade.tachiyomi.source.model.SChapter
import eu.kanade.tachiyomi.source.model.SManga
import eu.kanade.tachiyomi.source.online.HttpSource

class DemoSource : HttpSource() {

    override val name = "Demo KitsuX"
    override val baseUrl = "https://picsum.photos"
    override val lang = "all"
    override val supportsLatest = true

    private val catalogo by lazy {
        listOf(
            demoManga("Demo 1 - Naturaleza", "/demo/1", "paisaje"),
            demoManga("Demo 2 - Arquitectura", "/demo/2", "ciudad"),
            demoManga("Demo 3 - Retratos", "/demo/3", "gente"),
        )
    }

    private fun demoManga(titulo: String, ruta: String, genero: String) = SManga.create().apply {
        title = titulo
        url = ruta
        thumbnail_url = "$baseUrl/seed/${ruta.trim('/').replace('/', '-')}/300/450"
        author = "KitsuX"
        description = "Entrada generada por la extension Demo, sin red."
        genre = genero
        status = SManga.ONGOING
        initialized = true
    }

    // --- catálogo (Explorar) ---
    override suspend fun getPopularManga(page: Int) = MangasPage(catalogo, false)
    override suspend fun getLatestUpdates(page: Int) = MangasPage(catalogo.reversed(), false)
    override suspend fun getSearchManga(page: Int, query: String, filters: FilterList) =
        MangasPage(catalogo.filter { it.title.contains(query, ignoreCase = true) }, false)
    override fun getFilterList() = FilterList()

    // --- ficha y capítulos ---
    override suspend fun getMangaDetails(manga: SManga): SManga =
        catalogo.firstOrNull { it.url == manga.url } ?: manga

    override suspend fun getChapterList(manga: SManga): List<SChapter> =
        (3 downTo 1).map { n ->
            SChapter.create().apply {
                name = "Capitulo $n"
                url = "${manga.url}/cap-$n"
                chapter_number = n.toFloat()
                date_upload = System.currentTimeMillis() - n * 86_400_000L
            }
        }

    // --- páginas (lector) ---
    override suspend fun getPageList(chapter: SChapter): List<Page> {
        val semilla = chapter.url.trim('/').replace('/', '-')
        return (1..5).map { i ->
            Page(index = i - 1, imageUrl = "$baseUrl/seed/$semilla-$i/800/1200")
        }
    }
}
```

### El contrato son seis preguntas

KitsuX sólo sabe preguntar; la extensión responde. Y siempre con el mismo patrón
interno: **Request → Response → Parse**.

| Pregunta | Devuelve | Cuándo |
|---|---|---|
| `getPopularManga(page)` | `MangasPage` | abres Explorar |
| `getLatestUpdates(page)` | `MangasPage` | pestaña Recientes |
| `getSearchManga(page, query, filters)` | `MangasPage` | buscas |
| `getMangaDetails(manga)` | `SManga` | abres la ficha |
| `getChapterList(manga)` | `List<SChapter>` | abres la ficha / actualizas |
| `getPageList(chapter)` | `List<Page>` | abres el lector |
| `getImage(page)` | `Response` (bytes) | cada página que se ve |

`getImage` ya viene implementada: hace `GET(page.imageUrl!!, headers)`. No hay
que tocarla casi nunca.

### Dos campos de URL en `Page`, y no es redundancia

```kotlin
Page(index: Int, url: String = "", imageUrl: String? = null)
```

- Rellenas **`imageUrl`** → la URL directa del JPG/WEBP. Una sola petición.
- Dejas `imageUrl = null` y rellenas **`url`** → una página HTML intermedia. La
  app hará una petición extra por imagen llamando a `getImageUrl(page)` →
  `imageUrlParse`. Es para los sitios que muestran una imagen por página web.

La decisión está en `HttpPageLoader`:

```kotlin
if (page.imageUrl.isNullOrEmpty()) {
    page.status = Page.State.LOAD_PAGE
    page.imageUrl = source.getImageUrl(page)   // petición extra, sólo si hace falta
}
```

### Si el sitio es real: `ParsedHttpSource`

Para scrapear de verdad, cambia la clase base y en lugar de los `getXxx`
rellenas selectores CSS. `ParsedHttpSource` ya trae el esqueleto hecho:

```kotlin
override fun popularMangaParse(response: Response): MangasPage {
    val document = response.asJsoup()                        // HTML → DOM
    val mangas = document.select(popularMangaSelector())      // tu selector
        .map { popularMangaFromElement(it) }
    val hasNextPage = popularMangaNextPageSelector()?.let {
        document.select(it).first()
    } != null
    return MangasPage(mangas, hasNextPage)
}
```

Así que tú sólo escribes:

```kotlin
class MiSitio : ParsedHttpSource() {
    override fun popularMangaRequest(page: Int) = GET("$baseUrl/manga/?page=$page", headers)
    override fun popularMangaSelector() = "div.listupd div.bsx"
    override fun popularMangaFromElement(element: Element) = SManga.create().apply {
        setUrlWithoutDomain(element.selectFirst("a")!!.attr("href"))
        title = element.selectFirst("div.tt")!!.text()
        thumbnail_url = element.selectFirst("img")!!.attr("abs:src")
    }
    override fun popularMangaNextPageSelector() = "a.r"
    // + searchMangaXxx, latestUpdatesXxx, mangaDetailsParse,
    //   chapterListSelector, chapterFromElement, pageListParse, imageUrlParse
}
```

Usa **`setUrlWithoutDomain`** para guardar `/manga/one-piece/` sin el dominio. Es
lo que permite que la biblioteca del usuario siga funcionando si el sitio cambia
de dominio: la extensión actualiza su `baseUrl` y las rutas se recomponen solas.

Toda la infraestructura la heredas gratis: el mismo `OkHttpClient` de KitsuX con
su `cookieJar`, su caché de disco, su `UserAgentInterceptor` y, para los sitios
protegidos, un `cloudflareClient` con `CloudflareInterceptor`.

---

## (3b) La fuente de anime: qué cambia

Hereda de `AnimeHttpSource`. El catálogo y la ficha son iguales (`SAnime`,
`AnimesPage`, `getPopularAnime`…), pero hay **tres diferencias de fondo**.

### `fetch_type` decide si la app pide episodios o temporadas

`getSeasonList` **no tiene implementación por defecto**: es abstracto, hay que
escribirlo. Y `SAnime.fetch_type` es el interruptor:

```kotlin
fetch_type = FetchType.Episodes   // si no, puede pedir temporadas y no listar nada
```

Ojo: el propio enum avisa de que **no se actualiza después de inicializarse**. Si
guardas una entrada con el valor equivocado, cambiar el código no la arregla;
hay que borrarla de la biblioteca.

### El reproductor elige su camino por reflexión

`EpisodeLoader.checkHasHosters()` sube por la jerarquía de clases mirando si la
tuya **declara** alguno de estos tres métodos:

```kotlin
if (current.declaredMethods.any {
        it.name in listOf("getHosterList", "hosterListRequest", "hosterListParse")
    }
) return true
```

Si sí → camino de hosters (lib 16). Si no → `getVideoList(episode)`, el antiguo.
Y como `hosterListParse` es `abstract` en `AnimeHttpSource`, **cualquier** fuente
que lo implemente entra por el camino nuevo, lo quiera o no. Asúmelo y usa
hosters.

### Devuelve el `videoList` ya resuelto dentro del `Hoster`

```kotlin
override suspend fun getHosterList(episode: SEpisode): List<Hoster> {
    val rutaAnime = episode.url.substringBeforeLast("/ep-")
    val demo = demos.firstOrNull { it.ruta == rutaAnime } ?: demos.first()

    return listOf(
        // El primero es el hoster preferido: el que la app carga sola.
        Hoster(
            hosterUrl = clipConAudio(demo),
            hosterName = "mdn.github.io (con audio)",
            videoList = listOf(Video(videoUrl = clipConAudio(demo), videoTitle = "Original")),
        ),
        Hoster(
            hosterUrl = clipMudo(demo, 720),
            hosterName = "test-videos.co.uk (sin audio)",
            videoList = listOf(
                Video(videoUrl = clipMudo(demo, 720), videoTitle = "720p", resolution = 720),
                Video(videoUrl = clipMudo(demo, 360), videoTitle = "360p", resolution = 360),
            ),
        ),
    )
}
```

Funciona sin pedir nada más porque `EpisodeLoader.parseVideoUrls()` sólo resuelve
los vídeos cuyo `videoUrl` sea la cadena literal `"null"`:

```kotlin
this.map { video ->
    if (video.videoUrl != "null") return@map video
    video.copy(videoUrl = source.getVideoUrl(video))
}
```

Varios hosters prueban el selector de hoster; varios `Video` dentro de uno
prueban el selector de calidad. `sortHosters()` y `sortVideos()` son identidad
por defecto: el orden que devuelves es el que se ve.

### Los catorce abstractos que no usas

`AnimeHttpSource` declara `protected abstract` un montón de métodos pensados para
fuentes que sí scrapean. Si no haces peticiones de catálogo, déjalos explícitos
fallando alto en vez de dejar que hagan un GET a una URL inventada:

```kotlin
override fun popularAnimeRequest(page: Int): Request = sinRed()
override fun popularAnimeParse(response: Response): AnimesPage = sinRed()
// … searchAnimeRequest/Parse, latestUpdatesRequest/Parse, animeDetailsParse,
//    episodeListParse, episodeVideoParse, seasonListParse, hosterListParse,
//    videoListParse(response, hoster), videoListParse(response), videoUrlParse

private fun sinRed(): Nothing =
    throw UnsupportedOperationException("no hace peticiones de catalogo")
```

### El reproductor exige `AnimeHttpSource`

```kotlin
source is AnimeHttpSource -> getHostersOnHttp(episode, source)
source is LocalAnimeSource -> getHostersOnLocal(episode)
else -> error("source not supported")
```

Una fuente que sólo implemente `AnimeCatalogueSource` saldrá en Explorar pero no
se podrá reproducir. Lo mismo en manga con el lector y `HttpSource`.

---

## Compilar, instalar y confiar

> Si lo que quieres son **los pasos** y no la explicación, están en
> [plantilla/README.md](plantilla/README.md), con dos módulos ya hechos que
> puedes copiar al checkout y compilar sin tocar nada.

```
.\gradlew :test-extension:assembleDebug -PdemoExtensions
.\gradlew :test-extension-anime:assembleDebug -PdemoExtensions
```

El `-PdemoExtensions` hace falta porque en `settings.gradle.kts` los dos
módulos de demo van dentro de un `if`: sin la propiedad no se incluyen en el
build, y así un `assembleRelease` de la raíz —lo que corre CI— no se gasta
tiempo compilando dos APKs que no van en ninguna release. El precio es que si
te olvidas de la propiedad, Gradle dice **"project not found"** y no "te falta
un flag". Si pasa eso, es esto.

```
adb install -r test-extension/build/outputs/apk/debug/test-extension-debug.apk
```

Comprueba el APK antes de distribuirlo. Si algo de esto no cuadra, el loader lo
rechaza en silencio:

```
aapt2 dump badging app.apk | head -5
```

```
package: name='io.kitsux.ext.demo' versionCode='3' versionName='1.5.2'
application: label='Tachiyomi: Demo KitsuX' icon='res/mipmap-xxhdpi-v4/ic_launcher.png'
  uses-feature-not-required: name='tachiyomi.extension'
```

Al abrir la app, la extensión aparece **como no confiable**: su firma no está en
el `signingKeyFingerprint` de ningún repo añadido. Púlsala y confía.

La confianza se guarda como `pkg:versionCode:hash`, así que **cada versión nueva
se aprueba otra vez**. Si en cambio instalas desde un repo cuyo `repo.json` lleva
la huella correcta, la auto-confianza es automática y no pregunta nada.

### Diagnóstico cuando no aparece

El loader es silencioso pero deja rastro:

```
adb logcat -v brief | findstr /i "xtension EpisodeLoader"
```

Dos experimentos que enseñan más que el caso que funciona:

- Pon `versionName = "2.0.0"` en la de manga y reinstala. Desaparece de la lista,
  y en logcat sale `Lib version is 2.0, while only versions 1.4 to 1.6 are allowed`.
- Pon `android:value=".NoExiste"` en el manifest. El `Class.forName()` falla y el
  loader devuelve `MangaLoadError.Failed`.

### No esperes al teléfono: comprueba el APK

Casi todo lo anterior se ve desde fuera, sin instalar nada:

```
python tools/check_extension.py app/build/outputs/apk/debug/mi-ext-debug.apk
```

Lee el manifest con `aapt2`, la firma con `apksigner`, y los `class_def_item` y
el pool de cadenas del dex a mano. Con eso contesta a: ¿tiene el
`<uses-feature>` de su tipo?, ¿cae el `versionName` en el rango de lib?, ¿está
*definida* la clase que declara el manifest?, ¿se ha colado alguna clase del
host?, ¿cuadra la firma con el `repo.json`?, ¿sube el `versionCode` respecto al
índice?, ¿responden las URL que lleva dentro —y, si son MP4, traen pista de
audio?

Las dos trampas del final están ahí porque las pisamos: los MP4 de muestra de
Google empezaron a devolver `403`, y los clips de `test-videos.co.uk` devuelven
`200 video/mp4` y **no llevan audio**. Comprobar que una URL "responde" no
comprueba nada.

El `--offline` se salta la red; `--strict` convierte los avisos en fallos, que
es como lo corre CI.

---

## Publicar en este repo

1. Copia el APK a `manga/apk/` o `anime/apk/` (borra la versión anterior: el
   generador coge `apk/*.apk` y dos APKs del mismo paquete dan dos entradas).
2. `python tools/check_extension.py --repo manga --strict`. Si el APK no es
   cargable, mejor saberlo antes de indexarlo.
3. `python tools/build_index.py manga --strict` (o `anime`). Regenera
   `index.min.json`, extrae el icono y comprueba que la huella de `repo.json`
   cuadra con la firma real de los APKs.
4. Ajusta el idioma en `overrides.json` si el paquete no lo lleva en el nombre.
5. `git push`. El workflow `build-index.yml` repite los pasos 2 y 3 en CI con
   `--strict`, así que un aviso sin resolver rompe el build a propósito.

---

## Los diez errores que ya cometimos

Por orden de "cuánto tiempo nos costó".

**1. `versionName` fuera del rango de su tipo.** Rechazo silencioso. Manga
1.4–1.6, anime 12–16. Y no son intercambiables.

**2. `implementation` en lugar de `compileOnly`.** Aquí ni compila
(`checkDebugAarMetadata`); donde compila, `LinkageError` al cargar. Verifica que
`SMangaImpl` / `SAnimeImpl` no estén en el dex del APK.

**3. `lang` que el usuario no tiene activado.** Explorar filtra así:

```kotlin
sources.filter { it.lang in enabledLanguages || it.id == LocalMangaSource.ID }
```

y los idiomas activos por defecto son
`setOf("all", "en", Locale.getDefault().language)`. Una fuente con `lang = "es"`
**no aparece** en un teléfono en inglés, sin ningún mensaje. Para una extensión
de pruebas, usa `"all"`.

**4. Cambiar `lang` o `name` rompe el id de la fuente.** El id es
`MD5("${name.lowercase()}/$lang/$versionId").take(8 bytes)`, con el bit de signo
a cero. Si cambias cualquiera de los tres, las entradas que el usuario tenga en
su biblioteca apuntan a un id que ya no existe y salen como "fuente no
disponible". Si tienes que cambiarlo, hazlo antes de que nadie lo use, o súbele
el `versionId` a propósito para que sea una fuente nueva.

**5. No subir el `versionCode` al republicar.** La app sólo ofrece actualización
si `availableExt.versionCode > installedExt.versionCode`. Republicar con el mismo
código deja el fallo instalado en los dispositivos que ya lo tienen.

**6. Olvidar `fetch_type = FetchType.Episodes`** en anime. La ficha puede quedarse
sin listar nada, y el valor no se actualiza después de inicializarse.

**7. Dar por bueno un HTTP 200.** Nos pasó dos veces seguidas con los vídeos:

- `commondatastorage.googleapis.com/gtv-videos-bucket/...` devolvía **403
  AccessDenied**: el bucket de muestras de Google dejó de ser público.
- Los clips de 10 s y 1 MB de `test-videos.co.uk` daban 200 y se veían, pero **no
  tienen pista de audio**: están hechos para probar códecs de vídeo.

Comprueba lo que de verdad importa:

```
curl -s -o /dev/null -r 0-1023 -w "%{http_code} %{content_type}\n" URL
```

`206` significa que el servidor acepta `Range`, que es lo que hace falta para
buscar dentro del vídeo. Y para saber si suena, cuenta las cajas del contenedor:

```
python -c "d=open('clip.mp4','rb').read(); print('mp4a',d.count(b'mp4a'),'soun',d.count(b'soun'))"
```

`mp4a=0 soun=0` → vídeo mudo, por muy bien que se vea.

**8. Mentir en el `hosterName`.** Un hoster mudo etiquetado como normal convierte
un problema de contenido en un bug aparente del reproductor. Si un hoster tiene
una limitación, que lo diga su nombre.

**9. Confundir Biblioteca con Explorar.** La **Biblioteca** son las filas con
`favorite = 1` en tu base de datos local: sale vacía hasta que marcas algo. El
catálogo de una extensión está en **Explorar**. Una extensión recién instalada
nunca añade nada a la biblioteca.

**10. Un repositorio privado.** La app pide `repo.json` con su propio OkHttp y
sin credenciales de GitHub: en un repo privado recibe un 404, se lo come con un
`logcat` y devuelve lista vacía. Un repo añadido que no trae nada.

De los diez, `tools/check_extension.py` detecta el 1, el 2, el 3, el 5 y el 7
antes de que toques el teléfono. Los otros cinco los tienes que pensar tú.
