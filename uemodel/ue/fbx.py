import base64
import struct

import numpy as np

FBX_VERSION = 7400
FOOT_ID = bytes([0xFA, 0xBC, 0xAB, 0x09, 0xD0, 0xC8, 0xD4, 0x66, 0xB1, 0x76, 0xFB, 0x83, 0x1C, 0xF7, 0x26, 0x7E])
FOOT_MAGIC = bytes([0xF8, 0x5A, 0x8C, 0x6A, 0xDE, 0xF5, 0xD9, 0x7E, 0xEC, 0xE9, 0x0C, 0xE3, 0x75, 0x8F, 0x29, 0x0B])
HEADER = b"Kaydara FBX Binary  \x00\x1a\x00"
NULL_RECORD = b"\x00" * 13
ARRAY_CODES = {"f": "<f4", "d": "<f8", "l": "<i8", "i": "<i4"}
ID_SCENE_ROOT = 0
UNIT_SCALE_FACTOR = 100.0


class Node:
    def __init__(self, name, *props, children=None):
        self.name = name
        self.props = list(props)
        self.children = list(children or [])

    def add(self, node):
        self.children.append(node)
        return node


class Raw:
    def __init__(self, data):
        self.data = data


class Arr:
    def __init__(self, code, values):
        self.code = code
        self.values = np.ascontiguousarray(values, dtype=ARRAY_CODES[code])


def prop_bytes(value):
    if isinstance(value, Arr):
        body = value.values.tobytes()
        return value.code.encode() + struct.pack("<III", value.values.size, 0, len(body)) + body
    if isinstance(value, Raw):
        return b"R" + struct.pack("<I", len(value.data)) + value.data
    if isinstance(value, bool):
        return b"C" + struct.pack("<B", int(value))
    if isinstance(value, int):
        if -2**31 <= value < 2**31:
            return b"I" + struct.pack("<i", value)
        return b"L" + struct.pack("<q", value)
    if isinstance(value, float):
        return b"D" + struct.pack("<d", value)
    encoded = value.encode("utf-8")
    return b"S" + struct.pack("<I", len(encoded)) + encoded


def node_bytes(node, offset):
    body = b"".join(prop_bytes(p) for p in node.props)
    name = node.name.encode("ascii")
    header_size = 13 + len(name)
    cursor = offset + header_size + len(body)
    children = b""
    for child in node.children:
        piece = node_bytes(child, cursor + len(children))
        children += piece
    if node.children:
        children += NULL_RECORD
    end = cursor + len(children)
    head = struct.pack("<IIIB", end, len(node.props), len(body), len(name)) + name
    return head + body + children


def serialize(roots):
    out = bytearray(HEADER + struct.pack("<I", FBX_VERSION))
    for root in roots:
        out += node_bytes(root, len(out))
    out += NULL_RECORD
    out += FOOT_ID
    out += b"\x00" * 4
    pad = ((len(out) + 15) & -16) - len(out)
    out += b"\x00" * (pad or 16)
    out += struct.pack("<I", FBX_VERSION)
    out += b"\x00" * 120
    out += FOOT_MAGIC
    return bytes(out)


def p70(*rows):
    return Node("Properties70", children=[Node("P", *row) for row in rows])


class Ids:
    def __init__(self):
        self.value = 1000

    def next(self):
        self.value += 1
        return self.value


def header_nodes():
    return [
        Node("FBXHeaderExtension", children=[
            Node("FBXHeaderVersion", 1003),
            Node("FBXVersion", FBX_VERSION),
            Node("Creator", "UEModel3x"),
        ]),
        Node("GlobalSettings", children=[
            Node("Version", 1000),
            p70(
                ("UpAxis", "int", "Integer", "", 1),
                ("UpAxisSign", "int", "Integer", "", 1),
                ("FrontAxis", "int", "Integer", "", 2),
                ("FrontAxisSign", "int", "Integer", "", 1),
                ("CoordAxis", "int", "Integer", "", 0),
                ("CoordAxisSign", "int", "Integer", "", 1),
                ("UnitScaleFactor", "double", "Number", "", UNIT_SCALE_FACTOR),
            ),
        ]),
    ]


