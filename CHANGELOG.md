# Registro de Cambios (Changelog) - Descargador de YouTube

Todas las novedades, mejoras y correcciones notables de este proyecto quedan documentadas en este archivo.

---

## [1.6.19] - 2026-12-31

### Mejorado
- **Precarga real en segundo plano y avance instantáneo en vídeos muy largos (Windows y macOS)**:
  - Añadido un proxy HTTP local por bloques `Range` de 1 MiB (`stream_proxy.py`) con 3 hilos paralelos de precarga anticipada (hasta 48 MiB adelantados y caché LRU acotada de 96 MiB por stream) que evita el throttling de ~25 KB/s de `googlevideo.com` en descargas HTTP continuas.
  - Integrado en el reproductor (`player_dialog.py`, `player_controls_mixin.py`) tanto para modo solo audio como para flujos duales de vídeo y audio, con liberación automática de memoria al cambiar de pista o cerrar.
  - Ampliada la caché de MPV (`ui_mpv.py`: 200 MiB hacia delante / 60 MiB hacia atrás / 600 s de readahead), permitiendo avanzar minutos enteros en vídeos de varias horas sin pausas ni esperas.

---

## [1.6.18] - 2026-12-30

### Añadido
- **Opción «Álbumes del mismo artista» en YouTube Music**:
  - Nueva acción *Álbumes del mismo artista* en el menú contextual de canciones y álbumes de YouTube Music (`main_list_events_mixin.py`), junto a *Canciones del mismo artista* y *Canciones del mismo álbum*.
  - Extracción completa de la discografía oficial del artista vía Innertube (`buscar_albumes_artista` en `downloader_search.py`), incluyendo año y marca temporal para ordenar por fecha.
  - Menú contextual adaptado para ítems de álbum (*Ver canciones de este álbum*, *Descargar todas las canciones de este álbum*, *Añadir canciones de este álbum a la cola*, *Canciones del mismo artista*, *Álbumes del mismo artista*, Favoritos), con apertura directa al pulsar Enter/Ctrl+P y soporte completo de descarga (`Ctrl+D`), cola (`Ctrl+Q`) y Favoritos.

---

## [1.6.17] - 2026-12-29

### Mejorado
- **Conteo de resultados preciso en búsquedas abiertas, canales y listas**:
  - Eliminado el uso de la estimación inflada (`estimatedResults`) de YouTube y YouTube Music en búsquedas abiertas (donde devolvía millones de resultados irreales para cualquier término).
  - En búsquedas abiertas con paginación ahora muestra «Mostrando resultados del 1 al 25 (hay más disponibles)» (o el conteo exacto si hay menos resultados que el límite), manteniendo el total real exacto («Encontrados X resultados, mostrando del 1 al 25») en canales y listas de reproducción.

---

## [1.6.16] - 2026-12-27

### Corregido
- **Activación indeseada de VoiceOver en macOS (Intel y Apple Silicon)**:
  - Evitada la inicialización de `accessible_output2.outputs.auto.Auto()` en macOS (`accessibility.py`), que invocaba `appscript.app("voiceover")` y activaba VoiceOver automáticamente incluso en usuarios videntes que lo tenían desactivado.
  - La detección de VoiceOver en macOS pasa a ser 100 % pasiva (`/usr/bin/pgrep -x VoiceOver`), sin abrir ni interactuar con VoiceOver cuando está apagado y manteniendo las locuciones vía `/usr/bin/say` cuando está encendido o en modo «Siempre».

---

## [1.6.15] - 2026-12-27

### Corregido
- **Búsqueda directa de enlaces de listas de reproducción y canales**:
  - Resuelto el error `name 'max_results' is not defined` en `extraer_info_contenedor()` (`downloader_search.py`) al pegar URLs de playlists o canales en el cuadro de búsqueda.
  - Ampliada la detección en `identificar_tipo_url()` (`media_utils.py`) para reconocer URLs de playlist con parámetros intermedios (como `?app=desktop&list=...&cbrd=1`) y URLs móviles (`m.youtube.com/playlist?list=...`), normalizándolas a `https://www.youtube.com/playlist?list=<ID>` y devolviendo un único contenedor de lista en lugar de expandir directamente su contenido.

---

## [1.6.14] - 2026-12-22

### Corregido y Mejorado
- **Actualización automática y certificados SSL en macOS (Apple Silicon e Intel)**:
  - Configurado almacén CA global al arranque (`certifi` empaquetado con respaldo a `/etc/ssl/cert.pem`) y aplicado a todas las consultas/descargas HTTPS en `updater.py`, `streaming.py`, `downloader.py` y `downloader_search.py`.
  - Resuelve tanto la detección/descarga automática de nuevas versiones de la aplicación en macOS como el fallo `SSL: CERTIFICATE_VERIFY_FAILED` al comprobar la versión Nightly de `yt-dlp`.
  - La comprobación manual (*Ayuda -> Comprobar actualizaciones*) informa de errores de conexión reales en lugar de mostrar falsamente que la app está al día, y `--smoke-test` valida ahora la consulta HTTPS real a `version.json` en GitHub Actions.
- **Paginación («Siguientes resultados») limpia en macOS y búsquedas de YouTube**:
  - En macOS (`wxGenericListCtrl` + VoiceOver), al cargar siguientes resultados se reconstruye la tabla y se actualiza el foco para que VoiceOver muestre siempre el recuento e índice exactos (evitando lecturas obsoletas como «16 de 26»).
  - En búsquedas de YouTube, se compensan los duplicados por cambio de ranking entre páginas para entregar bloques completos de 25 resultados nuevos.
- **Avance y retroceso fluido en el reproductor (precarga en segundo plano)**:
  - Configurada caché de lectura anticipada en segundo plano en MPV (`cache=yes`, `demuxer-readahead-secs=300`, `demuxer-max-bytes=150MiB`, `demuxer-max-back-bytes=50MiB`, `cache-pause-initial=no`, reconexión automática lavf) para avanzar y retroceder con las flechas de forma instantánea y sin cortes.

