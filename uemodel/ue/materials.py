import base64
import re
import threading
from collections import OrderedDict

from . import properties, texture
from .package import PackageError

MAX_PARENT_DEPTH = 8
TEXTURE_SIDE = 1024
TEXTURE_CACHE_SIZE = 96
MATERIAL_CLASSES = ("MaterialInstanceConstant", "MaterialInstanceDynamic", "MaterialInstance", "Material")
SAMPLE_PREFIX = "MaterialExpressionTextureSample"
READ_ERRORS = (PackageError, EOFError, ValueError, IndexError, KeyError, OverflowError, AttributeError, TypeError)

DIFFUSE_NAMES = [
    "Main_BaseColor", "Trunk_BaseColor", "ShadedDiffuse", "LitDiffuse", "Base Colour", "CLRM", "Diffuse_Map", "Base Color", "Base_Tex", "BaseTex",
    "ColorTexture", "Background Diffuse", "BG Diffuse Texture", "Diffuse", "Diffuse_1", "DiffuseTexture", "DiffuseMap", "Diffuse A", "Base Color Map",
    "DesatTexture", "Diffuse A Map", "Diffuse Top", "Diffuse Side", "Base Diffuse", "Diffuse Base", "Diffuse Base Map", "Diffuse Color Map", "diff",
    "BaseColor_Tex", "UDR", "DiffuseLayer1", "1 - Albedo", "albedo", "Albedo", "Aldebo", "ALB", "TextureAlbedo", "AlbedoTex", "Color_Texture", "color",
    "Base_D", "Tex_BaseColor", "AlbedoColour", "BCR", "Base Texture", "BaseColour", "Color Map", "Base Color - Texture", "BaseColor Map",
    "VT_Tex_SkinBase_BC", "Base Color Texture", "BaseColorTexture", "BaseColor_Texture", "Base_Color", "BaseColor", "Basecolor", "Tex_BC", "TexA_BC",
    "BaseDiffuse", "Base Texture Color", "BaseColorA", "BC", "BCA", "BC_Map", "Base Map", "BCE", "Color", "CO", "CO_", "CO_1", "Base_CO", "Bc",
    "BaseColorVT", "Tex_Color", "Color Tex", "TexColor", "AlbedMap", "Tex_Colormap", "ColorMap", "Main_T_BaseColor", "Base_Texture", "T_BaseColor",
    "Skin Diffuse", "Color_MAIN", "MainTex", "C", "Primary Base Color", "BaseColor_NonVT", "BaseMap", "Tex_SkinBase_BC", "BC_Texture", "RGBMap",
    "RGB_Map", "Texture", "ColorOpacity", "AlbedoTexture", "Albedo Texture", "BaseColor_Map", "Color_Main", "Texture_BC", "DF", "BCM",
]
NORMAL_NAMES = [
    "Main_Normal", "Trunk_Normal", "T_Normal", "normal", "normalmap", "NRRO", "Base Normal", "BaseNormalMap", "Normal Map", "Base Normal Map",
    "Normals", "Normal", "NormalA", "NormalTexture", "Normal Texture", "Normal_Texture", "NormalMap", "NormalMap Texture", "Normal Tex",
    "Normal A Map", "Fallback Normal", "Base_N", "BaseNormal_Tex", "Base_Normal", "BaseNormal", "Normal Base", "NormalVT", "TextureNormal",
    "Tex_BakedNormal", "TexNor", "BakedNormalMap", "Normal Base Map", "Tex_NM", "TexA_NM", "Normal_Tex", "N", "NM", "NM_1", "Base_NM", "NRM",
    "T_NRM", "Base NRM", "NRH", "Skin Normal", "Normal_MAIN", "Tex_SkinBase_N", "Normal_VT", "NRM_Map",
]
SPECULAR_NAMES = [
    "Main_ORM", "Trunk_Specular", "PackedTexture", "SpecularMasks", "Specular", "SpecMap", "T_Specular", "AORoughnessMetallic", "MG", "ORM",
    "MRAE", "MRAS", "MRAO", "MRA", "MRAO_Map", "MRS", "LP", "LP_1", "Base_LP", "MRO_Tex", "TextureRMA", "Tex_MultiMask", "Tex_Multi", "MultiMaskMap",
    "MRO Map", "MRO", "msr", "Base_ORM", "SRM", "AO", "Pack", "PAK", "T_PAK", "Packed Tex", "Packed Texture", "Tex_SkinBase_ORM",
]
EMISSIVE_NAMES = [
    "Emissive", "EmissiveTexture", "EmmisiveColorTexture", "EmissiveColorTexture", "EmissiveColor", "EmissiveMask", "TextureEmissive", "TexEm",
    "Main_T_Emissive", "VT Emissive",
]
COLOR_NAMES = ["ColorMult", "Color_mul", "Base Color", "BaseColor", "Color", "color", "DiffuseColor", "tex1_CO", "ColorA", "ALB", "AlbedoColor"]

