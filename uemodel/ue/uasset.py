from .binary import Reader

TAG = 0x9E2A83C1
UE4_LOCALIZATION = 516
UE4_NAME_HASHES = 504
UE4_GATHERABLE = 459
UE5_SOFT_PATHS = 1008
FLAG_FILTER_EDITOR_ONLY = 0x80000000
NAME_LIMIT = 4000


def summary(data):
    try:
        return _parse(data)
    except (EOFError, ValueError, UnicodeDecodeError, IndexError):
        return None


def _parse(data):
    reader = Reader(data)
    if reader.u32() != TAG:
        return None
    legacy = reader.i32()
    if legacy >= 0:
        return None
    if legacy != -4:
        reader.i32()
    ue4 = reader.i32()
    ue5 = reader.i32() if legacy <= -8 else 0
    reader.i32()
    for _ in range(reader.i32()):
        reader.skip(20)
    total = reader.i32()
    folder = reader.fstring()
    flags = reader.u32()
    name_count = reader.i32()
    name_offset = reader.i32()
    if ue5 >= UE5_SOFT_PATHS:
        reader.skip(8)
    if not flags & FLAG_FILTER_EDITOR_ONLY and ue4 >= UE4_LOCALIZATION:
        reader.fstring()
    if ue4 >= UE4_GATHERABLE:
        reader.skip(8)
    export_count = reader.i32()
    export_offset = reader.i32()
    import_count = reader.i32()
    import_offset = reader.i32()
    names = _names(data, name_offset, name_count, ue4)
    return {
        "ue4": ue4,
        "ue5": ue5,
        "header": total,
        "folder": folder,
        "flags": flags,
        "names": len(names) if names else name_count,
        "exports": export_count,
        "imports": import_count,
        "export_offset": export_offset,
        "import_offset": import_offset,
        "name_list": names,
    }


def _names(data, offset, count, ue4):
    if offset <= 0 or count <= 0 or offset >= len(data):
        return []
    reader = Reader(data)
    reader.pos = offset
    found = []
    for _ in range(min(count, NAME_LIMIT)):
        found.append(reader.fstring())
        if ue4 >= UE4_NAME_HASHES:
            reader.skip(4)
    return found