---

## [1.6.13] - 2026-12-22

### Mejorado
- **Ordenación global sobre el catálogo completo (canales, listas y búsquedas)**:
  - En canales (`canal_videos` y `canal_playlists`) y listas de reproducción (`playlist_videos`), la primera página se muestra al instante mientras se precarga automáticamente en segundo plano el catálogo completo en memoria (`self.resultados_completos`, hasta 1.500 elementos), cancelándose de forma segura al cambiar de vista o cerrar la app.
  - Al cambiar el criterio (*Original*, *Por visitas* o *Por fecha*, o invertir con doble pulsación), la ordenación se aplica sobre **todos** los elementos del canal o lista (esperando al cierre de la precarga si aún estaba en curso) y *Siguientes resultados* pagina instantáneamente desde memoria respetando el orden activo.
  - En búsquedas de vídeos de YouTube, *Por visitas* (mayor a menor) reconsulta globalmente a YouTube (`sp=CAMSAhAB`) y conserva en caché el orden original para restaurarlo al instante.

---

## [1.6.12] - 2026-12-22

### Añadido
- **Ordenación de resultados (Original, Por visitas y Por fecha)**:
  - Nuevos controles de ordenación accesibles en la cabecera de la lista de resultados (*Original*, *Por visitas* y *Por fecha*), en el menú *Edición -> Ordenar resultados*, en el menú contextual de la lista, al pulsar la columna *Visitas* y mediante los atajos `Ctrl+Shift+1` / `2` / `3` (`Cmd+Shift+1` / `2` / `3` en macOS).
  - **Inversión en doble pulsación**: al pulsar dos veces el mismo criterio se invierte el sentido de ordenación (Original / Invertido, Mayor a menor / Menor a mayor visitas, Más recientes / Más antiguos), anunciando el nuevo orden al lector de pantalla y preservando los elementos marcados.
  - Extracción automática de fechas de publicación (`youtubetab:approximate_date`) en búsquedas, canales y listas de reproducción, y parseo numérico de visualizaciones en YouTube Music.

---

## [1.6.11] - 2026-12-22

### Corregido y Mejorado
- **Paginación («Siguientes resultados») corregida en macOS**:
  - Ampliado el ancho inicial de la ventana principal y corregido el recálculo de layout (`panel.Layout()`) al alternar el botón de búsqueda a *Limpiar resultados*, evitando que el botón *Siguientes resultados* quede recortado en macOS.
  - Captura global multiplataforma de los atajos de paginación en `on_char_hook` y `on_lista_key_down`: soporte fiable para `Option+S` (incluyendo caracteres compuestos `ß`/`Í` y keycode físico `kVK_ANSI_S`), `Cmd+Shift+N` / `Ctrl+Shift+N` y `F3`, y etiqueta adaptada en el menú contextual.
  - Refresco explícito y desplazamiento garantizado (`Refresh`/`Update`/`EnsureVisible`) en `wx.ListCtrl` al anexar resultados en macOS, y certificados CA de `certifi` incluidos en el paquete `.app` para llamadas HTTPS a Innertube.
- **Total real de resultados y rango mostrado (Windows y macOS)**:
  - Al realizar una búsqueda o abrir los vídeos de un canal o lista de reproducción, la aplicación obtiene el total real disponible (`playlist_count` en listas, playlist de subidas `VLUU...` en canales y `estimatedResults` en búsquedas de YouTube) y anuncia **«Encontrados X resultados, mostrando del 1 al 25»** (actualizándose a «mostrando del 1 al 50», etc. al cargar siguientes páginas) en lugar de mostrar el tamaño de página configurado.
  - En fuentes sin total explícito con más páginas disponibles indica «Mostrando resultados del 1 al 25 (hay más disponibles)» y sincroniza la habilitación del botón *Siguientes resultados* con el total real.

---

## [1.6.10] - 2026-12-21

### Corregido
- **Error de descarga en macOS (M1/M2/M3 `arm64` e Intel `x86_64`)**:
  - Resuelto el fallo `Failed to allocate PyConfig structure! Unsupported python version?` (código `255`) al iniciar descargas o consultas con `yt-dlp_macos`.
  - Causa raíz: `ui_mpv.init_mpv_env()` dejaba `DYLD_LIBRARY_PATH` y `DYLD_FALLBACK_LIBRARY_PATH` apuntando a `Contents/Frameworks` (donde reside `libpython3.12.dylib` de la app), provocando que el binario `--onefile` de `yt-dlp_macos` (compilado con otra versión de Python) cargase el `libpython` del `.app`.
  - Ahora `ui_mpv` carga `libmpv` sin contaminar globalmente `DYLD_LIBRARY_PATH`, y todas las llamadas de subproceso usan `config_manager.get_clean_subprocess_env()`, eliminando variables de PyInstaller (`_PYI_*`, `_MEIPASS2`, `PYTHONHOME`, `PYTHONPATH`) y rutas `DYLD_*` del bundle.
  - Ampliado `--smoke-test` en GitHub Actions para inicializar `libmpv` primero y verificar después `yt-dlp --version`, `ffmpeg -version` y entorno limpio en ambas arquitecturas.

---

## [1.6.9] - 2026-12-18

### Añadido y Mejorado
- **Soporte nativo para macOS (Apple Silicon `arm64` e Intel `x86_64`) y compilación mediante GitHub Actions**:
  - Nuevas compilaciones nativas `.app` empaquetadas para macOS `arm64` (`YouTubeDownloader-macOS-arm64.zip`) y macOS `x86_64` (`YouTubeDownloader-macOS-x86_64.zip`) junto a la versión portable de Windows.
  - Detección automática de sistema operativo y arquitectura al iniciar: en macOS empaquetado los datos persistentes (`config`, favoritos y logs) y binarios descargables se alojan en `~/Library/Application Support/YouTubeDownloader` (respetando modo portable si existe junto al `.app`), y las rutas de herramientas y `libmpv` distinguen `/opt/homebrew` (`arm64`) y `/usr/local` (`x86_64`), mientras Windows conserva íntegramente su estructura portable.
  - Soporte multiplataforma completo para `libmpv` (`.dll`/`.dylib`), sonidos con fallback a `afplay`, detección de `VoiceOver`, apertura de archivos/carpetas en Finder (`open`), notificaciones nativas y descarga de `yt-dlp_macos` Nightly con auto-actualización diferenciada por plataforma y arquitectura (`mac_arm64_url` / `mac_x86_64_url`).
