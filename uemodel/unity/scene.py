import numpy as np

from .loader import object_key

UNITS_TO_CM = 100.0
MAX_VERTICES = 4_000_000
MAX_DEPTH = 64
TRANSFORM_TYPES = {"Transform", "RectTransform"}
MAIN_TEXTURES = ("_MainTex", "_BaseMap", "_BaseColorMap", "_Diffuse", "_Albedo", "_BaseTex", "_Tex", "_MaskTex")


def quaternion_matrix(q):
    x, y, z, w = q
    norm = x * x + y * y + z * z + w * w
    if norm == 0:
        return np.eye(3)
    s = 2.0 / norm
    return np.array([
        [1 - s * (y * y + z * z), s * (x * y - z * w), s * (x * z + y * w)],
        [s * (x * y + z * w), 1 - s * (x * x + z * z), s * (y * z - x * w)],
        [s * (x * z - y * w), s * (y * z + x * w), 1 - s * (x * x + y * y)],
    ])


def axis(value, name):
    found = getattr(value, name, None)
    return float(found if found is not None else getattr(value, name.upper(), 0.0))


def components_of(value, names):
    return tuple(axis(value, name) for name in names)


def local_matrix(transform):
    position = transform.m_LocalPosition
    rotation = transform.m_LocalRotation
    scale = transform.m_LocalScale
    matrix = np.eye(4)
    matrix[:3, :3] = quaternion_matrix(components_of(rotation, "xyzw")) @ np.diag(components_of(scale, "xyz"))
    matrix[:3, 3] = components_of(position, "xyz")
    return matrix


def component_of(loaded, go, kinds):
    for pair in go.m_Component:
        found = loaded.resolve(pair.component)
        if found is not None and found.type.name in kinds:
            return found
    return None


def transform_of(loaded, go):
    return component_of(loaded, go, TRANSFORM_TYPES)


def unity_to_view(vectors):
    return np.ascontiguousarray(vectors[:, [2, 0, 1]], dtype=np.float32)


class Hierarchy:
    def __init__(self, loaded):
        self.loaded = loaded
        self.world = {}

    def world_matrix(self, transform_reader, depth=0):
        key = object_key(transform_reader)
        if key in self.world:
            return self.world[key]
        transform = transform_reader.read()
        matrix = local_matrix(transform)
        father = self.loaded.resolve(transform.m_Father)
        if father is not None and depth < MAX_DEPTH and father.type.name in TRANSFORM_TYPES:
            matrix = self.world_matrix(father, depth + 1) @ matrix
        self.world[key] = matrix
        return matrix

    def descendants(self, go_reader):
        found = []
        pending = [go_reader]
        seen = set()
        while pending:
            current = pending.pop()
            key = object_key(current)
            if key in seen:
                continue
            seen.add(key)
            found.append(current)
            go = current.read()
            transform = transform_of(self.loaded, go)
            if transform is None:
                continue
            for child in transform.read().m_Children:
                child_transform = self.loaded.resolve(child)
                if child_transform is None:
                    continue
                owner = self.loaded.resolve(child_transform.read().m_GameObject)
                if owner is not None:
                    pending.append(owner)
        return found


def mesh_arrays(mesh_reader):
    from UnityPy.helpers.MeshHelper import MeshHandler

    mesh = mesh_reader.read()
    handler = MeshHandler(mesh)
    handler.process()
    if handler.m_Vertices is None or not len(handler.m_Vertices):
        return None
    positions = np.array(handler.m_Vertices, dtype=np.float32).reshape(-1, 3)
    count = len(positions)
    normals = np.array(handler.m_Normals, dtype=np.float32).reshape(-1, 3) if handler.m_Normals is not None and len(handler.m_Normals) == count else None
    uv = np.array(handler.m_UV0, dtype=np.float32).reshape(count, -1)[:, :2] if handler.m_UV0 is not None and len(handler.m_UV0) == count else None
    submeshes = [np.array(tris, dtype=np.uint32).reshape(-1, 3) for tris in handler.get_triangles() if len(tris)]
    return {"name": mesh.m_Name, "positions": positions, "normals": normals, "uv": uv, "submeshes": submeshes}


