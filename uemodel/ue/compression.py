import ctypes
import zlib
from pathlib import Path

try:
    import pyzstd
except ImportError:
    pyzstd = None


class CompressionError(ValueError):
    pass


class Oodle:
    def __init__(self):
        self._lib = None
        self._path = ""

    def configure(self, explicit, game_dir):
        candidates = []
        if explicit:
            candidates.append(Path(explicit))
        if game_dir:
            base = Path(game_dir)
            if base.is_dir():
                candidates.extend(sorted(base.rglob("oo2core*.dll")))
        local = Path(__file__).resolve().parent.parent.parent / "data"
        candidates.extend(sorted(local.glob("oo2core*.dll")))
        for candidate in candidates:
            if self._try(candidate):
                return str(candidate)
        self._lib = None
        self._path = ""
        return ""

    def _try(self, candidate):
        if str(candidate) == self._path and self._lib is not None:
            return True
        if not candidate.is_file():
            return False
        try:
            lib = ctypes.WinDLL(str(candidate))
            lib.OodleLZ_Decompress.restype = ctypes.c_int
        except (OSError, AttributeError):
            return False
        self._lib = lib
        self._path = str(candidate)
        return True

    @property
    def path(self):
        return self._path

    def decompress(self, data, out_size):
        if self._lib is None:
            raise CompressionError("Oodle indisponivel: coloque oo2core_*_win64.dll na pasta do jogo ou em Configuracoes")
        source = ctypes.create_string_buffer(bytes(data), len(data))
        target = ctypes.create_string_buffer(out_size)
        written = self._lib.OodleLZ_Decompress(
            source, ctypes.c_longlong(len(data)), target, ctypes.c_longlong(out_size),
            1, 0, 0, None, None, None, None, None, None, 3,
        )
        if written <= 0:
            raise CompressionError("falha ao descomprimir bloco Oodle")
        return target.raw[:written]


OODLE = Oodle()


def decompress(method, data, out_size):
    name = (method or "").lower()
    if name in ("", "none"):
        return bytes(data)
    try:
        if name == "zlib":
            return zlib.decompress(data)
        if name == "gzip":
            return zlib.decompress(data, 31)
        if name == "oodle":
            return OODLE.decompress(data, out_size)
        if name == "zstd":
            if pyzstd is None:
                raise CompressionError("pyzstd nao instalado")
            return pyzstd.decompress(bytes(data))
    except zlib.error as exc:
        raise CompressionError(f"bloco corrompido ({name}): {exc}")
    raise CompressionError(f"compressao nao suportada: {method}")