- **Búsqueda de canales como contenedor único**:
  - Al buscar enlaces directos de canal (como `@Cegatos`) o playlist, la aplicación vuelve a mostrar el elemento contenedor único para poder guardarlo en Favoritos (`Ctrl+B`), descargarlo completo (`Ctrl+D`) o pulsar `Enter` para ver sus vídeos.

---

## [1.6.8] - 2026-12-13

### Añadido y Mejorado
- **Carpeta de descarga configurable para YouTube Music**:
  - Nueva opción en *Opciones y Preferencias* (pestaña *Descargas*) para elegir una carpeta específica para descargas de YouTube Music (`destino_music_dir`).
  - Si se deja vacía, conserva automáticamente el comportamiento por defecto (subcarpeta `musica` dentro de la carpeta de descargas general).
- **Reproducción en MPV más rápida y resistente**:
  - Priorización de códecs compatibles por hardware (`avc1`/H.264) y deduplicación de consultas simultáneas en `streaming.py` para acelerar el arranque de reproducción.
  - Desactivación de `ytdl` sobre URLs directas ya resueltas y recuperación automática a flujo HLS (`m3u8_native`) con invalidación de caché si MPV recibe error HTTP al abrir el stream.
- **Corrección en búsqueda de canales y fallback de descargas**:
  - Resuelto el error al buscar directamente enlaces de canal con `@handle` en la ventana principal (`import re` en `main_search_mixin.py`).
  - Actualizado el método de extracción *Rápido / Estándar* (`default,-android_vr`) y añadido reintento automático sin `--extractor-args` en `YouTubeDownloader.descargar` ante errores de formatos no disponibles.

---

## [1.6.7] - 2026-12-11

### Corregido y Mejorado
- **Descripciones completas y consulta de enlaces más fiables**:
  - Extraído el helper unificado `_extraer_info_json` con `--ignore-no-formats-error` (y `'ignore_no_formats_error': True`) para `obtener_descripcion` y `obtener_canal_url`, evitando el fallo «No hay descripción disponible» cuando YouTube restringe formatos en ciertos clientes.
  - Aplicado también `--ignore-no-formats-error` en las consultas de metadatos de `buscar`, `extraer_info_contenedor` y `_extraer_flat_url`.
- **Actualización automática y transparente de `yt-dlp` al iniciar**:
  - Corregido el error de importación que impedía ejecutarse a `check_and_update_ytdlp_silently()` y reducida la espera tras el arranque a 3 segundos para comprobar silenciosamente en segundo plano la última versión Nightly al iniciar la app.
  - Unificada la resolución de ruta de destino (`get_ytdlp_download_target`) y añadido bloqueo con reemplazo atómico seguro (`_YTDLP_DOWNLOAD_LOCK`) en `streaming.py`, `updater.py` y `misc_dialogs.py`.

---

## [1.6.6] - 2026-12-10

### Añadido y Mejorado
- **Comprobación y cambio de favoritos de YouTube a YouTube Music**:
  - Nueva opción en el menú contextual **"Comprobar y cambiar a versión de YouTube Music"** disponible en canciones guardadas en favoritos desde vídeos de YouTube.
  - Emparejamiento inteligente contra YouTube Music (`buscar_coincidencia_youtube_music`): limpia etiquetas de vídeo (`Official Video`, `Videoclip Oficial`, `Lyrics`, `Remastered`, etc.) y nombres de canal (`VEVO`, `Official`), verifica coincidencia de título, artista y duración, prioriza la pista oficial de álbum frente a versiones en directo o de otros artistas y descarta falsos positivos.
  - Reemplazo seguro en disco conservando la posición exacta del elemento en la lista (`reemplazar_favorito`), con actualización en tiempo real de columnas, metadatos musicales (`artist`, `album`, `year`) y anuncio accesible tanto si encuentra coincidencia como si no la hay.

---

## [1.6.5] - 2026-11-28

### Añadido y Mejorado
- **Descarga en Formato Original (Audio y Vídeo)**:
  - Nueva opción *Audio (Formato original)* que extrae directamente la pista nativa de mayor calidad emitida por Google (Opus a ~160 kbps en WebM o AAC a 128 kbps en M4A) sin recodificar y con cero pérdida de compresión (*zero transcoding loss*), preservando carátula y metadatos.
  - Nueva opción *Vídeo (Formato original)* para obtener el mejor flujo nativo directo de audio y vídeo (VP9/AV1) sin forzar remuxing.
  - Selector de *Formato Original* accesible en la barra de búsqueda y configurable como opción por defecto en Preferencias (`Ctrl + O`).
- **Robustecimiento del Actualizador Automático**:
  - Corrección de delimitación y entrecomillado seguro en scripts de relevo para rutas de instalación que contienen espacios y caracteres especiales.
  - Verificación multicanal de confirmación de arranque (`--update-ready` y variable de entorno) garantizando que nunca se produzcan bucles de reversión.

---

## [1.6.4] - 2026-11-10

### Añadido y Mejorado
- **Búsqueda nativa y extracción completa de álbumes en YouTube Music**:
  - Consulta directa al endpoint de álbumes de Innertube (`/youtubei/v1/browse`) utilizando el identificador nativo de álbum (`browseId` / `MPREb_...`), devolviendo el repertorio íntegro de pistas numeradas en orden con duración y metadatos nativos.
  - Resolución inteligente por artista y nombre de álbum en búsquedas de texto cuando el identificador directo no está presente.
