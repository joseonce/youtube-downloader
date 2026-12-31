"""
Proxy HTTP local de streaming por bloques (Range) con precarga en segundo plano.

YouTube CDN (googlevideo.com/videoplayback) limita las conexiones HTTP GET continuas
de larga duración a ~25-40 KB/s (~1.5x tiempo real), lo que impide llenar el búfer de
MPV y provoca pausas largas al avanzar en vídeos extensos.

Este módulo sirve un endpoint local en 127.0.0.1 con soporte completo de HTTP Range
(206 Partial Content) que:
- Divide el stream remoto en bloques acotados (2 MiB) descargados mediante cabeceras
  Range (eludiendo el throttling y logrando varios MB/s).
- Precarga continuamente en segundo plano los bloques siguientes a la posición actual
  de lectura (hasta ~48 MiB por delante) con trabajadores paralelos.
- Al saltar (seek) a cualquier punto del vídeo, sirve inmediatamente el bloque destino
  y reorienta la precarga en segundo plano desde la nueva posición.
- Libera la caché y detiene los hilos al cambiar de pista o cerrar el reproductor.
"""

from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import logging
import re
import threading
import time
import urllib.error
import urllib.request
import uuid

from config_manager import urlopen_with_ssl

logger = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

CHUNK_SIZE = 1 * 1024 * 1024        # 1 MiB por bloque (menor latencia al saltar y sin throttling)
INITIAL_PROBE_SIZE = 256 * 1024     # 256 KiB para la sonda inicial si no viene clen=
PREFETCH_AHEAD_CHUNKS = 48          # Hasta 48 MiB precargados por delante de la lectura
MAX_CACHED_CHUNKS = 96              # Tope de 96 MiB en RAM por stream (LRU por ventana)
PREFETCH_WORKERS = 3                # 3 hilos paralelos de precarga por stream
MAX_ACTIVE_STREAMS = 4              # Máximo de streams registrados simultáneamente


def should_proxy_url(url: str) -> bool:
    """Indica si la URL conviene servirla a través del proxy local de bloques Range."""
    if not url or not isinstance(url, str):
        return False
    low = url.lower()
    if not (low.startswith("http://") or low.startswith("https://")):
        return False
    if "127.0.0.1" in low or "localhost" in low:
        return False
    # No interferir con manifiestos HLS/DASH segmentados
    if ".m3u8" in low or "hls_playlist" in low or "dash" in low and "manifest" in low:
        return False
    return "googlevideo.com/videoplayback" in low


def _parse_total_from_content_range(cr_header: str):
    if not cr_header:
        return None
    m = re.search(r'/(\d+)\s*$', str(cr_header))
    if m:
        try:
            return int(m.group(1))
        except Exception:
            return None
    return None


