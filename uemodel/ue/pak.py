import os
import struct
from dataclasses import dataclass

from . import compression
from .binary import Reader
from .crypto import align, decrypt
from .entry import ContainerError, Entry, KeyRequired, WrongKey, clean_mount, sane_text

MAGIC = 0x5A6F12E1
FOOTER_SIZES = (222, 221, 189, 61, 45, 44)
METHOD_SLOT = 32
ENTRY_FIXED = 48
ENTRY_TAIL = 5
BLOCK_RECORD = 16
LEGACY_METHODS = ("", "Zlib", "Gzip", "", "Oodle")
RELATIVE_BLOCKS_SINCE = 5
PATH_HASH_SINCE = 10


@dataclass(frozen=True)
class Footer:
    version: int
    encrypted: bool
    guid: str
    index_offset: int
    index_size: int
    methods: tuple


@dataclass(frozen=True)
class PakMeta:
    offset: int
    packed: int
    size: int
    method: int
    blocks: tuple
    block_size: int
    encrypted: bool
    header: int


def header_size(method, block_count):
    size = ENTRY_FIXED + ENTRY_TAIL
    if method:
        size += 4 + block_count * BLOCK_RECORD
    return size


def parse_footer(path):
    total = os.path.getsize(path)
    with open(path, "rb") as handle:
        handle.seek(max(0, total - FOOTER_SIZES[0]))
        tail = handle.read()
    for size in FOOTER_SIZES:
        if len(tail) < size:
            continue
        raw = tail[-size:]
        lead = 17 if size >= 61 else 1 if size == 45 else 0
        if struct.unpack_from("<I", raw, lead)[0] == MAGIC:
            return _read_footer(raw, size)
    raise ContainerError("rodape de PAK nao reconhecido")


def _read_footer(raw, size):
    reader = Reader(raw)
    guid = "0" * 32
    encrypted = False
    if size >= 61:
        guid = reader.read(16).hex()
    if size >= 45:
        encrypted = reader.u8() != 0
    reader.u32()
    version = reader.u32()
    index_offset = reader.i64()
    index_size = reader.i64()
    reader.skip(20)
    methods = ()
    if size == 222:
        reader.skip(1)
    if size >= 189:
        count = (len(raw) - reader.pos) // METHOD_SLOT
        names = [reader.read(METHOD_SLOT).split(b"\0", 1)[0].decode("ascii", "replace") for _ in range(count)]
        methods = tuple(names)
    return Footer(version, encrypted, guid, index_offset, index_size, methods)


def read_full_entry(reader, version, path):
    offset = reader.i64()
    packed = reader.i64()
    size = reader.i64()
    method = reader.u32()
    if version <= 1:
        reader.skip(8)
    reader.skip(20)
    blocks = []
    if version >= 3 and method:
        for _ in range(reader.i32()):
            blocks.append((reader.i64(), reader.i64()))
    flags = 0
    block_size = 0
    if version >= 3:
        flags = reader.u8()
        block_size = reader.u32()
    meta = PakMeta(offset, packed, size, method, tuple(blocks), block_size, bool(flags & 1), header_size(method, len(blocks)))
    return meta


def read_encoded_entry(reader):
    value = reader.u32()
    block_size = value & 0x3F
    block_size = reader.u32() if block_size == 0x3F else block_size << 11
    count = (value >> 6) & 0xFFFF
    encrypted = bool(value & (1 << 22))
    method = (value >> 23) & 0x3F
    wide_offset = not value & (1 << 31)
    wide_size = not value & (1 << 30)
    wide_packed = not value & (1 << 29)
    offset = reader.i64() if wide_offset else reader.u32()
    size = reader.i64() if wide_size else reader.u32()
    packed = size
    if method:
        packed = reader.i64() if wide_packed else reader.u32()
    header = header_size(method, count)
    blocks = []
    if count == 1 and not encrypted:
        blocks.append((header, header + packed))
    elif count > 0:
        cursor = header
        for _ in range(count):
            span = reader.u32()
            blocks.append((cursor, cursor + span))
            cursor += align(span) if encrypted else span
    return PakMeta(offset, packed, size, method, tuple(blocks), block_size, encrypted, header)