- **Menú contextual inteligente y adaptativo**:
  - Al abrir el menú contextual sobre cualquier pista de YouTube Music (en búsqueda o favoritos), se despliegan automáticamente opciones especializadas: *Canciones del mismo artista*, *Canciones del mismo álbum* y *Copiar enlace del artista*, en lugar de opciones no procedentes como vídeos del canal.
- **Paginación continua fluida (25 resultados exactos en YouTube Music)**:
  - Integración transparente con las continuaciones de Innertube, garantizando que YouTube Music entregue siempre la cantidad configurada en preferencias (25 resultados) y habilitando la paginación continua hacia adelante con *Siguientes resultados* (`Alt + S`).
  - Deduplicación automática por `videoId` para evitar pistas duplicadas en listas de resultados.
- **Columnas adaptativas y dinámicas para favoritos mixtos**:
  - En listas con vídeos y canciones combinados, las columnas se adaptan dinámicamente a `Canal / Artista` y `Detalle / Álbum`.
  - Recálculo automático instantáneo al eliminar elementos: si se eliminan todas las canciones, vuelve automáticamente a modo vídeo (`Canal`, `Visitas`), y viceversa.
- **Opciones avanzadas de carátula en descargas de audio**:
  - Nuevo selector de carátula en Preferencias: *Incrustada en archivo*, *Incrustada y archivo .jpg externo*, *Solo archivo .jpg externo* o *Sin carátula*.

---

## [1.6.3] - 2026-11-05

### Añadido
- **Extracción de transcripciones a texto (.txt) y traducción multilingüe**:
  - Implementada como gran novedad la extracción de subtítulos y transcripciones de los vídeos a formato texto (.txt).
  - Los archivos de transcripción generados se guardan directamente en la carpeta de descargas configurada en la aplicación.
  - Posibilidad de traducir el texto de la transcripción al idioma deseado, con soporte para:
    - Idioma original del vídeo (predeterminado)
    - Español (`es`)
    - Inglés (`en`)
    - Francés (`fr`)
    - Alemán (`de`)
    - Italiano (`it`)
    - Portugués (`pt`)
    - Catalán (`ca`)
    - Gallego (`gl`)
    - Euskera (`eu`)
    - Ruso (`ru`)
    - Chino (`zh`)
    - Japonés (`ja`)
    - Cualquier otro código de idioma ISO personalizado.
- **Selector de estrategia de extracción en la barra de menú y en Preferencias**:
  - Configuración accesible tanto desde la barra de menú (`Opciones` -> `Método de extracción yt-dlp`) como desde la ventana de `Preferencias` (`Ctrl + ,` / `F2`), permitiendo alternar al instante entre:
    - *Rápido / Estándar (`android,ios,web` - Recomendado)*: máxima velocidad y fiabilidad en vídeos y audios estándar.
    - *Compatibilidad extendida (`android,web,ios,visionos,tv`)*: resolución avanzada para directos finalizados y transmisiones complejas.
    - *Predeterminado de yt-dlp*: comportamiento estándar de la biblioteca sin restricciones de cliente.
- **Migración del motor de reproducción a MPV (libmpv)**:
  - Sustitución completa del motor VLC (`libvlc` y plugins asociados) por una integración nativa y optimizada con MPV (`libmpv-2.dll`).
  - reducción del consumo de memoria RAM en tiempo de ejecución.
  - Streaming con mayor fluidez, menor latencia de arranque y transiciones inmediatas entre pistas de audio y vídeo.
  - El subsistema de señalización acústica y sonidos del sistema (`sound_manager`) pasa a emplear MPV para redirección dedicada de dispositivos de audio.
  - Optimización del intervalo del tono suave de espera a 1.2 segundos para una respuesta acústica más dinámica y agradable.
- **Actualización automática silenciosa de yt-dlp**:
  - Comprobación y actualización periódica en segundo plano de `yt-dlp` a la última versión Nightly una vez cada 24 horas.
  - Proceso 100% transparente y desatendido: sin cuadros de diálogo modales, sin interrupciones en la interfaz y sin avisos sonoros molestos.
- **Reproductor en ventana independiente y cierre automático al finalizar**:
  - Nueva opción en Preferencias para elegir si el reproductor de vídeo se abre en una ventana independiente o si oculta la ventana principal. En modo independiente, el usuario puede seguir interactuando con la ventana principal mientras se reproduce (añadir vídeos a la cola, explorar canales o listas de favoritos).
  - Opción en Preferencias para cerrar automáticamente la ventana del reproductor al concluir la reproducción del vídeo o al terminar la cola de reproducción secuencial.
- **Mejoras de accesibilidad y nuevos atajos de teclado**:
  - En el reproductor, la tecla `P` pausa o reanuda la reproducción.
  - La barra espaciadora (`Espacio`) se reserva para accionar el botón o control que tenga el foco activo en el reproductor, conforme a los estándares de accesibilidad con lectores de pantalla.
  - Soporte de `Ctrl + Flecha Izquierda` o `Ctrl + P` para retroceder a la canción anterior.
  - Nuevo atajo `Alt + Flecha Izquierda` como alternativa directa a la tecla `Escape` para retroceder nivel a nivel en la navegación jerárquica de resultados y favoritos.
  - Tecla `Supr` en la lista de favoritos permite eliminar la lista temática activa si está vacía.

### Eliminado
- **Gestión de cuenta y cookies**:
  - Eliminación completa de la gestión de cuenta (inicio de sesión, extracción de cookies del navegador y archivos `cookies.txt`) tanto en la barra de menú como en la ventana de Preferencias, simplificando el flujo de uso y confiando en la nueva arquitectura de extracción de clientes nativos.

