import os
import struct
from dataclasses import dataclass

from . import compression
from .binary import Reader
from .crypto import align, decrypt
from .entry import ContainerError, Entry, KeyRequired, WrongKey, clean_mount, sane_text

TOC_MAGIC = b"-==--==--==--==-"
HEADER_SIZE = 144
FLAG_COMPRESSED = 1
FLAG_ENCRYPTED = 2
FLAG_SIGNED = 4
FLAG_INDEXED = 8
NONE = 0xFFFFFFFF
VERSION_PERFECT_HASH = 4
VERSION_OVERFLOW = 5
HASH_SIZE = 20


@dataclass(frozen=True)
class TocHeader:
    version: int
    entry_count: int
    block_count: int
    method_count: int
    method_length: int
    block_size: int
    directory_size: int
    partitions: int
    guid: str
    flags: int
    seeds: int
    partition_size: int
    without_hash: int


@dataclass(frozen=True)
class IoMeta:
    offset: int
    length: int


def parse_header(raw):
    if len(raw) < HEADER_SIZE or raw[:16] != TOC_MAGIC:
        raise ContainerError("cabecalho utoc nao reconhecido")
    reader = Reader(raw)
    reader.skip(16)
    version = reader.u8()
    reader.skip(3)
    reader.u32()
    entry_count = reader.u32()
    block_count = reader.u32()
    reader.u32()
    method_count = reader.u32()
    method_length = reader.u32()
    block_size = reader.u32()
    directory_size = reader.u32()
    partitions = reader.u32()
    reader.u64()
    guid = reader.read(16).hex()
    flags = reader.u8()
    reader.skip(3)
    seeds = reader.u32()
    partition_size = reader.u64()
    without_hash = reader.u32()
    return TocHeader(version, entry_count, block_count, method_count, method_length, block_size, directory_size, partitions, guid, flags, seeds, partition_size, without_hash)


class IoStoreFile:
    kind = "utoc"

    def __init__(self, path):
        self.path = str(path)
        self.name = os.path.basename(self.path)
        with open(self.path, "rb") as handle:
            self.header = parse_header(handle.read(HEADER_SIZE))
        self.key = None
        self.mount = ""
        self.entries = []
        self.offsets = []
        self.blocks = []
        self.methods = []

    @property
    def encrypted(self):
        return bool(self.header.flags & FLAG_ENCRYPTED)

    @property
    def guid(self):
        return self.header.guid

    @property
    def version(self):
        return f"toc{self.header.version}"

    def load(self, keys):
        head = self.header
        if self.encrypted and not keys:
            raise KeyRequired(f"{self.name}: chave AES necessaria")
        with open(self.path, "rb") as handle:
            handle.seek(HEADER_SIZE)
            body = handle.read()
        self._read_tables(body)
        if not head.flags & FLAG_INDEXED or head.directory_size == 0:
            self.entries = []
            return
        directory = self._directory_bytes(body)
        candidates = keys if self.encrypted else [None]
        failure = None
        for key in candidates:
            try:
                self._parse_directory(decrypt(key, directory) if key else directory)
                self.key = key
                return
            except WrongKey as exc:
                failure = exc
        raise failure or WrongKey(f"{self.name}: chave AES incorreta")

    def _read_tables(self, body):
        head = self.header
        reader = Reader(body)
        reader.skip(head.entry_count * 12)
        self.offsets = []
        for _ in range(head.entry_count):
            raw = reader.read(10)
            self.offsets.append(IoMeta(int.from_bytes(raw[:5], "big"), int.from_bytes(raw[5:], "big")))
        if head.version >= VERSION_PERFECT_HASH:
            reader.skip(head.seeds * 4)
        if head.version >= VERSION_OVERFLOW:
            reader.skip(head.without_hash * 4)
        self.blocks = []
        for _ in range(head.block_count):
            raw = reader.read(12)
            self.blocks.append((
                int.from_bytes(raw[:5], "little"),
                int.from_bytes(raw[5:8], "little"),
                int.from_bytes(raw[8:11], "little"),
                raw[11],
            ))
        self.methods = []
        for _ in range(head.method_count):
            name = reader.read(head.method_length).split(b"\0", 1)[0].decode("ascii", "replace")
            self.methods.append(name)
        if head.flags & FLAG_SIGNED:
            size = reader.u32()
            reader.skip(size * 2 + head.block_count * HASH_SIZE)
        self._directory_at = reader.pos

    def _directory_bytes(self, body):
        return body[self._directory_at:self._directory_at + self.header.directory_size]

    def _parse_directory(self, data):
        reader = Reader(data)
        try:
            mount = reader.fstring()
        except (EOFError, ValueError, UnicodeDecodeError):
            raise WrongKey(f"{self.name}: chave AES incorreta")
        if not sane_text(mount):
            raise WrongKey(f"{self.name}: chave AES incorreta")
        try:
            dirs = [struct.unpack("<4I", reader.read(16)) for _ in range(reader.u32())]
            files = [struct.unpack("<3I", reader.read(12)) for _ in range(reader.u32())]
            strings = [reader.fstring() for _ in range(reader.u32())]
        except (EOFError, ValueError, struct.error):
            raise WrongKey(f"{self.name}: chave AES incorreta")
        base = clean_mount(mount)
        self.mount = base
        self.entries = self._walk(base, dirs, files, strings)

    def _walk(self, base, dirs, files, strings):
        entries = []
        if not dirs:
            return entries
        stack = [(0, base)]
        while stack:
            index, prefix = stack.pop()
            while index != NONE:
                name_id, child, sibling, first_file = dirs[index]
                folder = prefix if name_id == NONE else prefix + strings[name_id] + "/"
                self._collect_files(entries, files, strings, first_file, folder)
                if child != NONE:
                    stack.append((child, folder))
                index = sibling
        return entries

    def _collect_files(self, entries, files, strings, first, folder):
        cursor = first
        while cursor != NONE:
            name_id, following, chunk = files[cursor]
            if chunk < len(self.offsets):
                meta = self.offsets[chunk]
                entries.append(Entry(folder + strings[name_id], meta.length, meta.length, self, meta))
            cursor = following

    def _partition_path(self, index):
        stem = self.path[: -len(".utoc")]
        return f"{stem}.ucas" if index == 0 else f"{stem}_s{index}.ucas"

    def read(self, entry):
        meta = entry.meta
        head = self.header
        block_size = head.block_size
        first = meta.offset // block_size
        last = (meta.offset + max(meta.length, 1) - 1) // block_size
        parts = []
        for index in range(first, last + 1):
            parts.append(self._read_block(self.blocks[index]))
        joined = b"".join(parts)
        start = meta.offset - first * block_size
        return joined[start:start + meta.length]

    def _read_block(self, block):
        offset, packed, size, method = block
        head = self.header
        part = offset // head.partition_size if head.partition_size else 0
        local = offset - part * head.partition_size if head.partition_size else offset
        with open(self._partition_path(part), "rb") as handle:
            handle.seek(local)
            data = handle.read(align(packed) if self.encrypted else packed)
        if self.encrypted:
            if self.key is None:
                raise KeyRequired(f"{self.name}: chave AES necessaria")
            data = decrypt(self.key, data)[:packed]
        name = self.methods[method - 1] if method else ""
        return compression.decompress(name, data, size)
