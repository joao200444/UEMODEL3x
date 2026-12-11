import struct
from dataclasses import dataclass, field

from .binary import Reader

TAG = 0x9E2A83C1
DEFAULT_UE4 = 522
FLAG_FILTER_EDITOR_ONLY = 0x80000000
NAME_LIMIT = 2_000_000


class PackageError(ValueError):
    pass


@dataclass
class Import:
    class_package: str
    class_name: str
    outer: int
    name: str


@dataclass
class Export:
    class_index: int
    super_index: int
    template_index: int
    outer: int
    name: str
    flags: int
    size: int
    offset: int
    index: int = 0
    properties: dict = field(default_factory=dict)
    tags: list = field(default_factory=list)
    end_of_properties: int = 0


class NameMap:
    def __init__(self, names):
        self.names = names

    def read(self, reader):
        index = reader.i32()
        number = reader.i32()
        if not 0 <= index < len(self.names):
            raise PackageError("indice de nome invalido")
        text = self.names[index]
        return f"{text}_{number - 1}" if number > 0 else text


class Package:
    def __init__(self, path, uasset, uexp, ubulk_source=None):
        self.path = path
        self.ubulk_source = ubulk_source
        self._ubulk = None
        self.header_size = len(uasset)
        self.data = bytes(uasset) + (bytes(uexp) if uexp else b"")
        self.names = []
        self.imports = []
        self.exports = []
        self.ue4 = DEFAULT_UE4
        self.flags = 0
        self.bulk_start = 0
        self.engine = (4, 0, 0)
        self._parse_summary()

    def name_at(self, reader):
        index = reader.i32()
        number = reader.i32()
        if not 0 <= index < len(self.names):
            raise PackageError("indice de nome invalido")
        text = self.names[index]
        return f"{text}_{number - 1}" if number > 0 else text

    def _parse_summary(self):
        reader = Reader(self.data)
        if reader.u32() != TAG:
            raise PackageError("assinatura de pacote invalida")
        legacy = reader.i32()
        if legacy >= 0 or legacy < -9:
            raise PackageError("versao legada nao suportada")
        if legacy != -4:
            reader.i32()
        ue4 = reader.i32()
        if legacy <= -8:
            reader.i32()
        licensee = reader.i32()
        self.ue4 = ue4 if ue4 else DEFAULT_UE4
        for _ in range(reader.i32()):
            reader.skip(20)
        self.header_size = reader.i32()
        reader.fstring()
        self.flags = reader.u32()
        name_count = reader.i32()
        name_offset = reader.i32()
        if not self.flags & FLAG_FILTER_EDITOR_ONLY:
            reader.fstring()
        reader.skip(8)
        export_count = reader.i32()
        export_offset = reader.i32()
        import_count = reader.i32()
        import_offset = reader.i32()
        reader.skip(4)
        reader.skip(8)
        reader.skip(4)
        reader.skip(4)
        reader.skip(16)
        if not self.flags & FLAG_FILTER_EDITOR_ONLY:
            reader.skip(16)
        for _ in range(reader.i32()):
            reader.skip(8)
        self.engine = self._read_engine_version(reader)
        self._skip_engine_version(reader)
        reader.skip(4)
        reader.skip(20 * reader.i32())
        reader.skip(4)
        for _ in range(reader.i32()):
            reader.fstring()
        reader.skip(4)
        self.bulk_start = reader.i64()
        self._read_names(name_offset, name_count)
        self._read_imports(import_offset, import_count)
        self._read_exports(export_offset, export_count)

    @staticmethod
    def _read_engine_version(reader):
        major = reader.u16()
        minor = reader.u16()
        patch = reader.u16()
        reader.skip(4)
        reader.fstring()
        return (major, minor, patch)

    @staticmethod
    def _skip_engine_version(reader):
        reader.skip(10)
        reader.fstring()

    def _read_names(self, offset, count):
        if not 0 < count < NAME_LIMIT:
            raise PackageError("tabela de nomes invalida")
        reader = Reader(self.data)
        reader.pos = offset
        for _ in range(count):
            self.names.append(reader.fstring())
            reader.skip(4)

    def _read_imports(self, offset, count):
        reader = Reader(self.data)
        reader.pos = offset
        for _ in range(count):
            class_package = self.name_at(reader)
            class_name = self.name_at(reader)
            outer = reader.i32()
            name = self.name_at(reader)
            self.imports.append(Import(class_package, class_name, outer, name))

    def _read_exports(self, offset, count):
        reader = Reader(self.data)
        reader.pos = offset
        for index in range(count):
            class_index = reader.i32()
            super_index = reader.i32()
            template_index = reader.i32()
            outer = reader.i32()
            name = self.name_at(reader)
            flags = reader.u32()
            size = reader.i64()
            serial_offset = reader.i64()
            reader.skip(12)
            reader.skip(16)
            reader.skip(4)
            reader.skip(8)
            reader.skip(20)
            self.exports.append(Export(class_index, super_index, template_index, outer, name, flags, size, serial_offset, index))

    def ubulk(self):
        if self._ubulk is None and self.ubulk_source is not None:
            self._ubulk = self.ubulk_source() or b""
        return self._ubulk or b""

    def resolve(self, index):
        if index > 0 and index - 1 < len(self.exports):
            return ("export", self.exports[index - 1])
        if index < 0 and -index - 1 < len(self.imports):
            return ("import", self.imports[-index - 1])
        return (None, None)

    def class_of(self, export):
        kind, item = self.resolve(export.class_index)
        if kind == "import":
            return item.name
        if kind == "export":
            return item.name
        return "Class"

    def ref_name(self, index):
        kind, item = self.resolve(index)
        return item.name if item else ""

    def ref_path(self, index):
        kind, item = self.resolve(index)
        if kind == "import":
            parts = [item.name]
            outer = item.outer
            depth = 0
            while outer < 0 and depth < 8:
                parent = self.imports[-outer - 1]
                parts.append(parent.name)
                outer = parent.outer
                depth += 1
            return ".".join(reversed(parts)) if len(parts) == 1 else parts[-1] + "." + parts[0]
        if kind == "export":
            return self.path.rsplit(".", 1)[0] + "." + item.name
        return ""

    def import_package(self, index):
        kind, item = self.resolve(index)
        if kind != "import":
            return ""
        depth = 0
        while item.outer < 0 and depth < 8:
            item = self.imports[-item.outer - 1]
            depth += 1
        return item.name

    def reader_for(self, export):
        reader = Reader(self.data)
        reader.pos = export.offset
        return reader

    def export_end(self, export):
        return export.offset + export.size

    def find_exports(self, *class_names):
        wanted = set(class_names)
        return [item for item in self.exports if self.class_of(item) in wanted]