### Cambiado
- **Modularización interna del motor de descargas y búsquedas**:
  - Desacoplamiento de las rutinas de búsqueda hacia un nuevo módulo `downloader_search.py`, mejorando la mantenibilidad y reduciendo la complejidad del núcleo `downloader.py`.

---

## [1.6.2] - 2026-10-28
### Fixed
- Sonido de espera durante la actualización ahora usa Win32 `PlaySound` (winmm.dll) en lugar de `System.Media.SoundPlayer`, garantizando reproducción en sesiones ocultas sin ventana visible.
- Corrección del bucle de versión tras actualización: se asegura la integridad del EXE instalado.

## [1.6.1] - 2026-10-28

### Añadido
- **Navegación jerárquica       escalonada completa con la tecla Escape**:
  - Al explorar favoritos temáticos, canales y playlists anidadas, la tecla Escape retrocede ordenadamente paso a paso: vídeos -> listas del canal -> lista de favoritos -> 'Mis listas de favoritos' -> limpiar resultados.
  - Se garantiza que nunca se salte el nivel de 'Mis listas de favoritos' al regresar de listas temáticas.
- **Señalización sonora continua durante la actualización y descompresión**:
  - Durante el proceso de relevo, descompresión, verificación e inicio de la nueva versión tras una actualización, el instalador reproduce periódicamente el tono suave y armónico de espera en segundo plano, informando al usuario y facilitando el seguimiento del proceso a personas que utilicen lectores de pantalla.

### Cambiado
- **Optimización y depuración de listas de favoritos**:
  - Supresión de la lista automática 'Principal' cuando el usuario dispone de sus propias listas temáticas o cuando se encuentra vacía, evitando elementos redundantes junto a 'Todas las listas'.
  - Las listas de favoritos se pueden eliminar o gestionar con total libertad sin listas residuales forzadas por el sistema.

---

## [1.6.0] - 2026-10-27

### Añadido
- **Transición del sistema de actualizaciones a GitHub Releases**:
  - El sistema de comprobación de versiones en segundo plano y manual consulta el repositorio oficial en GitHub (`joseonce/youtube-downloader`) como servidor principal.
  - Para futuras versiones, las actualizaciones y paquetes ZIP portables se descargarán directamente desde GitHub Releases.
  - Se mantiene una arquitectura de respaldo redundante hacia `buscaapps.com` para garantizar disponibilidad continua si ocurren cortes o incidencias de red externas.
- **Descarga con redundancia y conmutación automática de servidores**:
  - Diálogo de actualización mejorado con soporte para servidores alternativos: si la descarga en un servidor falla, el actualizador conmuta de forma transparente al servidor de respaldo.

---

## [1.5.9] - 2026-10-20

### Añadido
- **Tecla Enter en la lista de resultados para reproducir**:
  - Al pulsar la tecla Enter (o doble clic) sobre cualquier elemento de la lista de resultados se reproduce de inmediato el elemento enfocado o se explora su catálogo si es una lista o canal, delegando la descarga al botón correspondiente o al atajo `Ctrl + D`.
- **Eliminación completa del menú Plataformas y compatibilidad universal por URL**:
  - Se suprime por completo el menú secundario Plataformas de la barra superior.
  - La descarga desde cualquier otra plataforma multimedia se realiza de forma directa y transparente pegando el enlace en la barra de búsqueda para cualquiera de los más de 2.000 servicios web compatibles con `yt-dlp`.
- **Mejoras internas en el ciclo de descarga y finalización de transferencias**:
  - Optimización integral en la gestión de eventos y estado al concluir las descargas en curso, asegurando la detención instantánea de las señales acústicas de espera, sincronización inmediata de la botonera (habilitando 'Descargar' y desactivando 'Cancelar') y emisión puntual del aviso sonoro de finalización.
- **Mejoras internas en la gestión, navegación y menús de listas de reproducción y canales**:
  - Perfeccionamiento en la resolución y apertura interna de elementos contenedores al pulsar la tecla Enter o Intro, facilitando una exploración ágil y fluida de sus contenidos y la plena disponibilidad de todos sus menús contextuales y operaciones asociadas.
- **Señal acústica contundente y con mayor volumen al finalizar descargas**:
  - Nuevo sonido armónico y vibrante (`completado.wav`) con una amplitud optimizada (~75%) que suena nítidamente al terminar todas las descargas activas en curso.
  - Detiene el sonido de espera previo y garantiza retroalimentación sonora inmediata tanto por VLC como por el subsistema de sonido del sistema operativo.
- **Sincronización de versión a 1.5.9 y actualización automática**:
  - Incremento de la versión a 1.5.9 en ejecutable, manifiesto y servidor para habilitar la auto-actualización fluida en instalaciones existentes con versión 1.5.8.
- **Limpieza automática de extensiones multimedia redundantes en títulos y descargas**:
  - Detecta y elimina extensiones de vídeo o audio que los creadores hayan incluido en el título original del contenido en YouTube (ej. `.flv`, `.mp4`, `.mp3`, `.avi`, `.mkv`, etc.).
  - Evita que las descargas queden con doble extensión redundante y confusa como `nombre.flv.mp3` o `cancion.mp3.mp3`, garantizando archivos finales limpios y directamente reconocibles por reproductores y el explorador de archivos.
- **Recuperación automática de foco en el reproductor tras cambio de tarea**:
  - Al cambiar de aplicación o tarea en Windows (`Alt + Tab`) y regresar a YouTubeDownloader con el reproductor abierto, la aplicación eleva automáticamente la ventana del reproductor y le transfiere el foco.
  - Permite retomar el control inmediato de la reproducción, conmutar vídeo con `F11`, pausar/reanudar con `Espacio` o `P`, variar velocidad con `F6`/`F7` y usar todos los atajos sin quedar atrapado en la ventana principal.
  - Delegación de atajos de control multimedia desde la ventana principal como salvaguarda adicional si el usuario interactúa con ella.
