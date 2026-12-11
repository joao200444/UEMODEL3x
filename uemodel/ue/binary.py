import struct


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def read(self, size):
        end = self.pos + size
        if size < 0 or end > len(self.data):
            raise EOFError("fim inesperado dos dados")
        chunk = self.data[self.pos:end]
        self.pos = end
        return bytes(chunk)

    def skip(self, size):
        self.pos += size

    def _unpack(self, fmt):
        size = struct.calcsize(fmt)
        if self.pos + size > len(self.data):
            raise EOFError("fim inesperado dos dados")
        value = struct.unpack_from(fmt, self.data, self.pos)[0]
        self.pos += size
        return value

    def u8(self):
        return self._unpack("<B")

    def u16(self):
        return self._unpack("<H")

    def i32(self):
        return self._unpack("<i")

    def u32(self):
        return self._unpack("<I")

    def i64(self):
        return self._unpack("<q")

    def u64(self):
        return self._unpack("<Q")

    def f32(self):
        return self._unpack("<f")

    def i16(self):
        return self._unpack("<h")

    def fstring(self):
        length = self.i32()
        if length == 0:
            return ""
        if abs(length) > 65536:
            raise ValueError("texto invalido")
        if length > 0:
            return self.read(length)[:-1].decode("latin-1")
        return self.read(-length * 2)[:-2].decode("utf-16-le")
