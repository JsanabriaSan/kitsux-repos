package com.ejemplo.ext.miorigenanime

import eu.kanade.tachiyomi.animesource.model.AnimeFilterList
import eu.kanade.tachiyomi.animesource.model.AnimesPage
import eu.kanade.tachiyomi.animesource.model.FetchType
import eu.kanade.tachiyomi.animesource.model.Hoster
import eu.kanade.tachiyomi.animesource.model.SAnime
import eu.kanade.tachiyomi.animesource.model.SEpisode
import eu.kanade.tachiyomi.animesource.model.Video
import eu.kanade.tachiyomi.animesource.online.AnimeHttpSource
import okhttp3.Request
import okhttp3.Response

/**
 * Plantilla de fuente de anime. Compila y funciona tal cual: catalogo en
 * memoria, portadas de picsum.photos y un MP4 de muestra con pista de audio
 * comprobada. Instalala y recorre Explorar -> ficha -> episodios -> reproductor
 * antes de escribir scraping.
 *
 * Tres cosas la separan del lado manga, y son las que mas tiempo cuestan:
 *
 *  1. fetch_type = FetchType.Episodes. Sin esto la app puede pedir TEMPORADAS
 *     en vez de episodios, y el valor no se reevalua despues de inicializar.
 *  2. getHosterList existe -> EpisodeLoader.checkHasHosters() lo encuentra por
 *     reflexion sobre declaredMethods y toma el camino de hosters de lib 16, no
 *     el antiguo getVideoList(episode).
 *  3. El videoList ya resuelto dentro del Hoster evita una peticion extra:
 *     parseVideoUrls() solo resuelve los Video cuyo videoUrl sea "null".
 */
class MiOrigenAnimeSource : AnimeHttpSource() {

    override val name = "Mi Origen (Anime)"

    override val baseUrl = "https://mdn.github.io"

    /** Ver la nota de lang en la plantilla de manga: con "es" no aparece. */
    override val lang = "all"

    override val supportsLatest = true

    // ---------------------------------------------------------------- catalogo

    /** Clips verificados: responden 200/206 video/mp4 Y llevan pista de audio. */
    private val clips = listOf(
        "/demo/flower" to "flower.mp4",
        "/demo/friday" to "friday.mp4",
        "/demo/tears" to "tears-of-steel-battle-clip-medium.mp4",
    )

    private fun clipUrl(archivo: String) = "$baseUrl/shared-assets/videos/$archivo"

    private val catalogo by lazy {
        clips.mapIndexed { i, (ruta, _) ->
            SAnime.create().apply {
                title = "Serie de ejemplo ${i + 1}"
                url = ruta
                thumbnail_url = "https://picsum.photos/seed/${ruta.trim('/')}/300/450"
                author = "Autoria de ejemplo"
                description = "Ficha generada en memoria por la plantilla."
                genre = "demo"
                status = SAnime.ONGOING

                // Imprescindible: decide episodios vs temporadas.
                fetch_type = FetchType.Episodes
                initialized = true
            }
        }
    }

    override suspend fun getPopularAnime(page: Int) = AnimesPage(catalogo, false)

    override suspend fun getLatestUpdates(page: Int) = AnimesPage(catalogo.reversed(), false)

    override suspend fun getSearchAnime(page: Int, query: String, filters: AnimeFilterList) =
        AnimesPage(catalogo.filter { it.title.contains(query, ignoreCase = true) }, false)

    // ------------------------------------------------------- ficha y episodios

    override suspend fun getAnimeDetails(anime: SAnime): SAnime =
        catalogo.firstOrNull { it.url == anime.url } ?: anime

    /** Con fetch_type = Episodes esto no deberia llamarse, pero es abstracto. */
    override suspend fun getSeasonList(anime: SAnime): List<SAnime> = emptyList()

    override suspend fun getEpisodeList(anime: SAnime): List<SEpisode> =
        (EPISODE_COUNT downTo 1).map { n ->
            SEpisode.create().apply {
                name = "Episodio $n"
                url = "${anime.url}/ep-$n"
                episode_number = n.toFloat()
                date_upload = System.currentTimeMillis() - n * DAY_MILLIS
            }
        }

    // -------------------------------------------------------- hosters y videos

    override suspend fun getHosterList(episode: SEpisode): List<Hoster> {
        val rutaAnime = episode.url.substringBeforeLast("/ep-")
        val archivo = clips.firstOrNull { it.first == rutaAnime }?.second
            ?: clips.first().second
        val url = clipUrl(archivo)

        return listOf(
            Hoster(
                hosterUrl = url,
                hosterName = "mdn.github.io",
                // Resuelto ya: el reproductor no vuelve a pedir nada.
                videoList = listOf(Video(videoUrl = url, videoTitle = "Original")),
            ),
        )
    }

    // ------------------------------------------- miembros abstractos sin uso
    // AnimeHttpSource los declara abstract para fuentes que si scrapean. Esta no
    // hace peticiones de catalogo; se dejan explicitos y fallan alto si alguna
    // vez se llaman. Al pasar a scraping real, estos son los que rellenas.

    override fun popularAnimeRequest(page: Int): Request = sinRed()
    override fun popularAnimeParse(response: Response): AnimesPage = sinRed()
    override fun searchAnimeRequest(page: Int, query: String, filters: AnimeFilterList): Request = sinRed()
    override fun searchAnimeParse(response: Response): AnimesPage = sinRed()
    override fun latestUpdatesRequest(page: Int): Request = sinRed()
    override fun latestUpdatesParse(response: Response): AnimesPage = sinRed()
    override fun animeDetailsParse(response: Response): SAnime = sinRed()
    override fun episodeListParse(response: Response): List<SEpisode> = sinRed()
    override fun episodeVideoParse(response: Response): SEpisode = sinRed()
    override fun seasonListParse(response: Response): List<SAnime> = sinRed()
    override fun hosterListParse(response: Response): List<Hoster> = sinRed()
    override fun videoListParse(response: Response, hoster: Hoster): List<Video> = sinRed()
    override fun videoListParse(response: Response): List<Video> = sinRed()
    override fun videoUrlParse(response: Response): String = sinRed()

    private fun sinRed(): Nothing =
        throw UnsupportedOperationException("MiOrigenAnimeSource no hace peticiones de catalogo")

    private companion object {
        const val EPISODE_COUNT = 3
        const val DAY_MILLIS = 86_400_000L
    }
}