- **Dispositivo de salida de audio exclusivo para el reproductor con total aislamiento de locuciones TTS**:
  - Nuevo grupo accesible 'Dispositivo de salida de audio' dentro de la pestaña 'Reproducción y Favoritos' en Preferencias (`Ctrl + ,` / `F2`).
  - La redirección de dispositivo aplica de manera exclusiva al reproductor multimedia integrado.
  - Las locuciones TTS y los lectores de pantalla (NVDA, JAWS, Narrador de Windows) no son afectados por dicho cambio, manteniéndose siempre en su dispositivo habitual del sistema.
- **Emisión de locuciones TTS condicionada al foco activo de la aplicación**:
  - Las salidas de voz y anuncios para lectores de pantalla solo se emiten cuando alguna ventana de YouTubeDownloader tiene el foco en primer plano.
  - Si el usuario está trabajando en otra aplicación (navegador, procesador de textos, etc.), las locuciones en segundo plano se silencian automáticamente para evitar interferencias auditivas indeseadas.
- **Detección inteligente de lectores de pantalla y modo de locuciones configurable**:
  - Los usuarios videntes ya no escucharán locuciones de voz sintética: la aplicación detecta automáticamente si hay un lector de pantalla activo (NVDA, JAWS, Dolphin, Narrador de Windows) y, en su defecto, silencia las locuciones SAPI5.
  - Nuevo grupo accesible en Preferencias (`Ctrl + ,` / `F2`) dentro de la pestaña 'Reproducción y Favoritos' para configurar el modo de locuciones: 'Automático (solo si se detecta un lector activo)', 'Siempre activadas' o 'Desactivadas'.
- **Búsqueda y pegado directo de canales y listas como contenedores únicos**:
  - Al pegar o buscar la URL de un canal o lista de reproducción, la aplicación muestra el contenedor como un único resultado con su nombre y estadísticas en lugar de expandir directamente sus vídeos.
  - Permite descargar todo el canal o la lista completa con `Ctrl + D` o el botón 'Descargar' con sugerencia automática de subcarpeta con el nombre del contenedor.
  - Permite añadir el canal o lista a favoritos con `Ctrl + F` o moverlo con `Ctrl + M`.
  - Permite pulsar `Enter` o doble clic para explorar el contenido de sus vídeos en la jerarquía de navegación.

---

## [1.5.7] - 2026-10-15

### Añadido
- **Coherencia y reorganización estructural de menús sin duplicidades**:
  - Nuevo menú dedicado `Reproducción` (`Alt + R`) que centraliza todas las opciones de previsualización continua y cola de reproducción.
  - Eliminación de entradas redundantes y duplicadas en los menús `Edición` y `Favoritos`.
  - Inclusión del atajo de teclado global `Ctrl + M` en la tabla de aceleradores para alternar de lista de favoritos.
- **Control accesible de velocidad de reproducción (F6 y F7)**:
  - Atajos `F6` (disminuir -0,1x hasta 0,5x) y `F7` (aumentar +0,1x hasta 2,0x) con locución concisa para lectores de pantalla (`0,8`, `1,2`).
  - Configuración de velocidad predeterminada en Preferencias y retención durante la reproducción en lista.
- **Atenuación contextual dinámica e inteligente de menús y botonera**:
  - `Reproducir toda la lista continua (Ctrl+L)` y `Descargar todos los vídeos (Ctrl+Shift+D)` se atenúan automáticamente cuando la lista contiene 1 o 0 elementos.
  - `Marcar o desmarcar elemento (Espacio)`, `Seleccionar todos (Ctrl+A)`, `Deseleccionar todos` e `Invertir selección` se atenúan automáticamente con 1 solo ítem o lista vacía.
  - `Ver cola (Ctrl+J)`, `Reproducir cola (Ctrl+Shift+Q)` y `Vaciar cola` se atenúan en tiempo real mientras la cola esté vacía.
  - Botones y menús de descarga y reproducción se atenúan cuando la lista no contiene elementos.
- **Navegación multimedia en el reproductor (Ctrl+P / Ctrl+N)**:
  - Atajos `Ctrl + P` para pista anterior y `Ctrl + N` para pista siguiente en el reproductor.
  - Tecla `P` para pausar o reanudar reproducción, manteniendo `N` también como acceso rápido para siguiente.
- **Ventana accesible para ver y gestionar la cola de reproducción**:
  - Tecla `Q` y botón "Ver cola" en el reproductor para desplegar el listado completo de temas en cola.
  - Atajo `Ctrl + J`, botón "Ver cola..." en la ventana principal y opciones en los menús Archivo, Edición, Favoritos y contextual.
  - Eliminación de pistas de la cola con la tecla `Supr` (`Delete`) con locución informativa al lector de pantalla de los elementos restantes.
  - Salto y reproducción inmediata de cualquier tema seleccionado con la tecla `Enter`.
- **Cola de reproducción secuencial entre múltiples listas y búsquedas**:
  - Atajo global `Ctrl + Q` y botón accesible "Añadir a la cola" para enviar vídeos seleccionados a una lista de espera.
  - Atajo global `Ctrl + Shift + Q` y botón accesible "Reproducir cola" para escuchar secuencialmente todos los temas acumulados.
  - Compatibilidad dinámica: si el reproductor multimedia ya está en ejecución, añadir nuevos elementos a la cola los inserta en tiempo real al final de la lista activa con pre-buffering predictivo continuo.
  - Opción de vaciar cola de reproducción desde menús y ventana principal.
- **Anuncio progresivo de descargas añadidas en curso**:
  - Al solicitar la descarga de nuevos elementos mientras ya hay descargas activas, el lector de pantalla anuncia de forma inmediata el total de descargas acumuladas: `"2 descargas"`, `"3 descargas"`, etc.
- **Descarga unificada de colecciones completas**:
  - Atajo `Ctrl + Shift + D` ("Descargar todos los vídeos de esta lista / canal / lista de favoritos").
  - Menú contextual coherente y adaptativo según el tipo de elemento enfocado.