def geometry_node(gid, name, positions, normals, uvs, indices, material_per_triangle):
    triangles = indices.reshape(-1, 3).astype(np.int64)
    polygon = triangles.copy()
    polygon[:, 2] = -polygon[:, 2] - 1
    flat_normals = normals[triangles.reshape(-1)]
    flat_uvs = uvs[triangles.reshape(-1)]
    geo = Node("Geometry", gid, f"{name}\x00\x01Geometry", "Mesh")
    geo.add(Node("GeometryVersion", 124))
    geo.add(Node("Vertices", Arr("d", positions.reshape(-1))))
    geo.add(Node("PolygonVertexIndex", Arr("i", polygon.reshape(-1))))
    geo.add(Node("LayerElementNormal", 0, children=[
        Node("Version", 101), Node("Name", ""),
        Node("MappingInformationType", "ByPolygonVertex"),
        Node("ReferenceInformationType", "Direct"),
        Node("Normals", Arr("d", flat_normals.reshape(-1))),
    ]))
    geo.add(Node("LayerElementUV", 0, children=[
        Node("Version", 101), Node("Name", "UVMap"),
        Node("MappingInformationType", "ByPolygonVertex"),
        Node("ReferenceInformationType", "Direct"),
        Node("UV", Arr("d", flat_uvs.reshape(-1))),
    ]))
    geo.add(Node("LayerElementMaterial", 0, children=[
        Node("Version", 101), Node("Name", ""),
        Node("MappingInformationType", "ByPolygon"),
        Node("ReferenceInformationType", "IndexToDirect"),
        Node("Materials", Arr("i", material_per_triangle)),
    ]))
    geo.add(Node("Layer", 0, children=[
        Node("Version", 100),
        Node("LayerElement", children=[Node("Type", "LayerElementNormal"), Node("TypedIndex", 0)]),
        Node("LayerElement", children=[Node("Type", "LayerElementMaterial"), Node("TypedIndex", 0)]),
        Node("LayerElement", children=[Node("Type", "LayerElementUV"), Node("TypedIndex", 0)]),
    ]))
    return geo


def decode_png(url):
    if not url or not url.startswith("data:image/png;base64,"):
        return None
    return base64.b64decode(url.split(",", 1)[1])


class Scene:
    def __init__(self):
        self.ids = Ids()
        self.objects = []
        self.connections = []

    def connect(self, child, parent, prop=None):
        row = ["OP", child, parent, prop] if prop else ["OO", child, parent]
        self.connections.append(Node("C", *row))

    def add_texture(self, name, png, prop, material_id):
        video_id, texture_id = self.ids.next(), self.ids.next()
        video = Node("Video", video_id, f"{name}\x00\x01Video", "Clip")
        video.add(Node("Type", "Clip"))
        video.add(p70(("Path", "KString", "XRefUrl", "", f"{name}.png")))
        video.add(Node("UseMipMap", 0))
        video.add(Node("Filename", f"{name}.png"))
        video.add(Node("RelativeFilename", f"{name}.png"))
        video.add(Node("Content", Raw(png)))
        tex = Node("Texture", texture_id, f"{name}\x00\x01Texture", "")
        tex.add(Node("Type", "TextureVideoClip"))
        tex.add(Node("Version", 202))
        tex.add(Node("TextureName", f"{name}\x00\x01Texture"))
        tex.add(Node("Media", f"{name}\x00\x01Video"))
        tex.add(Node("FileName", f"{name}.png"))
        tex.add(Node("RelativeFilename", f"{name}.png"))
        self.objects += [video, tex]
        self.connect(video_id, texture_id)
        self.connect(texture_id, material_id, prop)
        return texture_id


