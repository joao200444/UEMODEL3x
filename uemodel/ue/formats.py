import json
import struct

import numpy as np

from . import assets, fbx

UNIT_SCALE = 0.01
GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942
FLOAT_TYPE = 5126
UINT_TYPE = 5125
ARRAY_BUFFER = 34962
ELEMENT_BUFFER = 34963
ALIGNMENT = 4


def padded(raw, filler):
    extra = (-len(raw)) % ALIGNMENT
    return raw + filler * extra


def flip_winding(indices):
    triangles = indices.reshape(-1, 3).copy()
    triangles[:, [1, 2]] = triangles[:, [2, 1]]
    return triangles.reshape(-1)


def to_gltf_space(vectors):
    return np.ascontiguousarray(vectors[:, [0, 2, 1]], dtype=np.float32)


def to_obj_space(vectors):
    result = vectors.copy()
    result[:, 1] = -result[:, 1]
    return result


def mesh_for(package, index):
    export = package.exports[index]
    data = assets.mesh_data(package, export)
    normals, uv, indices = assets.normalized_streams(data)
    sections = assets.section_rows(package, data, len(indices))
    return data, normals, uv, indices, sections


def build_glb(package, index, title):
    data, normals, uv, indices, sections = mesh_for(package, index)
    return glb_from(title, data.positions, normals, uv, indices, sections)


def glb_from(title, raw_positions, normals, uv, indices, sections):
    positions = to_gltf_space(raw_positions.astype(np.float32) * UNIT_SCALE)
    normal_out = to_gltf_space(normals)
    uv_out = np.ascontiguousarray(uv * np.array([1.0, 1.0], dtype=np.float32), dtype=np.float32)
    chunks = []
    views = []
    accessors = []

    def add_view(array, target):
        raw = padded(array.tobytes(), b"\0")
        offset = sum(len(chunk) for chunk in chunks)
        chunks.append(raw)
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": array.nbytes, "target": target})
        return len(views) - 1

    pos_view = add_view(positions, ARRAY_BUFFER)
    norm_view = add_view(normal_out, ARRAY_BUFFER)
    uv_view = add_view(uv_out, ARRAY_BUFFER)
    accessors.append({"bufferView": pos_view, "componentType": FLOAT_TYPE, "count": len(positions), "type": "VEC3", "min": positions.min(axis=0).tolist(), "max": positions.max(axis=0).tolist()})
    accessors.append({"bufferView": norm_view, "componentType": FLOAT_TYPE, "count": len(normal_out), "type": "VEC3"})
    accessors.append({"bufferView": uv_view, "componentType": FLOAT_TYPE, "count": len(uv_out), "type": "VEC2"})

    materials = []
    material_ids = {}
    primitives = []
    for section in sections:
        chunk = flip_winding(indices[section["first"]:section["first"] + section["count"]]).astype("<u4")
        view = add_view(chunk, ELEMENT_BUFFER)
        accessors.append({"bufferView": view, "componentType": UINT_TYPE, "count": len(chunk), "type": "SCALAR"})
        key = section["name"]
        if key not in material_ids:
            material_ids[key] = len(materials)
            materials.append({"name": key, "pbrMetallicRoughness": {"baseColorFactor": [0.75, 0.75, 0.78, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.85}})
        primitives.append({
            "attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
            "indices": len(accessors) - 1,
            "material": material_ids[key],
            "mode": 4,
        })

    blob = b"".join(chunks)
    document = {
        "asset": {"version": "2.0", "generator": "UEModel3x"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": title, "mesh": 0}],
        "meshes": [{"name": title, "primitives": primitives}],
        "materials": materials,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    body = padded(json.dumps(document, separators=(",", ":")).encode("utf-8"), b" ")
    total = 12 + 8 + len(body) + 8 + len(blob)
    return b"".join([
        struct.pack("<III", GLB_MAGIC, 2, total),
        struct.pack("<II", len(body), CHUNK_JSON),
        body,
        struct.pack("<II", len(blob), CHUNK_BIN),
        blob,
    ])


def build_obj(package, index, title):
    data, normals, uv, indices, sections = mesh_for(package, index)
    return obj_from(title, data.positions, normals, uv, indices, sections)


def obj_from(title, raw_positions, normals, uv, indices, sections):
    positions = to_obj_space(raw_positions.astype(np.float32) * UNIT_SCALE)
    normal_out = to_obj_space(normals)
    lines = [f"o {title}"]
    lines.extend(f"v {x:.6f} {y:.6f} {z:.6f}" for x, y, z in positions)
    lines.extend(f"vt {u:.6f} {1.0 - v:.6f}" for u, v in uv)
    lines.extend(f"vn {x:.5f} {y:.5f} {z:.5f}" for x, y, z in normal_out)
    for section in sections:
        lines.append(f"usemtl {section['name']}")
        triangles = flip_winding(indices[section["first"]:section["first"] + section["count"]]).reshape(-1, 3) + 1
        lines.extend(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}" for a, b, c in triangles)
    return ("\n".join(lines) + "\n").encode("utf-8")


def build_fbx(package, index, title, cache):
    data, normals, uv, indices, sections = mesh_for(package, index)
    assets.attach_materials(cache, sections)
    return fbx_from(title, data.positions, normals, uv, indices, sections, assets.mesh_bones(data), fbx.decoded_loader(cache.materials.image))


def fbx_from(title, raw_positions, normals, uv, indices, sections, bone_rows, load_png):
    positions = to_gltf_space(raw_positions.astype(np.float32) * UNIT_SCALE)
    out_normals = to_gltf_space(normals)
    out_uv = uv.astype(np.float32).copy()
    out_uv[:, 1] = 1.0 - out_uv[:, 1]
    bones = [
        {"name": bone["name"], "parent": bone["parent"], "position": [bone["position"][0] * UNIT_SCALE, bone["position"][2] * UNIT_SCALE, bone["position"][1] * UNIT_SCALE]}
        for bone in bone_rows
    ]
    return fbx.build(title, positions, out_normals, out_uv, flip_winding(indices), sections, bones, load_png)


def build_json(package):
    return json.dumps(assets.document(package), indent=2, ensure_ascii=False).encode("utf-8")


def build_png(package, index):
    from . import texture

    item = package.exports[index]
    tex = texture.parse(package, item)
    image = texture.to_image(package, tex, texture.MAX_SIDE)
    return texture.to_png_bytes(image)


def first_of(package, classes):
    for item in package.exports:
        if package.class_of(item) in classes:
            return item.index
    return -1