- **Resumen conciso en diálogo de subcarpeta**:
  - Locución y texto resumidos al solicitar el nombre de la carpeta para lotes de descarga (`"Subcarpeta para X vídeos:"`).

---

## [1.5.6] - 2026-10-15

### Añadido
- **Modo Aleatorio (Shuffle) en el Reproductor**:
  - Atajo de teclado `A` y botón interactivo para alternar el modo aleatorio de reproducción continua.
- **Nuevos controles y atajos en el Reproductor**:
  - Tecla `P` para pausar/reanudar y tecla `S` para detener por completo la reproducción.
  - Botón accesible "Detener" en los controles.
  - Barra espaciadora liberada para accionar cualquier botón enfocado en la interfaz.
- **Navegación jerárquica con Escape en Favoritos y exploración profunda**:
  - Retroceso escalonado paso a paso por toda la ruta de exploración.

---

## [1.5.5] - 2026-10-13

### Añadido
- **Atajo F8 para anunciar porcentaje del vídeo bajo demanda**:
  - Al pulsar la tecla `F8` en la ventana principal mientras se está descargando un vídeo (o varios en cola), el sintetizador de voz anuncia el porcentaje actual de descarga alcanzado (por ejemplo, "45 por ciento" o "[1/3] 45 por ciento"). Si no hay descargas activas, anuncia "No hay ninguna descarga en curso".
  - En el reproductor multimedia (VLC), la tecla `F8` anuncia el porcentaje de reproducción del vídeo actual (por ejemplo, "35 por ciento"), completando la terna de atajos accesibles junto a `F9` (tiempo transcurrido) y `F10` (tiempo restante).
- **Sonido de espera armónico durante la descarga de descripciones**:
  - Al consultar la descripción de un vídeo, lista de reproducción o canal desde el menú contextual, se emite periódicamente el tono suave y armónico de espera (`espera.wav`) mientras la información se descarga en segundo plano, proporcionando feedback sonoro inmediato a personas ciegas o con lectores de pantalla.
  - El sonido se detiene automáticamente en cuanto se recibe la descripción o al cerrar el diálogo.
  - Respeta la configuración de sonido de espera en Preferencias (`sonido_espera_descarga`).

---

## [1.5.4] - 2026-10-13

### Optimizado
- **Barra de progreso del reproductor excluida del tabulador**:
  - La barra de progreso de reproducción (`slider_pos`) ha sido excluida de la navegación secuencial con la tecla Tabulador (`AcceptsFocusFromKeyboard` desactivado y remoción de `WS_TABSTOP`).
  - Esto evita paradas y lecturas innecesarias para personas ciegas o usuarias de lectores de pantalla (NVDA, JAWS), quienes cuentan con atajos de teclado dedicados para desplazarse en el tiempo (`Flechas Izquierda/Derecha`, atajos extendidos, `F9`/`F10` y `Espacio`).
  - La barra permanece plenamente operativa para visualización y arrastre con el ratón por personas videntes.
- **Diálogo de subcarpeta condicionado a descargas múltiples y sugerencia inteligente**:
  - El diálogo para elegir u organizar archivos en una subcarpeta ahora solo se muestra cuando hay más de una descarga seleccionada (por ejemplo, múltiples vídeos marcados con la barra espaciadora o seleccionados por lotes).
  - Al descargar un único elemento (tanto desde la lista de resultados como desde una lista de favoritos), la descarga se inicia directamente en la carpeta predeterminada de descargas sin abrir el diálogo emergente, agilizando el flujo de trabajo.
  - **Sugerencia inteligente de subcarpeta**: Si se guardan múltiples vídeos de una lista (favoritos, listas de reproducción de YouTube, Ver más tarde o Historial), la subcarpeta sugerida es automáticamente el nombre de dicha lista. Si los vídeos no pertenecen a una lista (por ejemplo, vídeos de un canal o resultados de una búsqueda general), la sugerencia es el nombre del canal al que pertenecen. Se evita además la aparición de URLs en crudo como sugerencia.

### Añadido
- **Navegación jerárquica nivel a nivel con la tecla Escape**:
  - Al explorar el contenido en profundidad (por ejemplo, desde una lista de favoritos acceder a un canal, desde el canal a sus listas de reproducción y desde una lista a sus vídeos), pulsar la tecla `Escape` (o `Alt + Flecha Izquierda`) retrocede de forma escalonada al nivel inmediatamente anterior (vídeos -> listas -> canal -> favoritos).
  - Preserva fielmente la selección, posición del cursor y elementos marcados en cada nivel previo para no perder el contexto de navegación.
  - Al alcanzar el nivel raíz (la lista inicial de favoritos o la búsqueda principal), una pulsación adicional de `Escape` limpia los resultados y devuelve el foco al campo de búsqueda.
  - Anuncia adecuadamente al lector de pantalla cada transición de nivel y el número de elementos restaurados.
- **Visualización contextual de descripciones para vídeos, listas y canales**:
  - Nueva opción en el menú contextual de cada elemento de la lista adaptada a su contexto: "Descripción del vídeo", "Descripción de la lista" o "Descripción del canal".
  - Diálogo accesible que presenta la descripción completa con botón para copiar al portapapeles y botón para aceptar y salir.
  - Carga asíncrona en segundo plano con soporte y anuncios inmediatos para lectores de pantalla (NVDA, JAWS).
- **Sonido de espera periódico y continuo durante las descargas**:
  - Nuevo módulo `sound_manager.py` que genera y emite un pulso armónico sutil y no intrusivo (`espera.wav`, 523 Hz, ~90 ms a bajo volumen) cada 2 segundos mientras las descargas se procesan en segundo plano.
  - Compatible y respetuoso con lectores de pantalla (NVDA, JAWS).
  - Casilla configurable en Preferencias (`Ctrl + ,` / `F2`) -> pestaña *Descargas*.

---

## [1.5.3] - 2026-10-11