class _ChunkedRemoteStream:
    """Gestiona la caché de bloques y la precarga en segundo plano de un stream remoto."""

    def __init__(self, remote_url: str, chunk_size: int = None,
                 prefetch_ahead: int = None,
                 max_cached_chunks: int = None):
        self.remote_url = remote_url
        self.chunk_size = int(CHUNK_SIZE if chunk_size is None else chunk_size)
        self.prefetch_ahead = int(PREFETCH_AHEAD_CHUNKS if prefetch_ahead is None else prefetch_ahead)
        self.max_cached_chunks = int(MAX_CACHED_CHUNKS if max_cached_chunks is None else max_cached_chunks)

        self.total_size = None
        self.content_type = "application/octet-stream"
        self.probe_error = None

        self._lock = threading.Lock()
        self._chunks = OrderedDict()   # chunk_idx -> bytes
        self._inflight = {}            # chunk_idx -> threading.Event
        self._failed_once = {}         # chunk_idx -> last_error_ts
        self._cursor_chunk = 0
        self._closed = False
        self._wake_prefetch = threading.Event()
        self._workers = []

    def _fetch_range(self, start: int, end: int, timeout: float = 15.0):
        """Descarga un rango exacto [start, end] inclusivo del servidor remoto."""
        req = urllib.request.Request(
            self.remote_url,
            headers={
                "User-Agent": _USER_AGENT,
                "Range": f"bytes={start}-{end}",
            },
        )
        with urlopen_with_ssl(req, timeout=timeout, urlopen_fn=urllib.request.urlopen) as resp:
            ctype = resp.headers.get("Content-Type")
            if ctype:
                self.content_type = ctype.split(";")[0].strip() or self.content_type
            cr = resp.headers.get("Content-Range")
            total = _parse_total_from_content_range(cr)
            if total is None and resp.status == 200:
                cl = resp.headers.get("Content-Length")
                if cl and str(cl).isdigit():
                    total = int(cl)
            if total is not None and total > 0:
                self.total_size = total

            chunks_buf = []
            expected = (end - start + 1)
            got = 0
            while not self._closed:
                to_read = min(65536, max(1, expected - got))
                piece = resp.read(to_read)
                if not piece:
                    break
                chunks_buf.append(piece)
                got += len(piece)
                if got >= expected:
                    break
            return b"".join(chunks_buf)

    def ensure_probed(self) -> bool:
        """Obtiene el tamaño total del archivo y precarga el bloque inicial."""
        if self.total_size is not None:
            return True
        if self._closed:
            return False

        # Comprobar si el parámetro clen= ya viene en la URL de YouTube
        m_clen = re.search(r'[?&]clen=(\d+)', self.remote_url)
        if m_clen:
            try:
                val = int(m_clen.group(1))
                if val > 0:
                    self.total_size = val
            except Exception:
                pass

        # Si no tenemos clen, hacer una sonda rápida del primer bloque
        if self.total_size is None:
            try:
                data = self._fetch_range(0, INITIAL_PROBE_SIZE - 1, timeout=12.0)
                if self.total_size is None and data:
                    self.total_size = len(data)
            except Exception as e:
                self.probe_error = str(e)
                logger.warning(f"[StreamProxy] Error en sonda inicial: {e}")
                return False

        self.start_prefetchers()
        return self.total_size is not None and self.total_size > 0

    def start_prefetchers(self):
        with self._lock:
            if self._closed or self._workers:
                return
            for i in range(PREFETCH_WORKERS):
                t = threading.Thread(
                    target=self._prefetch_loop,
                    name=f"StreamPrefetch-{i}",
                    daemon=True,
                )
                self._workers.append(t)
                t.start()
            self._wake_prefetch.set()

    def _num_chunks(self) -> int:
        if not self.total_size:
            return 0
        return (self.total_size + self.chunk_size - 1) // self.chunk_size

    def _evict_if_needed_locked(self):
        """Mantiene la caché acotada conservando los bloques cercanos al cursor actual."""
        while len(self._chunks) > self.max_cached_chunks:
            # Preferir desalojar el bloque más alejado del cursor actual (sin tocar bloque 0 ni último bloque si es posible)
            last_idx = self._num_chunks() - 1
            worst_k = None
            worst_score = -1
            for k in self._chunks.keys():
                if k == self._cursor_chunk:
                    continue
                # Dar prioridad a bloques delante del cursor (dentro de la ventana de lectura)
                if self._cursor_chunk <= k <= self._cursor_chunk + self.prefetch_ahead:
                    score = k - self._cursor_chunk
                elif k == 0 or k == last_idx:
                    score = self.prefetch_ahead + 10
                else:
                    score = 100000 + abs(k - self._cursor_chunk)
                if score > worst_score:
                    worst_score = score
                    worst_k = k
            if worst_k is None:
                self._chunks.popitem(last=False)
            else:
                self._chunks.pop(worst_k, None)

    def get_chunk(self, chunk_idx: int, update_cursor: bool = False):
        """Obtiene el bloque `chunk_idx` desde caché o descargándolo mediante HTTP Range."""
        if self._closed or chunk_idx < 0:
            return None
        if self.total_size is not None:
            max_idx = self._num_chunks() - 1
            if chunk_idx > max_idx:
                return b""

        wait_ev = None
        is_owner = False

        with self._lock:
            if update_cursor:
                if self._cursor_chunk != chunk_idx:
                    self._cursor_chunk = chunk_idx
                    self._wake_prefetch.set()
                else:
                    self._wake_prefetch.set()

            if chunk_idx in self._chunks:
                self._chunks.move_to_end(chunk_idx)
                return self._chunks[chunk_idx]

            existing_ev = self._inflight.get(chunk_idx)
            if existing_ev is not None:
                wait_ev = existing_ev
            else:
                wait_ev = threading.Event()
                self._inflight[chunk_idx] = wait_ev
                is_owner = True

        if not is_owner:
            wait_ev.wait(timeout=20.0)
            with self._lock:
                if chunk_idx in self._chunks:
                    self._chunks.move_to_end(chunk_idx)
                    return self._chunks[chunk_idx]
            if self._closed:
                return None
            # Si el propietario falló, reintentar una vez
            return self._download_chunk_direct(chunk_idx)

        try:
            data = self._download_chunk_direct(chunk_idx)
            if data is not None and not self._closed:
                with self._lock:
                    self._chunks[chunk_idx] = data
                    self._chunks.move_to_end(chunk_idx)
                    self._evict_if_needed_locked()
            return data
        finally:
            with self._lock:
                if self._inflight.get(chunk_idx) is wait_ev:
                    self._inflight.pop(chunk_idx, None)
            wait_ev.set()

    def _download_chunk_direct(self, chunk_idx: int):
        start = chunk_idx * self.chunk_size
        if self.total_size is not None:
            if start >= self.total_size:
                return b""
            end = min(start + self.chunk_size - 1, self.total_size - 1)
        else:
            end = start + self.chunk_size - 1

        for attempt in range(2):
            if self._closed:
                return None
            try:
                data = self._fetch_range(start, end, timeout=15.0)
                if data:
                    return data
            except urllib.error.HTTPError as he:
                if he.code in (403, 404, 410, 416):
                    logger.warning(f"[StreamProxy] HTTP {he.code} en chunk {chunk_idx} ({start}-{end})")
                    return None
                if attempt == 0:
                    time.sleep(0.2)
            except Exception as e:
                if attempt == 0:
                    time.sleep(0.2)
                else:
                    logger.debug(f"[StreamProxy] Error descargando chunk {chunk_idx}: {e}")
        return None

    def _pick_next_prefetch_chunk(self):
        with self._lock:
            if self._closed or not self.total_size:
                return None
            total_chunks = self._num_chunks()
            start_c = self._cursor_chunk
            end_c = min(total_chunks, start_c + self.prefetch_ahead + 1)
            now = time.time()
            for c in range(start_c, end_c):
                if c in self._chunks or c in self._inflight:
                    continue
                fail_ts = self._failed_once.get(c)
                if fail_ts and (now - fail_ts) < 5.0:
                    continue
                ev = threading.Event()
                self._inflight[c] = ev
                return c, ev
        return None

    def _prefetch_loop(self):
        while not self._closed:
            picked = self._pick_next_prefetch_chunk()
            if not picked:
                self._wake_prefetch.wait(timeout=0.4)
                self._wake_prefetch.clear()
                continue
            chunk_idx, ev = picked
            try:
                data = self._download_chunk_direct(chunk_idx)
                with self._lock:
                    if data is not None and not self._closed:
                        self._chunks[chunk_idx] = data
                        self._chunks.move_to_end(chunk_idx)
                        self._failed_once.pop(chunk_idx, None)
                        self._evict_if_needed_locked()
                    else:
                        self._failed_once[chunk_idx] = time.time()
            finally:
                with self._lock:
                    if self._inflight.get(chunk_idx) is ev:
                        self._inflight.pop(chunk_idx, None)
                ev.set()

    def get_stats(self) -> dict:
        with self._lock:
            cached = len(self._chunks)
            ahead = sum(1 for k in self._chunks if k >= self._cursor_chunk)
            return {
                "total_size": self.total_size,
                "cached_chunks": cached,
                "cached_bytes": sum(len(v) for v in self._chunks.values()),
                "ahead_chunks": ahead,
                "cursor_chunk": self._cursor_chunk,
            }

    def close(self):
        self._closed = True
        self._wake_prefetch.set()
        with self._lock:
            for ev in self._inflight.values():
                ev.set()
            self._inflight.clear()
            self._chunks.clear()


