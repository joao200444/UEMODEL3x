from dataclasses import dataclass, field

import numpy as np

from . import bulk, properties
from .binary import Reader
from .package import PackageError

SECTION_INTS = 9
MAX_VERTICES = 8_000_000
MAX_SECTIONS = 512


@dataclass
class Section:
    material_index: int
    first_index: int
    triangles: int
    min_vertex: int = 0
    max_vertex: int = 0


@dataclass
class MeshData:
    positions: np.ndarray
    normals: np.ndarray
    uvs: list
    colors: object
    indices: np.ndarray
    sections: list
    bounds: tuple = ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
    materials: list = field(default_factory=list)
    skin: object = None
    bones: list = field(default_factory=list)
    kind: str = "static"
    lod_count: int = 1


def bulk_array(reader):
    element = reader.i32()
    count = reader.i32()
    if element < 0 or count < 0 or element * count > len(reader.data):
        raise PackageError("array de bulk invalido")
    return element, count, reader.read(element * count)


def read_position_buffer(reader):
    reader.i32()
    count = reader.i32()
    element, items, raw = bulk_array(reader)
    if element != 12 or items != count:
        raise PackageError("buffer de posicao inesperado")
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 3).copy()


def unpack_normals(raw, element, count):
    data = np.frombuffer(raw, dtype=np.uint8 if element in (8, 4) else "<i2")
    if element == 8:
        packed = data.reshape(count, 8)
        normal = packed[:, 4:7].astype(np.int8).astype(np.float32) / 127.0
    elif element == 16:
        packed = data.reshape(count, 8)
        normal = packed[:, 4:7].astype(np.float32) / 32767.0
    else:
        raise PackageError("formato de tangentes desconhecido")
    return normal


def read_tangent_buffer(reader):
    reader.skip(2)
    tex_coords = reader.i32()
    count = reader.i32()
    full_uv = reader.i32()
    high_tangents = reader.i32()
    element, items, raw = bulk_array(reader)
    if items != count:
        raise PackageError("buffer de tangentes inesperado")
    normals = unpack_normals(raw, element, count)
    if high_tangents:
        data = np.frombuffer(raw, dtype="<i2").reshape(count, 8)
        normals = data[:, 4:7].astype(np.float32) / 32767.0
    uv_element, uv_items, uv_raw = bulk_array(reader)
    uvs = []
    if tex_coords and uv_items:
        if full_uv or uv_element == 8:
            flat = np.frombuffer(uv_raw, dtype="<f4").reshape(count, tex_coords, 2)
        else:
            flat = np.frombuffer(uv_raw, dtype="<f2").reshape(count, tex_coords, 2).astype(np.float32)
        uvs = [flat[:, channel, :].copy() for channel in range(tex_coords)]
    return normals, uvs


def read_color_buffer(reader, count):
    reader.skip(2)
    reader.i32()
    items = reader.i32()
    if items <= 0:
        return None
    element, total, raw = bulk_array(reader)
    if element != 4 or total != count:
        return None
    return np.frombuffer(raw, dtype=np.uint8).reshape(count, 4)[:, [2, 1, 0, 3]].copy()


def read_index_buffer(reader):
    wide = reader.i32()
    element, count, raw = bulk_array(reader)
    return wide, element, count, raw


def decode_indices(wide, element, count, raw, needed):
    total = len(raw)
    width = 4 if wide and total % 4 == 0 and total // 4 >= needed else 2
    if total // width < needed and total % 4 == 0:
        width = 4
    dtype = "<u4" if width == 4 else "<u2"
    return np.frombuffer(raw, dtype=dtype).astype(np.uint32)


def read_static_buffers(reader, sections):
    reader.skip(2)
    positions = read_position_buffer(reader)
    normals, uvs = read_tangent_buffer(reader)
    colors = read_color_buffer(reader, len(positions))
    wide, element, count, raw = read_index_buffer(reader)
    needed = max((s.first_index + s.triangles * 3 for s in sections), default=0)
    indices = decode_indices(wide, element, count, raw, needed)
    return positions, normals, uvs, colors, indices


def read_static_lod(package, reader, sections_out):
    reader.skip(2)
    count = reader.i32()
    if not 0 <= count <= MAX_SECTIONS:
        raise PackageError("secoes invalidas")
    sections = []
    for _ in range(count):
        ints = [reader.i32() for _ in range(SECTION_INTS)]
        sections.append(Section(ints[0], ints[1], ints[2], ints[3], ints[4]))
    reader.skip(4)
    cooked_out = reader.i32()
    inlined = reader.i32()
    if cooked_out:
        raise PackageError("LOD removido do pacote")
    sections_out.extend(sections)
    if inlined:
        return read_static_buffers(reader, sections)
    header = bulk.read(package, reader)
    data = header.data(package)
    return read_static_buffers(Reader(data), sections)


def static_materials(package, values):
    result = []
    for slot in values.get("StaticMaterials") or []:
        if not isinstance(slot, dict):
            continue
        ref = slot.get("MaterialInterface")
        index = ref.index if isinstance(ref, properties.Ref) else 0
        result.append({"name": slot.get("MaterialSlotName") or "", "ref": index})
    return result