### Añadido
- **Cambiar elementos de una lista de favoritos a otra**:
  - Al abrir el menú contextual de un elemento que se encuentra en favoritos (tanto en la vista de favoritos como en resultados), aparece la opción/submenú "Cambiar de lista de favoritos".
  - Muestra todas las listas existentes (indicando cuál es la actual), la opción "[+] Nueva lista..." para crear una lista sobre la marcha y la opción de seleccionarla mediante diálogo accesible.
  - Al seleccionar la lista de destino, el elemento se añade a esa lista elegida y se elimina de la anterior.
  - **Soporte de movimiento por lotes y control de favoritos**: si hay varios elementos marcados/seleccionados (con la barra espaciadora o `Ctrl + A`), se moverán simultáneamente a la nueva lista elegida. Si el elemento o ninguno de los elementos seleccionados está en favoritos, la opción "Cambiar de lista" no se muestra ni se permite, ofreciendo únicamente "Añadir a favoritos" (ya que no se puede cambiar algo que no está en ninguna lista).
  - Nuevo atajo de teclado accesible **`Ctrl + M`** para cambiar de lista de favoritos los elementos que ya pertenezcan a alguna lista.
- **Copiar enlace del vídeo en reproducción (Ctrl + Shift + C)**:
  - Posibilidad de copiar al portapapeles el enlace del vídeo actualmente en reproducción pulsando el atajo `Ctrl + Shift + C` (o `Ctrl + C`).
  - Nuevo botón "Copiar enlace (Ctrl+Shift+C)" integrado directamente en los controles de reproducción.
  - Atajo `Ctrl + Shift + C` registrado también globalmente en la ventana principal.

---

## [1.5.2] - 2026-10-11

### Añadido
- **Organización automática en subcarpetas para descargas múltiples**:
  - Al descargar varios vídeos seleccionados o una lista completa de favoritos, la aplicación pregunta en qué subcarpeta de la carpeta predeterminada se desean guardar los archivos.
  - Se sugiere automáticamente el nombre de la lista de favoritos o los términos de búsqueda, permitiendo también dejar el campo en blanco para guardar directamente en la carpeta principal.
- **Nuevos formatos de audio de alta fidelidad (FLAC y WAV)**:
  - Formato `Audio FLAC (Sin pérdida)`: audio de calidad de estudio sin compresión destructiva.
  - Formato `Audio WAV (PCM sin comprimir)`: audio digital en forma de onda pura.
  - Disponibles tanto en el desplegable de descarga de la ventana principal (`Alt + F`) como en las opciones de formato predeterminado en Preferencias (`Ctrl + P`).

### Optimizado
- **Reproducción de audio instantánea y transiciones inmediatas**:
  - Precarga predictiva en segundo plano al seleccionar o recorrer cualquier elemento de la lista de resultados, eliminando tiempos de espera al pulsar Reproducir.
  - Pipeline de precarga continua de hasta 2 pistas en el reproductor multimedia: transiciones instantáneas al saltar entre canciones con la tecla `N`.
  - Caché persistente en memoria para URLs de streaming, evitando demoras de red al repetir o navegar entre pistas previas y siguientes.

---

## [1.5.1] - 2026-10-10

### Añadido
- **Soporte completo para Cookies y Autenticación de sesiones**:
  - Opción de extraer automáticamente cookies desde navegadores instalados (Firefox, Chrome, Edge, Brave, Opera, Vivaldi).
  - Soporte para cargar archivos de cookies exportados en formato `cookies.txt`.
  - Botón "Probar conexión" en la pestaña de Sesión/Cookies de Preferencias para verificar el acceso y validez de la sesión configurada.
  - Permite descargar y reproducir vídeos con restricciones de edad, contenido privado accesible por la cuenta o bloqueos temporales por peticiones.
- **Limpieza rápida con tecla Escape**:
  - En la lista de resultados de búsqueda, pulsar `Escape` borra los resultados y restablece la vista al estado inicial.
  - Si la lista ya se encuentra vacía o limpia, pulsar `Escape` no emite mensajes ni interrumpe la síntesis del lector de pantalla.

### Optimizado
- **Rendimiento y velocidad de reproducción (Streaming)**:
  - Reducción de latencia de red y pre-buffering (`network-caching`, `file-caching`, `live-caching` ajustados).
  - Detención instantánea y no bloqueante del reproductor VLC al saltar entre pistas cuando la reproducción de vídeo está desactivada.
- **Diálogo de actualización de yt-dlp**:
  - Al pulsar `Ctrl + U`, si yt-dlp ya está en su versión más reciente, el botón "Actualizar" se oculta automáticamente, mostrando únicamente la opción de Aceptar o cerrar cómodamente con `Escape`.

### Documentación
- Actualizados el Manual de Usuario (`docs/manual.html`, `docs/manual.md`) y la Guía de Atajos (`docs/atajos.html`, `docs/atajos.md`) con explicaciones detalladas sobre el uso de cookies y extensiones de navegador recomendadas.

---

## [1.5.0] - 2026-10-09

### Añadido
- **Eliminación de favoritos mediante la tecla Supr (Delete)**:
  - Posibilidad de eliminar elementos de una lista de favoritos directamente pulsando `Supr` en la lista de resultados o desde el reproductor multimedia.
- **Confirmación antes de eliminar favoritos**:
  - Petición de confirmación antes de borrar un elemento para prevenir eliminaciones accidentales.
  - Opción configurable desde el diálogo de Opciones y Preferencias (`F2` / `Ctrl + ,`), activada por defecto.

---

## [1.4.9] - 2026-10-08

### Optimizado
- Sistema de actualización transaccional y atómica para evitar bloqueos en entornos portables de Windows.
- Prevención de bloqueos al descargar dependencias de lectores de pantalla.

---

## [1.4.6] - 2026-10-07

### Añadido
- Gestión modular de listas de favoritos guardadas en ficheros `.json` independientes (`config/favoritos/`).
- Reproductor integrado con streaming continuo y modo solo audio rápido (`F11`).