class _StreamProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        return  # Silenciar logs HTTP por consola

    def _get_stream(self):
        path = (self.path or "").split("?", 1)[0]
        if not path.startswith("/s/"):
            return None
        token = path[3:].strip("/")
        return self.server.proxy_manager._get_stream_by_token(token)

    def do_HEAD(self):
        self._handle_request(send_body=False)

    def do_GET(self):
        self._handle_request(send_body=True)

    def _handle_request(self, send_body: bool):
        stream = self._get_stream()
        if not stream or stream._closed:
            self.send_error(404, "Stream not found")
            return

        if not stream.ensure_probed():
            self.send_error(502, "Upstream probe failed")
            return

        total = stream.total_size
        range_hdr = self.headers.get("Range")
        start = 0
        end = total - 1
        status_code = 200

        if range_hdr:
            m = re.match(r'bytes=(\d*)-(\d*)', range_hdr.strip())
            if m:
                s_str, e_str = m.group(1), m.group(2)
                if s_str and e_str:
                    start = int(s_str)
                    end = min(int(e_str), total - 1)
                elif s_str:
                    start = int(s_str)
                    end = total - 1
                elif e_str:
                    suffix = int(e_str)
                    start = max(0, total - suffix)
                    end = total - 1
                if start >= total or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status_code = 206

        content_length = end - start + 1
        self.send_response(status_code)
        self.send_header("Content-Type", stream.content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(content_length))
        if status_code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        self.send_header("Connection", "close")
        self.end_headers()

        if not send_body:
            return

        pos = start
        csize = stream.chunk_size
        # Evitar mover el cursor de precarga si MPV solo está leyendo el índice final del archivo (moov/Cues)
        is_tail_probe = (total > 2 * csize) and (start >= total - csize) and (content_length <= csize)

        try:
            while pos <= end and not stream._closed:
                c_idx = pos // csize
                c_offset = pos % csize
                data = stream.get_chunk(c_idx, update_cursor=(not is_tail_probe))
                if not data:
                    break
                if c_offset >= len(data):
                    break
                slice_end = min(len(data), c_offset + (end - pos + 1))
                sub_pos = c_offset
                while sub_pos < slice_end and not stream._closed:
                    sub_end = min(slice_end, sub_pos + 65536)
                    self.wfile.write(memoryview(data)[sub_pos:sub_end])
                    written = sub_end - sub_pos
                    sub_pos = sub_end
                    pos += written
                    if written <= 0:
                        break
            try:
                self.wfile.flush()
            except Exception:
                pass
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            # MPV cierra la conexión anterior inmediatamente al hacer seek: es completamente normal
            pass


