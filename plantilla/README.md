# Plantilla de extensión

Dos módulos que **compilan y funcionan tal cual**: `manga/` y `anime/`. El
catálogo está en memoria, así que puedes instalarlos y recorrer la cadena
completa (Explorar → ficha → capítulos/episodios → lector/reproductor) antes de
escribir una línea de scraping. Cuando funcione, cambias el catálogo por
peticiones reales.

Para entender *por qué* cada archivo dice lo que dice, está
[CREAR-EXTENSION.md](../CREAR-EXTENSION.md). Esto son sólo los pasos.

---

## Antes de empezar: dónde vive el módulo

Un APK de extensión se compila **dentro del checkout de KitsuX**, como un módulo
más. No es un proyecto Gradle aparte.

El motivo es concreto: la extensión compila contra `HttpSource`, `SManga`,
`AnimeHttpSource`… que están en `:source-api` y `:core:common` del propio
proyecto. KitsuX **no publica** esas clases en ningún repositorio Maven —lo
comprobé: no hay ningún `extensions-lib` en su catálogo de versiones—, así que la
única forma de compilar contra ellas es tenerlas al lado, con
`compileOnly(projects.sourceApi)`.

Necesitas, entonces: el checkout de KitsuX, JDK 17 y el Android SDK con
build-tools. Nada más; el `gradlew` del proyecto se encarga del resto.

---

## Los pasos

> **Qué consola usas importa.** Los comandos de abajo funcionan igual en
> `cmd.exe` y en PowerShell: `xcopy`, `.\gradlew`, `python`, `adb`, `keytool`,
> `apksigner` y `findstr` son programas, no cmdlets. El único que cambia es el
> del paso 2, y ahí están las dos versiones. Si copias un `Copy-Item` o un
> `cp -r` de otro sitio, `cmd.exe` responde *"no se reconoce como un comando
> interno o externo"*.

### 1. Copiar la plantilla al proyecto

El módulo va **dentro del checkout de KitsuX**, no dentro de este repositorio.
Es el error fácil de cometer: `plantilla/` vive aquí, pero el destino es allí.

```
xcopy /E /I "D:\2026\kitsux-repos\plantilla\manga" "D:\2026\Kitsu-X-main\mi-extension"
```

Para anime, `plantilla\anime`. Puedes tener las dos a la vez, en carpetas
distintas. Ajusta las dos rutas a las tuyas: `/E` copia los subdirectorios y
`/I` le dice a xcopy que el destino es una carpeta, no un archivo.

### 2. Registrar el módulo

Añade al final de `settings.gradle.kts` del proyecto:

```kotlin
include(":mi-extension")
```

Desde la raíz del checkout, en `cmd.exe`:

```
echo include(":mi-extension")>>settings.gradle.kts
```

o en PowerShell:

```
Add-Content settings.gradle.kts 'include(":mi-extension")'
```

Sin espacio antes del `>>`: `cmd.exe` lo escribiría dentro de la línea.

Sin esta línea Gradle no sabe que el módulo existe y `:mi-extension:assembleDebug`
falla con "project not found".

Al final del archivo, **fuera** del `if (providers.gradleProperty("demoExtensions")...)`
que envuelve a los dos módulos de demo. Si lo metes dentro, tu módulo también
necesitará `-PdemoExtensions`; si lo dejas fuera, se construirá siempre, también
con el `assembleRelease` de la raíz. Para algo que estás desarrollando, fuera
está bien.

### 3. Renombrar lo que es tuyo

Cuatro sitios, y **tienen que coincidir entre sí**:

| Dónde | Qué | Ojo |
|---|---|---|
| `build.gradle.kts` | `namespace` | igual al paquete del `.kt` |
| `build.gradle.kts` | `applicationId` | igual al `namespace` |
| carpeta `src/main/java/...` | el paquete | igual al `package` de la primera línea del `.kt` |
| `AndroidManifest.xml` | `android:value=".MiClase"` | el punto inicial lo sustituye el loader por el `applicationId` |

Esa última fila es la que más se rompe: el loader hace
`packageName + ".MiClase"` y llama a `Class.forName()`. Si el nombre no cuadra
con una clase **definida** en el dex, la extensión se instala, aparece, y al
pulsarla no hace nada. Sin mensaje.