def transform_vertices(arrays, matrix):
    count = len(arrays["positions"])
    homogeneous = np.concatenate([arrays["positions"].astype(np.float64), np.ones((count, 1))], axis=1)
    moved = (homogeneous @ matrix.T)[:, :3]
    normals = arrays["normals"]
    if normals is None:
        rotated = np.zeros((count, 3), dtype=np.float32)
    else:
        linear = np.linalg.inv(matrix[:3, :3]).T if abs(np.linalg.det(matrix[:3, :3])) > 1e-12 else matrix[:3, :3]
        rotated = normals.astype(np.float64) @ linear.T
        length = np.linalg.norm(rotated, axis=1, keepdims=True)
        rotated = (rotated / np.where(length == 0, 1, length)).astype(np.float32)
    uv = arrays["uv"] if arrays["uv"] is not None else np.zeros((count, 2), dtype=np.float32)
    flipped = uv.astype(np.float32).copy()
    flipped[:, 1] = 1.0 - flipped[:, 1]
    mirrored = np.linalg.det(matrix[:3, :3]) < 0
    return unity_to_view(moved.astype(np.float32) * UNITS_TO_CM), unity_to_view(rotated), flipped, mirrored


def material_slots(loaded, renderer_pptrs):
    return [loaded.resolve(item) for item in renderer_pptrs]


def renderer_parts(loaded, go_reader):
    go = go_reader.read()
    mesh = None
    renderer = None
    mesh_filter = component_of(loaded, go, {"MeshFilter"})
    if mesh_filter is not None:
        mesh = loaded.resolve(mesh_filter.read().m_Mesh)
        renderer = component_of(loaded, go, {"MeshRenderer"})
    skinned = component_of(loaded, go, {"SkinnedMeshRenderer"})
    if skinned is not None:
        data = skinned.read()
        mesh = loaded.resolve(data.m_Mesh)
        renderer = skinned
    if mesh is None or renderer is None:
        return None
    return mesh, material_slots(loaded, renderer.read().m_Materials)


class Builder:
    def __init__(self, loaded, textures):
        self.loaded = loaded
        self.textures = textures
        self.positions = []
        self.normals = []
        self.uvs = []
        self.indices = []
        self.sections = []
        self.vertex_total = 0
        self.index_total = 0
        self.mesh_cache = {}

    def add(self, mesh_reader, materials, matrix):
        key = object_key(mesh_reader)
        if key not in self.mesh_cache:
            self.mesh_cache[key] = mesh_arrays(mesh_reader)
        arrays = self.mesh_cache[key]
        if arrays is None or self.vertex_total + len(arrays["positions"]) > MAX_VERTICES:
            return
        positions, normals, uv, mirrored = transform_vertices(arrays, matrix)
        for slot, triangles in enumerate(arrays["submeshes"]):
            ordered = triangles[:, [0, 2, 1]] if mirrored else triangles
            flat = (ordered.reshape(-1) + self.vertex_total).astype(np.uint32)
            material = materials[slot] if slot < len(materials) else (materials[-1] if materials else None)
            self.sections.append({"material": len(self.sections), "first": self.index_total, "count": len(flat), **self.textures.section(self.loaded, material, arrays["name"], slot)})
            self.indices.append(flat)
            self.index_total += len(flat)
        self.positions.append(positions)
        self.normals.append(normals)
        self.uvs.append(uv)
        self.vertex_total += len(positions)

    def result(self):
        if not self.positions:
            return None
        return {
            "positions": np.concatenate(self.positions),
            "normals": np.concatenate(self.normals),
            "uv": np.concatenate(self.uvs).astype(np.float32),
            "indices": np.concatenate(self.indices).astype(np.uint32),
            "sections": self.sections,
        }


def build_model(loaded, textures, go_reader=None, mesh_reader=None):
    builder = Builder(loaded, textures)
    if mesh_reader is not None:
        builder.add(mesh_reader, [], np.eye(4))
        return builder.result()
    hierarchy = Hierarchy(loaded)
    roots = hierarchy.descendants(go_reader) if go_reader is not None else [r for r in loaded.objects if r.type.name == "GameObject"]
    for reader in roots:
        parts = renderer_parts(loaded, reader)
        if parts is None:
            continue
        transform = transform_of(loaded, reader.read())
        matrix = hierarchy.world_matrix(transform) if transform is not None else np.eye(4)
        builder.add(parts[0], parts[1], matrix)
    return builder.result()