class _StreamProxyServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, manager):
        self.proxy_manager = manager
        super().__init__(("127.0.0.1", 0), _StreamProxyHandler)


class LocalStreamProxyManager:
    """Singleton que gestiona el servidor HTTP local y los streams precargados activos."""

    def __init__(self):
        self._lock = threading.Lock()
        self._server = None
        self._server_thread = None
        self._port = None
        self._streams = OrderedDict()  # token -> _ChunkedRemoteStream

    def _ensure_server(self):
        with self._lock:
            if self._server is not None:
                return self._port
            srv = _StreamProxyServer(self)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, name="LocalStreamProxy", daemon=True)
            t.start()
            self._server = srv
            self._server_thread = t
            self._port = port
            return port

    def register_stream(self, remote_url: str, start_prefetch: bool = True):
        """
        Registra una URL remota de googlevideo.com y devuelve (local_url, token).
        Si la URL no es candidata a proxy (ej. HLS o archivo local), devuelve (remote_url, None).
        """
        if not should_proxy_url(remote_url):
            return remote_url, None
        try:
            port = self._ensure_server()
            token = uuid.uuid4().hex[:16]
            stream = _ChunkedRemoteStream(remote_url)
            with self._lock:
                self._streams[token] = stream
                while len(self._streams) > MAX_ACTIVE_STREAMS:
                    _, old_stream = self._streams.popitem(last=False)
                    try:
                        old_stream.close()
                    except Exception:
                        pass
            if start_prefetch:
                # Sonda rápida y arranque de precarga en hilo aparte para no bloquear la UI
                threading.Thread(target=stream.ensure_probed, name="StreamProbeInit", daemon=True).start()
            return f"http://127.0.0.1:{port}/s/{token}", token
        except Exception as e:
            logger.warning(f"[StreamProxy] No se pudo registrar proxy local, usando URL directa: {e}")
            return remote_url, None

    def unregister_stream(self, token: str):
        if not token:
            return
        stream = None
        with self._lock:
            stream = self._streams.pop(token, None)
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass

    def _get_stream_by_token(self, token: str):
        with self._lock:
            return self._streams.get(token)

    def get_stream_stats(self, token: str):
        st = self._get_stream_by_token(token)
        return st.get_stats() if st else None

    def shutdown(self):
        with self._lock:
            streams = list(self._streams.values())
            self._streams.clear()
            srv = self._server
            self._server = None
            self._port = None
        for s in streams:
            try:
                s.close()
            except Exception:
                pass
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass


_PROXY_MANAGER = LocalStreamProxyManager()


def register_proxied_stream(remote_url: str, start_prefetch: bool = True):
    return _PROXY_MANAGER.register_stream(remote_url, start_prefetch=start_prefetch)


def unregister_proxied_stream(token: str):
    _PROXY_MANAGER.unregister_stream(token)


def get_proxied_stream_stats(token: str):
    return _PROXY_MANAGER.get_stream_stats(token)
