import struct

from .binary import Reader

NONE = "None"
MAX_TAGS = 4096
MAX_ITEMS = 200000
ATOMIC_STRUCTS = {
    "Vector": "<3f",
    "Vector4": "<4f",
    "Quat": "<4f",
    "Rotator": "<3f",
    "LinearColor": "<4f",
    "Vector2D": "<2f",
    "IntPoint": "<2i",
    "Color": "<4B",
    "Plane": "<4f",
}


class Ref:
    __slots__ = ("index",)

    def __init__(self, index):
        self.index = index

    def __repr__(self):
        return f"Ref({self.index})"


class Enum:
    __slots__ = ("kind", "value")

    def __init__(self, kind, value):
        self.kind = kind
        self.value = value

    def __repr__(self):
        return f"{self.kind}::{self.value}"


def read_all(package, reader, end):
    found = {}
    order = []
    for _ in range(MAX_TAGS):
        if reader.pos + 8 > end:
            break
        name = package.name_at(reader)
        if name == NONE:
            break
        kind = package.name_at(reader)
        size = reader.i32()
        index = reader.i32()
        tag = _read_tag_extras(package, reader, kind)
        if reader.u8():
            reader.skip(16)
        start = reader.pos
        stop = start + size
        if size < 0 or stop > end:
            raise ValueError(f"propriedade {name} excede o limite")
        try:
            value = _read_value(package, reader, kind, tag, size, end)
        except (EOFError, ValueError, struct.error, IndexError):
            value = None
        reader.pos = stop
        order.append((name, kind, index))
        if index == 0:
            found[name] = value
        else:
            current = found.get(name)
            if not isinstance(current, list):
                current = [current]
            current.append(value)
            found[name] = current
    return found, order


def _read_tag_extras(package, reader, kind):
    tag = {}
    if kind == "StructProperty":
        tag["struct"] = package.name_at(reader)
        reader.skip(16)
    elif kind == "BoolProperty":
        tag["bool"] = reader.u8() != 0
    elif kind in ("ByteProperty", "EnumProperty"):
        tag["enum"] = package.name_at(reader)
    elif kind in ("ArrayProperty", "SetProperty"):
        tag["inner"] = package.name_at(reader)
    elif kind == "MapProperty":
        tag["inner"] = package.name_at(reader)
        tag["value"] = package.name_at(reader)
    return tag


def _read_value(package, reader, kind, tag, size, end):
    if kind == "BoolProperty":
        return tag["bool"]
    if kind == "ArrayProperty":
        return _read_array(package, reader, tag, size, end)
    if kind == "MapProperty":
        return None
    if kind == "SetProperty":
        return None
    return read_simple(package, reader, kind, tag, size, end)


def read_simple(package, reader, kind, tag, size, end):
    if kind in ("FloatProperty",):
        return reader.f32()
    if kind == "DoubleProperty":
        return reader._unpack("<d")
    if kind == "IntProperty":
        return reader.i32()
    if kind == "UInt32Property":
        return reader.u32()
    if kind == "Int64Property":
        return reader.i64()
    if kind == "UInt64Property":
        return reader.u64()
    if kind == "Int16Property":
        return reader._unpack("<h")
    if kind == "UInt16Property":
        return reader.u16()
    if kind == "Int8Property":
        return reader._unpack("<b")
    if kind == "ByteProperty":
        if size == 1:
            return reader.u8()
        return Enum(tag.get("enum", ""), package.name_at(reader))
    if kind == "EnumProperty":
        return Enum(tag.get("enum", ""), package.name_at(reader))
    if kind == "NameProperty":
        return package.name_at(reader)
    if kind == "StrProperty":
        return reader.fstring()
    if kind in ("ObjectProperty", "InterfaceProperty", "LazyObjectProperty"):
        return Ref(reader.i32())
    if kind == "SoftObjectProperty":
        path = package.name_at(reader)
        reader.skip(4)
        return path
    if kind == "TextProperty":
        return _read_text(reader)
    if kind == "StructProperty":
        return _read_struct(package, reader, tag.get("struct", ""), size, end)
    return None


def _read_text(reader):
    reader.skip(4)
    history = reader.u8() if reader.pos < len(reader.data) else 255
    if history == 0:
        reader.fstring()
        reader.fstring()
        return reader.fstring()
    if history == 255:
        if reader.i32():
            return reader.fstring()
    return ""


def _read_struct(package, reader, name, size, end):
    layout = ATOMIC_STRUCTS.get(name)
    if layout is not None:
        values = struct.unpack_from(layout, reader.data, reader.pos)
        reader.pos += struct.calcsize(layout)
        return list(values)
    if name == "Guid":
        return reader.read(16).hex()
    if name in ("SoftObjectPath",):
        path = package.name_at(reader)
        reader.skip(4)
        return path
    stop = reader.pos + size
    values, _ = read_all(package, reader, min(stop, end))
    return values


def _read_array(package, reader, tag, size, end):
    count = reader.i32()
    if count < 0 or count > MAX_ITEMS:
        raise ValueError("array invalido")
    inner = tag.get("inner", "")
    stop = reader.pos - 4 + size
    if inner == "StructProperty":
        return _read_struct_array(package, reader, count, stop, end)
    fixed = {"FloatProperty": 4, "IntProperty": 4, "UInt32Property": 4, "ByteProperty": 1, "ObjectProperty": 4, "NameProperty": 8}
    if inner == "ByteProperty" and count and (stop - reader.pos) // count != 1:
        return [Enum("", package.name_at(reader)) for _ in range(count)]
    items = []
    for _ in range(count):
        if reader.pos >= stop and inner not in fixed:
            break
        items.append(read_simple(package, reader, inner, {}, fixed.get(inner, 0), end))
    return items


def _read_struct_array(package, reader, count, stop, end):
    if count == 0:
        return []
    package.name_at(reader)
    package.name_at(reader)
    reader.skip(8)
    struct_name = package.name_at(reader)
    reader.skip(16)
    reader.skip(1)
    items = []
    for _ in range(count):
        if reader.pos >= stop:
            break
        if struct_name in ATOMIC_STRUCTS or struct_name in ("Guid", "SoftObjectPath"):
            items.append(_read_struct(package, reader, struct_name, 0, end))
        else:
            values, _ = read_all(package, reader, stop)
            items.append(values)
    return items


def load_export(package, export):
    reader = package.reader_for(export)
    end = package.export_end(export)
    values, order = read_all(package, reader, end)
    export.properties = values
    export.tags = order
    export.end_of_properties = reader.pos
    return values


def object_reader(package, export):
    reader = Reader(package.data)
    reader.pos = export.end_of_properties
    return reader
