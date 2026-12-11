import numpy as np

from . import properties
from .package import PackageError

MESH_COMPONENT_CLASSES = ("StaticMeshComponent", "SkeletalMeshComponent", "InstancedStaticMeshComponent", "HierarchicalInstancedStaticMeshComponent", "SplineMeshComponent")
MESH_PROPERTIES = ("StaticMesh", "SkeletalMesh", "SkeletalMeshAsset")
MAX_CLASS_DEPTH = 6
MAX_PARTS = 16
MAX_ATTACH_DEPTH = 24
IDENTITY = np.eye(4)


def rotator_to_quat(pitch, yaw, roll):
    half = np.radians([pitch, yaw, roll]) * 0.5
    sp, sy, sr = np.sin(half)
    cp, cy, cr = np.cos(half)
    return np.array([
        cr * sp * sy - sr * cp * cy,
        -cr * sp * cy - sr * cp * sy,
        cr * cp * sy - sr * sp * cy,
        cr * cp * cy + sr * sp * sy,
    ])


def quat_to_matrix(quat):
    x, y, z, w = quat
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def local_matrix(values):
    location = np.array(values.get("RelativeLocation") or [0, 0, 0], dtype=np.float64)[:3]
    rotation = np.array(values.get("RelativeRotation") or [0, 0, 0], dtype=np.float64)[:3]
    scale = np.array(values.get("RelativeScale3D") or [1, 1, 1], dtype=np.float64)[:3]
    matrix = np.eye(4)
    matrix[:3, :3] = quat_to_matrix(rotator_to_quat(*rotation)) @ np.diag(scale)
    matrix[:3, 3] = location
    return matrix


def column_major(matrix):
    return [float(v) for v in matrix.T.reshape(-1)]


class ClassComponents:
    def __init__(self):
        self.order = []
        self.entries = {}

    def merge(self, name, values, parent_name):
        entry = self.entries.get(name)
        if entry is None:
            self.order.append(name)
            self.entries[name] = {"values": dict(values), "parent": parent_name}
            return
        entry["values"].update({key: value for key, value in values.items() if value is not None})
        if parent_name:
            entry["parent"] = parent_name


def class_chain(cache, package, path, depth=0):
    chain = [(package, path)]
    if depth >= MAX_CLASS_DEPTH:
        return chain
    blueprint = next((item for item in package.exports if package.class_of(item) == "BlueprintGeneratedClass"), None)
    if blueprint is None or blueprint.super_index >= 0:
        return chain
    name = package.import_package(blueprint.super_index)
    target = cache.lookup(name) if name and not name.startswith("/Script/") else None
    if target and target != path:
        chain = class_chain(cache, cache.get(target), target, depth + 1) + chain
    return chain


def collect(cache, chain):
    found = ClassComponents()
    for package, _ in chain:
        scs_parent = {}
        for item in package.exports:
            if package.class_of(item) != "SCS_Node":
                continue
            values = properties.load_export(package, item)
            template = values.get("ComponentTemplate")
            if isinstance(template, properties.Ref) and template.index > 0:
                scs_parent[template.index - 1] = values.get("ParentComponentOrVariableName")
        for item in package.exports:
            cls = package.class_of(item)
            if cls not in MESH_COMPONENT_CLASSES and not cls.endswith("Component"):
                continue
            values = properties.load_export(package, item)
            attach = values.get("AttachParent")
            parent_name = None
            if isinstance(attach, properties.Ref) and attach.index > 0:
                parent_name = package.exports[attach.index - 1].name
            elif item.index in scs_parent:
                parent_name = scs_parent[item.index]
            name = item.name.replace("_GEN_VARIABLE", "")
            found.merge(name, {**values, "__class": cls, "__package": package}, parent_name)
    return found


def world_matrix(found, name, depth=0):
    entry = found.entries.get(name)
    if entry is None or depth > MAX_ATTACH_DEPTH:
        return IDENTITY.copy()
    matrix = local_matrix(entry["values"])
    parent = entry["parent"]
    if parent:
        return world_matrix(found, str(parent).replace("_GEN_VARIABLE", ""), depth + 1) @ matrix
    return matrix


def mesh_target(cache, entry):
    package = entry["values"]["__package"]
    for key in MESH_PROPERTIES:
        ref = entry["values"].get(key)
        if isinstance(ref, properties.Ref) and ref.index < 0:
            name = package.import_package(ref.index)
            target = cache.lookup(name) if name else None
            if target:
                return target
    return None


def parts(cache, path, build_payload):
    package = cache.get(path)
    found = collect(cache, class_chain(cache, package, path))
    result = []
    for name in found.order:
        entry = found.entries[name]
        if entry["values"].get("__class") not in MESH_COMPONENT_CLASSES:
            continue
        target = mesh_target(cache, entry)
        if target is None:
            continue
        mesh_package = cache.get(target)
        export = next((item for item in mesh_package.exports if mesh_package.class_of(item) in ("StaticMesh", "SkeletalMesh")), None)
        if export is None:
            continue
        payload = build_payload(mesh_package, export)
        payload["name"] = name
        result.append({"mesh": payload, "matrix": column_major(world_matrix(found, name))})
        if len(result) >= MAX_PARTS:
            break
    if not result:
        raise PackageError("blueprint sem componentes de malha")
    return result