REGEX_NORMAL = re.compile(r"^NO_|.*Norm.*|(?:_N|_NM|_NRM)$", re.IGNORECASE)
REGEX_SPECULAR = re.compile(r".*(?:Specu|_S_|MR|(?<!no)RM).*|(?:_S|_LP|_PAK)$", re.IGNORECASE)
REGEX_EMISSIVE = re.compile(r".*Emiss.*|(?:_E|_EM)$", re.IGNORECASE)
REGEX_DIFFUSE = re.compile(r".*(?:Diff|_?Albedo|_?Base_?Colou?r).*|(?:^|[_ ])Colou?r(?:[_ ]|$)|(?:_Tex|_D|_DIF|_DM|_C|_CM|_DS|_DA)$", re.IGNORECASE)
SLOTS = (("normal", NORMAL_NAMES, REGEX_NORMAL), ("specular", SPECULAR_NAMES, REGEX_SPECULAR), ("emissive", EMISSIVE_NAMES, REGEX_EMISSIVE), ("diffuse", DIFFUSE_NAMES, REGEX_DIFFUSE))


def classify(name):
    for slot, _, pattern in SLOTS:
        if pattern.match(name):
            return slot
    return None


def pick_slots(textures):
    chosen = {}
    lowered = {key.lower(): key for key in textures}
    for slot, names, _ in SLOTS:
        for candidate in names:
            key = lowered.get(candidate.lower())
            if key is not None:
                chosen[slot] = textures[key]
                break
    for name, path in textures.items():
        slot = classify(name)
        if slot and slot not in chosen:
            chosen[slot] = path
    return chosen


def parameter_name(item):
    info = item.get("ParameterInfo") if isinstance(item, dict) else None
    if isinstance(info, dict):
        return str(info.get("Name") or "")
    return str(item.get("ParameterName") or "") if isinstance(item, dict) else ""


class MaterialResolver:
    def __init__(self, cache):
        self._cache = cache
        self._textures = OrderedDict()
        self._lock = threading.Lock()

    def _target(self, package, ref):
        if not isinstance(ref, properties.Ref) or ref.index >= 0:
            return None
        name = package.import_package(ref.index)
        if not name or name.startswith("/Script/"):
            return None
        return self._cache.lookup(name)

    def _material_export(self, package):
        for item in package.exports:
            if package.class_of(item) in MATERIAL_CLASSES:
                return item
        return None

    def _collect(self, path, found, depth, seen):
        if depth > MAX_PARENT_DEPTH or path in seen:
            return
        seen.add(path)
        package = self._cache.get(path)
        export = self._material_export(package)
        if export is None:
            return
        values = properties.load_export(package, export)
        for item in values.get("TextureParameterValues") or []:
            name = parameter_name(item)
            target = self._target(package, item.get("ParameterValue")) if isinstance(item, dict) else None
            if name and target:
                found["textures"].setdefault(name, target)
        for item in values.get("VectorParameterValues") or []:
            name = parameter_name(item)
            value = item.get("ParameterValue") if isinstance(item, dict) else None
            if name and isinstance(value, list) and len(value) >= 3:
                found["colors"].setdefault(name, [float(v) for v in value[:3]])
        if package.class_of(export) == "Material":
            self._collect_expressions(package, found)
            return
        parent = self._target(package, values.get("Parent"))
        if parent:
            self._collect(parent, found, depth + 1, seen)

    def _collect_expressions(self, package, found):
        for item in package.exports:
            if not package.class_of(item).startswith(SAMPLE_PREFIX):
                continue
            values = properties.load_export(package, item)
            target = self._target(package, values.get("Texture"))
            if not target:
                continue
            name = str(values.get("ParameterName") or "") or package.import_package(values["Texture"].index).rsplit("/", 1)[-1]
            found["textures"].setdefault(name, target)
        for position, imported in enumerate(package.imports):
            if imported.class_name != "Texture2D":
                continue
            name = package.import_package(-(position + 1))
            target = self._cache.lookup(name) if name and not name.startswith("/Script/") else None
            if target:
                found["textures"].setdefault(name.rsplit("/", 1)[-1], target)

    def resolve(self, material_path):
        key = (material_path or "").split(".")[0]
        target = self._cache.lookup(key) if key else None
        empty = {"diffuse": None, "normal": None, "specular": None, "emissive": None, "color": None}
        if target is None:
            return empty
        found = {"textures": {}, "colors": {}}
        try:
            self._collect(target, found, 0, set())
        except READ_ERRORS:
            return empty
        slots = pick_slots(found["textures"])
        color = None
        lowered = {name.lower(): value for name, value in found["colors"].items()}
        for candidate in COLOR_NAMES:
            if candidate.lower() in lowered:
                color = lowered[candidate.lower()]
                break
        return {**empty, **slots, "color": color}

    def image(self, path):
        with self._lock:
            cached = self._textures.get(path)
            if cached is not None:
                self._textures.move_to_end(path)
                return cached
        url = self._load_image(path)
        with self._lock:
            self._textures[path] = url
            while len(self._textures) > TEXTURE_CACHE_SIZE:
                self._textures.popitem(last=False)
        return url

    def _load_image(self, path):
        try:
            package = self._cache.get(path)
            for item in package.exports:
                if package.class_of(item) == "Texture2D":
                    data = texture.parse(package, item)
                    image = texture.to_image(package, data, TEXTURE_SIDE)
                    png = texture.to_png_bytes(image, TEXTURE_SIDE)
                    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        except READ_ERRORS:
            return None
        return None