def material_node(scene, name, color):
    mid = scene.ids.next()
    rgb = [float(c) for c in (color or [0.8, 0.8, 0.8])[:3]]
    node = Node("Material", mid, f"{name}\x00\x01Material", "")
    node.add(Node("Version", 102))
    node.add(Node("ShadingModel", "phong"))
    node.add(p70(("DiffuseColor", "Color", "", "A", rgb[0], rgb[1], rgb[2]), ("Shininess", "double", "Number", "", 20.0)))
    scene.objects.append(node)
    return mid


def build(title, positions, normals, uvs, indices, sections, bones, load_png):
    scene = Scene()
    geo_id, model_id = scene.ids.next(), scene.ids.next()
    material_ids = []
    cache = {}
    per_triangle = np.zeros(len(indices) // 3, dtype=np.int32)
    for slot, section in enumerate(sections):
        mid = material_node(scene, section["name"], section.get("color"))
        material_ids.append(mid)
        first, count = section["first"] // 3, section["count"] // 3
        per_triangle[first:first + count] = slot
        for kind, prop in (("diffuse", "DiffuseColor"), ("normal", "NormalMap"), ("emissive", "EmissiveColor"), ("specular", "SpecularColor")):
            path = (section.get("textures") or {}).get(kind)
            if not path:
                continue
            if path not in cache:
                cache[path] = load_png(path)
            if cache[path]:
                scene.add_texture(path.rsplit("/", 1)[-1] + "_" + kind, cache[path], prop, mid)
    scene.objects.append(geometry_node(geo_id, title, positions, normals, uvs, indices, per_triangle))
    model = Node("Model", model_id, f"{title}\x00\x01Model", "Mesh")
    model.add(Node("Version", 232))
    model.add(p70(("Lcl Translation", "Lcl Translation", "", "A", 0.0, 0.0, 0.0)))
    scene.objects.append(model)
    scene.connect(model_id, ID_SCENE_ROOT)
    scene.connect(geo_id, model_id)
    for mid in material_ids:
        scene.connect(mid, model_id)
    bone_ids = []
    for index, bone in enumerate(bones):
        bid, attr = scene.ids.next(), scene.ids.next()
        parent = bone["parent"]
        world = np.array(bone["position"], dtype=np.float64)
        local = world - (np.array(bones[parent]["position"], dtype=np.float64) if 0 <= parent < index else 0.0)
        node = Node("Model", bid, f"{bone['name']}\x00\x01Model", "LimbNode")
        node.add(Node("Version", 232))
        node.add(p70(("Lcl Translation", "Lcl Translation", "", "A", float(local[0]), float(local[1]), float(local[2]))))
        attribute = Node("NodeAttribute", attr, f"{bone['name']}\x00\x01NodeAttribute", "LimbNode")
        attribute.add(Node("TypeFlags", "Skeleton"))
        scene.objects += [node, attribute]
        scene.connect(attr, bid)
        scene.connect(bid, bone_ids[parent] if 0 <= parent < index else ID_SCENE_ROOT)
        bone_ids.append(bid)
    counts = {}
    for obj in scene.objects:
        counts[obj.name] = counts.get(obj.name, 0) + 1
    definitions = Node("Definitions", children=[Node("Version", 100), Node("Count", sum(counts.values()))] + [
        Node("ObjectType", name, children=[Node("Count", count)]) for name, count in counts.items()
    ])
    roots = header_nodes() + [
        Node("Documents", children=[Node("Count", 1), Node("Document", 1, "Scene", "Scene", children=[Node("RootNode", 0)])]),
        Node("References"),
        definitions,
        Node("Objects", children=scene.objects),
        Node("Connections", children=scene.connections),
    ]
    return serialize(roots)


def decoded_loader(url_for):
    return lambda path: decode_png(url_for(path))