def parse_static(package, export):
    values = properties.load_export(package, export)
    reader = properties.object_reader(package, export)
    reader.skip(4)
    reader.skip(2)
    cooked = reader.i32()
    if not cooked:
        raise PackageError("malha sem dados cozidos")
    reader.skip(8)
    reader.skip(16)
    sockets = reader.i32()
    reader.skip(4 * sockets)
    lod_count = reader.i32()
    if lod_count <= 0:
        raise PackageError("malha sem LODs")
    sections = []
    positions, normals, uvs, colors, indices = read_static_lod(package, reader, sections)
    extent = values.get("ExtendedBounds") or {}
    origin = tuple(extent.get("Origin") or (0, 0, 0))
    box = tuple(extent.get("BoxExtent") or (1, 1, 1))
    return MeshData(positions, normals, uvs, colors, indices, sections, (origin, box), static_materials(package, values), kind="static", lod_count=lod_count)


CLOTH_VERT_BYTES = 64
SKIN_BOUNDS_BYTES = 28
BONE_POSE_FLOATS = 10


def read_skeletal_section(reader):
    reader.skip(2)
    material = reader.u16()
    first = reader.u32()
    triangles = reader.u32()
    reader.skip(4)
    reader.skip(1)
    reader.skip(4)
    reader.skip(4)
    reader.skip(CLOTH_VERT_BYTES * reader.i32())
    reader.skip(2 * reader.i32())
    vertices = reader.i32()
    reader.skip(4)
    reader.skip(2)
    reader.skip(20)
    reader.skip(4 * reader.i32())
    reader.skip(8 * reader.i32())
    reader.skip(4)
    return Section(material, first, triangles, 0, vertices)


def read_skeletal_streamed(reader):
    count = reader.i32()
    if not 0 <= count <= MAX_SECTIONS:
        raise PackageError("secoes invalidas")
    sections = [read_skeletal_section(reader) for _ in range(count)]
    reader.skip(2 * reader.i32())
    reader.skip(4)
    reader.skip(2)
    width = reader.u8()
    element, total, raw = bulk_array(reader)
    indices = np.frombuffer(raw, dtype="<u4" if width == 4 else "<u2").astype(np.uint32)
    positions = read_position_buffer(reader)
    normals, uvs = read_tangent_buffer(reader)
    return sections, positions, normals, uvs, indices


def read_skeletal_lod(package, reader):
    reader.skip(2)
    cooked_out = reader.i32()
    inlined = reader.i32()
    reader.skip(2 * reader.i32())
    if cooked_out:
        raise PackageError("LOD removido do pacote")
    if inlined:
        return read_skeletal_streamed(reader)
    header = bulk.read(package, reader)
    return read_skeletal_streamed(Reader(header.data(package)))


def read_skeletal_materials(package, reader):
    result = []
    for _ in range(reader.i32()):
        ref = reader.i32()
        name = package.name_at(reader)
        reader.skip(4)
        reader.skip(24)
        result.append({"name": name, "ref": ref})
    return result


def read_ref_skeleton(package, reader):
    count = reader.i32()
    infos = [(package.name_at(reader), reader.i32()) for _ in range(count)]
    pose_count = reader.i32()
    pose = np.array([[reader.f32() for _ in range(BONE_POSE_FLOATS)] for _ in range(pose_count)], dtype=np.float64)
    for _ in range(reader.i32()):
        reader.skip(12)
    return infos, pose


def rotate(quat, vector):
    x, y, z, w = quat
    u = np.array([x, y, z])
    return 2.0 * np.dot(u, vector) * u + (w * w - np.dot(u, u)) * vector + 2.0 * w * np.cross(u, vector)


def multiply_quat(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ])


def world_bones(infos, pose):
    count = min(len(infos), len(pose))
    rotations = [None] * count
    translations = [None] * count
    scales = [None] * count
    result = []
    for index in range(count):
        name, parent = infos[index]
        quat = pose[index][0:4]
        trans = pose[index][4:7]
        scale = pose[index][7:10]
        if 0 <= parent < index:
            rotations[index] = multiply_quat(rotations[parent], quat)
            translations[index] = rotate(rotations[parent], scales[parent] * trans) + translations[parent]
            scales[index] = scales[parent] * scale
        else:
            rotations[index] = quat
            translations[index] = trans
            scales[index] = scale
        result.append({"name": name, "parent": parent, "position": [float(v) for v in translations[index]]})
    return result


def parse_skeletal(package, export):
    values = properties.load_export(package, export)
    reader = properties.object_reader(package, export)
    reader.skip(4)
    reader.skip(2)
    bounds_raw = [reader.f32() for _ in range(7)]
    materials = read_skeletal_materials(package, reader)
    infos, pose = read_ref_skeleton(package, reader)
    cooked = reader.i32()
    if not cooked:
        raise PackageError("malha sem dados cozidos")
    lod_count = reader.i32()
    if lod_count <= 0:
        raise PackageError("malha sem LODs")
    sections, positions, normals, uvs, indices = read_skeletal_lod(package, reader)
    lod_info = values.get("LODInfo") or []
    material_map = []
    if lod_info and isinstance(lod_info[0], dict):
        material_map = lod_info[0].get("LODMaterialMap") or []
    if material_map:
        for section in sections:
            if 0 <= section.material_index < len(material_map):
                section.material_index = material_map[section.material_index]
    bounds = (tuple(bounds_raw[0:3]), tuple(bounds_raw[3:6]))
    return MeshData(positions, normals, uvs, None, indices, sections, bounds, materials, bones=world_bones(infos, pose), kind="skeletal", lod_count=lod_count)