class PakFile:
    kind = "pak"

    def __init__(self, path):
        self.path = str(path)
        self.name = os.path.basename(self.path)
        self.footer = parse_footer(self.path)
        self.key = None
        self.mount = ""
        self.entries = []

    @property
    def encrypted(self):
        return self.footer.encrypted

    @property
    def guid(self):
        return self.footer.guid

    @property
    def version(self):
        return f"v{self.footer.version}"

    def _read_range(self, start, size):
        with open(self.path, "rb") as handle:
            handle.seek(start)
            return handle.read(size)

    def _method_name(self, index):
        if index == 0:
            return ""
        if self.footer.version >= 8:
            names = self.footer.methods
            return names[index - 1] if 0 < index <= len(names) else ""
        return LEGACY_METHODS[index] if index < len(LEGACY_METHODS) else ""

    def _index_bytes(self, start, size, key):
        raw = self._read_range(start, size)
        return decrypt(key, raw) if self.footer.encrypted else raw

    def load(self, keys):
        if self.footer.encrypted and not keys:
            raise KeyRequired(f"{self.name}: chave AES necessaria")
        candidates = keys if self.footer.encrypted else [None]
        failure = None
        for key in candidates:
            try:
                self._load_with(key)
                self.key = key
                return
            except WrongKey as exc:
                failure = exc
        raise failure or WrongKey(f"{self.name}: chave AES incorreta")

    def _load_with(self, key):
        data = self._index_bytes(self.footer.index_offset, self.footer.index_size, key)
        reader = Reader(data)
        try:
            mount = reader.fstring()
        except (EOFError, ValueError, UnicodeDecodeError):
            raise WrongKey(f"{self.name}: chave AES incorreta")
        if not sane_text(mount):
            raise WrongKey(f"{self.name}: chave AES incorreta")
        try:
            if self.footer.version >= PATH_HASH_SINCE:
                records = self._index_v10(reader, key)
            else:
                records = self._index_legacy(reader)
        except (EOFError, struct.error) as exc:
            raise ContainerError(f"{self.name}: indice corrompido ({exc})")
        base = clean_mount(mount)
        self.mount = base
        self.entries = [
            Entry(base + path, meta.size, meta.packed, self, meta) for path, meta in records
        ]

    def _index_legacy(self, reader):
        count = reader.i32()
        records = []
        for _ in range(count):
            name = reader.fstring()
            records.append((name, read_full_entry(reader, self.footer.version, name)))
        return records

    def _index_v10(self, reader, key):
        reader.i32()
        reader.u64()
        if reader.i32():
            reader.skip(36)
        has_directory = reader.i32()
        directory_offset = directory_size = 0
        if has_directory:
            directory_offset = reader.i64()
            directory_size = reader.i64()
            reader.skip(20)
        encoded = Reader(reader.read(reader.i32()))
        extra = [read_full_entry(reader, self.footer.version, "") for _ in range(reader.i32())]
        if not has_directory:
            raise ContainerError(f"{self.name}: PAK sem indice de diretorios, nomes indisponiveis")
        directory = Reader(self._index_bytes(directory_offset, directory_size, key))
        records = []
        for _ in range(directory.i32()):
            folder = directory.fstring().lstrip("/")
            for _ in range(directory.i32()):
                name = directory.fstring()
                location = directory.i32()
                if location >= 0:
                    encoded.pos = location
                    meta = read_encoded_entry(encoded)
                else:
                    meta = extra[-location - 1]
                records.append((folder + name, meta))
        return records

    def read(self, entry):
        meta = entry.meta
        with open(self.path, "rb") as handle:
            if meta.method == 0:
                return self._read_plain(handle, meta)
            return self._read_blocks(handle, meta)

    def _read_plain(self, handle, meta):
        handle.seek(meta.offset + meta.header)
        span = align(meta.size) if meta.encrypted else meta.size
        data = handle.read(span)
        if meta.encrypted:
            data = decrypt(self._need_key(), data)
        return data[: meta.size]

    def _read_blocks(self, handle, meta):
        method = self._method_name(meta.method)
        relative = self.footer.version >= RELATIVE_BLOCKS_SINCE
        parts = []
        remaining = meta.size
        for start, end in meta.blocks:
            begin = meta.offset + start if relative else start
            handle.seek(begin)
            span = end - start
            data = handle.read(align(span) if meta.encrypted else span)
            if meta.encrypted:
                data = decrypt(self._need_key(), data)[:span]
            want = min(meta.block_size, remaining)
            parts.append(compression.decompress(method, data, want))
            remaining -= want
        return b"".join(parts)[: meta.size]

    def _need_key(self):
        if self.key is None:
            raise KeyRequired(f"{self.name}: chave AES necessaria")
        return self.key
