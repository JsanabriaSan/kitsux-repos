package com.ejemplo.ext.miorigen

import eu.kanade.tachiyomi.source.model.FilterList
import eu.kanade.tachiyomi.source.model.MangasPage
import eu.kanade.tachiyomi.source.model.Page
import eu.kanade.tachiyomi.source.model.SChapter
import eu.kanade.tachiyomi.source.model.SManga
import eu.kanade.tachiyomi.source.online.HttpSource

/**
 * Plantilla de fuente de manga. Compila y funciona tal cual: el catalogo esta
 * en memoria y las imagenes salen de picsum.photos, asi que puedes instalarla y
 * ver la cadena completa (Explorar -> ficha -> capitulos -> lector) antes de
 * escribir una sola linea de scraping.
 *
 * Para convertirla en una fuente real, cambia los seis metodos de abajo por
 * peticiones y parseo. Si el sitio devuelve HTML, hereda de ParsedHttpSource en
 * lugar de HttpSource y rellena los selectores: te da el esqueleto hecho.
 */
class MiOrigenSource : HttpSource() {

    override val name = "Mi Origen"

    override val baseUrl = "https://picsum.photos"

    /**
     * Explorar filtra por enabledLanguages, y los activos por defecto son
     * setOf("all", "en", idioma del dispositivo). Con "es" la fuente NO aparece
     * en un telefono en ingles, y no hay ningun mensaje que lo explique.
     *
     * Ojo: el id de la fuente es MD5("$name/$lang/$versionId"), asi que cambiar
     * name o lang despues de publicar deja huerfana la biblioteca de la gente.
     */
    override val lang = "all"

    override val supportsLatest = true

    // ---------------------------------------------------------------- catalogo

    private val catalogo by lazy {
        (1..6).map { n ->
            SManga.create().apply {
                title = "Titulo de ejemplo $n"
                url = "/obra/$n"
                thumbnail_url = "$baseUrl/seed/obra-$n/300/450"
                author = "Autoria de ejemplo"
                description = "Ficha generada en memoria por la plantilla."
                genre = "demo"
                status = SManga.ONGOING
                initialized = true
            }
        }
    }

    override suspend fun getPopularManga(page: Int) = MangasPage(catalogo, false)

    override suspend fun getLatestUpdates(page: Int) = MangasPage(catalogo.reversed(), false)

    override suspend fun getSearchManga(page: Int, query: String, filters: FilterList) =
        MangasPage(catalogo.filter { it.title.contains(query, ignoreCase = true) }, false)

    override fun getFilterList() = FilterList()

    // ------------------------------------------------------- ficha y capitulos

    override suspend fun getMangaDetails(manga: SManga): SManga =
        catalogo.firstOrNull { it.url == manga.url } ?: manga

    override suspend fun getChapterList(manga: SManga): List<SChapter> =
        (CHAPTER_COUNT downTo 1).map { n ->
            SChapter.create().apply {
                name = "Capitulo $n"
                url = "${manga.url}/c-$n"
                chapter_number = n.toFloat()
                date_upload = System.currentTimeMillis() - n * DAY_MILLIS
            }
        }

    // ----------------------------------------------------------------- paginas

    /**
     * Page tiene DOS campos de URL y no es redundancia:
     *   - imageUrl puesto  -> el lector descarga esa imagen directamente.
     *   - imageUrl a null  -> el lector llama ademas a getImageUrl(page) por
     *     cada pagina, para sitios donde el enlace real se resuelve aparte.
     * Con imageUrl puesto te ahorras una peticion por pagina.
     */
    override suspend fun getPageList(chapter: SChapter): List<Page> {
        val semilla = chapter.url.trim('/').replace('/', '-')
        return (1..PAGE_COUNT).map { i ->
            Page(index = i - 1, imageUrl = "$baseUrl/seed/$semilla-$i/800/1200")
        }
    }

    private companion object {
        const val CHAPTER_COUNT = 3
        const val PAGE_COUNT = 5
        const val DAY_MILLIS = 86_400_000L
    }
}