Dentro del `.kt`, cambia también `name` (el que ve el usuario) y `baseUrl`.

### 4. Compilar

```
.\gradlew :mi-extension:assembleDebug
```

El APK sale en `mi-extension/build/outputs/apk/debug/mi-extension-debug.apk`,
firmado con la clave de debug que Android te genera sola. Para probar en tu
teléfono con eso basta.

### 5. Comprobarlo antes de tocar el teléfono

```
python D:\2026\kitsux-repos\tools\check_extension.py mi-extension\build\outputs\apk\debug\mi-extension-debug.apk
```

Mira el `uses-feature`, el rango de lib, que la clase del manifest exista de
verdad en el dex, que no hayas empaquetado clases del host, la firma, y que las
URL que lleva dentro respondan (y, si son MP4, que traigan audio). Casi todos
esos errores la app los rechaza **en silencio**, así que mirarlos aquí ahorra
tardes enteras.

### 6. Instalar

```
adb install -r mi-extension\build\outputs\apk\debug\mi-extension-debug.apk
```

La extensión aparece como **no confiable**: su firma no está en el
`signingKeyFingerprint` de ningún repo que tengas añadido. Púlsala y confía. La
confianza se guarda como `pkg:versionCode:hash`, así que cada versión nueva la
tendrás que confiar otra vez.

### 7. Cuando no aparece

```
adb logcat -v brief | findstr /i "xtension EpisodeLoader"
```

(`findstr` separa los patrones con espacios, no con `|`.)

Ahí sale lo que la interfaz se calla: `Lib version is 2.0, while only versions
1.4 to 1.6 are allowed`, el `ClassNotFoundException`, etc.

---

## Para distribuirla: firma de release

La clave de debug sirve para tu teléfono, no para publicar: cambia en cada
máquina y Android la caduca. Para un repo necesitas una clave propia y estable.

```
keytool -genkey -v -keystore mi-clave.jks -alias mi-ext -keyalg RSA -keysize 2048 -validity 10000
```

```
.\gradlew :mi-extension:assembleRelease
```

```
apksigner sign --ks mi-clave.jks --out mi-extension-v1.5.0.apk mi-extension\build\outputs\apk\release\mi-extension-release-unsigned.apk
```

```
apksigner verify --print-certs mi-extension-v1.5.0.apk
```

La huella SHA-256 que imprime, **en minúsculas y sin dos puntos**, es la que va
en el `signingKeyFingerprint` del `repo.json`. Si cuadra, la app instala desde el
repo sin preguntar nada.

El `.jks` y su contraseña **no van al repositorio**. Si los pierdes no puedes
publicar actualizaciones de ese paquete: la app no acepta un APK con otra firma
encima de uno ya instalado.

### Y luego

Copia el APK a `manga/apk/` o `anime/apk/` de este repositorio y sigue
[la sección "Publicar"](../README.md#publicar) del README.

---

## Qué cambiar para que sea una fuente real

La plantilla devuelve un catálogo fijo. Lo que hay que sustituir:

**Manga** — seis métodos, en este orden de dependencia:

1. `getPopularManga` / `getLatestUpdates` → la lista que sale en Explorar.
2. `getSearchManga` → la búsqueda.
3. `getMangaDetails` → la ficha.
4. `getChapterList` → los capítulos.
5. `getPageList` → las páginas de un capítulo.

Si el sitio devuelve HTML, hereda de `ParsedHttpSource` en vez de `HttpSource`:
te da el esqueleto hecho y sólo rellenas selectores CSS.

**Anime** — lo mismo con `getPopularAnime`, `getEpisodeList`… y además
`getHosterList`, que es donde resuelves el enlace del vídeo. Los catorce
`override fun …Parse(response)` que ahora lanzan `UnsupportedOperationException`
son precisamente los que vas rellenando al pasar a scraping real.

Tres cosas del lado anime que cuestan tiempo si no las sabes, explicadas en
[CREAR-EXTENSION.md](../CREAR-EXTENSION.md#3b-la-fuente-de-anime-qué-cambia):
`fetch_type`, cómo el reproductor elige su camino por reflexión, y por qué
conviene devolver el `videoList` ya resuelto dentro del `Hoster`.
