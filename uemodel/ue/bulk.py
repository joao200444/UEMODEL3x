FLAG_END_OF_FILE = 0x0001
FLAG_INLINE = 0x0040
FLAG_UNUSED = 0x0020
FLAG_SEPARATE_FILE = 0x0100
FLAG_SIZE64 = 0x2000
FLAG_OPTIONAL = 0x0800
FLAG_MEMORY_MAPPED = 0x1000


class BulkData:
    __slots__ = ("flags", "count", "size", "offset", "inline", "base")

    def __init__(self, flags, count, size, offset, inline, base):
        self.flags = flags
        self.count = count
        self.size = size
        self.offset = offset
        self.inline = inline
        self.base = base

    def data(self, package):
        if self.size <= 0 or self.flags & FLAG_UNUSED:
            return b""
        if self.inline is not None:
            return package.data[self.inline:self.inline + self.size]
        if self.flags & FLAG_SEPARATE_FILE:
            source = package.ubulk()
            return source[self.offset:self.offset + self.size]
        start = self.base + self.offset
        return package.data[start:start + self.size]


def read(package, reader):
    flags = reader.i32()
    if flags & FLAG_SIZE64:
        count = reader.i64()
        size = reader.i64()
    else:
        count = reader.i32()
        size = reader.i32()
    offset = reader.i64()
    inline = None
    if flags & FLAG_INLINE and not flags & FLAG_SEPARATE_FILE:
        inline = reader.pos
        reader.skip(size)
    elif not flags & (FLAG_SEPARATE_FILE | FLAG_END_OF_FILE | FLAG_UNUSED) and size > 0:
        inline = reader.pos
        reader.skip(size)
    return BulkData(flags, count, size, offset, inline, package.bulk_start)
