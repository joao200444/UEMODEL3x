import struct

import numpy as np

from . import mesh, properties
from .binary import Reader
from .package import PackageError

ACF_NONE, ACF_FLOAT96, ACF_FIXED48, ACF_INTERVAL32, ACF_FIXED32, ACF_FLOAT32, ACF_IDENTITY = range(7)
AKF_CONSTANT, AKF_VARIABLE, AKF_PER_TRACK = range(3)
COMPONENTS_PER_MASK = (3, 1, 1, 2, 1, 2, 2, 3)
ERROR_STATS_BYTES = 16
MAX_SAMPLED_FRAMES = 600
MAX_TRACKS = 4096
Q16 = 32767.0
Q10 = 511.0
Q11 = 1023.0


def align4(position):
    return (position + 3) & ~3


def normalize_w(x, y, z):
    squared = 1.0 - x * x - y * y - z * z
    return float(np.sqrt(squared)) if squared > 0.0 else 0.0


def float32_component(value, exponent_shift, mantissa_mask, high_mask, left):
    bits = (((((value >> exponent_shift) & 7) + 123) << 23) | (((value & mantissa_mask) | ((32 * (value & high_mask)) & 0xFFFFFFFF)) << left)) & 0xFFFFFFFF
    return struct.unpack("<f", struct.pack("<I", bits))[0]


def read_quat(reader, fmt, mask, mins, ranges):
    if fmt in (ACF_NONE, ACF_FLOAT96):
        x, y, z = struct.unpack("<3f", reader.read(12))
        return (x, y, z, normalize_w(x, y, z))
    if fmt == ACF_FIXED48:
        parts = [reader.u16() if mask & bit else 32767 for bit in (1, 2, 4)]
        x, y, z = [(value - 32767) / Q16 for value in parts]
        return (x, y, z, normalize_w(x, y, z))
    if fmt in (ACF_FIXED32, ACF_INTERVAL32):
        packed = reader.u32()
        x = ((packed >> 21) - 1023) / Q11
        y = (((packed & 0x001FFC00) >> 10) - 1023) / Q11
        z = ((packed & 0x3FF) - 511) / Q10
        if fmt == ACF_INTERVAL32:
            x = x * ranges[0] + mins[0]
            y = y * ranges[1] + mins[1]
            z = z * ranges[2] + mins[2]
        return (x, y, z, normalize_w(x, y, z))
    if fmt == ACF_FLOAT32:
        packed = reader.u32()
        ux, uy, uz = packed >> 21, (packed & 0x001FFC00) >> 10, packed & 0x3FF
        x = float32_component(ux, 7, 0x7F, 0xFFFFFC00, 16)
        y = float32_component(uy, 7, 0x7F, 0xFFFFFC00, 16)
        z = float32_component(uz, 6, 0x3F, 0xFFFFFE00, 17)
        return (x, y, z, normalize_w(x, y, z))
    if fmt == ACF_IDENTITY:
        return (0.0, 0.0, 0.0, 1.0)
    raise PackageError(f"rotacao: formato {fmt} desconhecido")


def read_vector(reader, fmt, mask, mins, ranges, per_track):
    if fmt in (ACF_NONE, ACF_FLOAT96):
        if per_track and mask & 7:
            return tuple(reader.f32() if mask & bit else 0.0 for bit in (1, 2, 4))
        return struct.unpack("<3f", reader.read(12))
    if fmt == ACF_INTERVAL32:
        packed = reader.u32()
        x = (((packed & 0x3FF) - 511) / Q10) * ranges[0] + mins[0]
        y = ((((packed & 0x001FFC00) >> 10) - 1023) / Q11) * ranges[1] + mins[1]
        z = (((packed >> 21) - 1023) / Q11) * ranges[2] + mins[2]
        return (x, y, z)
    if fmt == ACF_FIXED48:
        if per_track:
            parts = [reader.u16() if mask & bit else None for bit in (1, 2, 4)]
            return tuple(0.0 if value is None else (value - 255) / 1.0 for value in parts)
        x, y, z = [(reader.u16() - 32767) / Q16 * 128.0 for _ in range(3)]
        return (x, y, z)
    if fmt == ACF_IDENTITY:
        return (0.0, 0.0, 0.0)
    raise PackageError(f"vetor: formato {fmt} desconhecido")


def read_times(reader, count, frames):
    if count <= 1:
        return None
    if frames < 256:
        values = [reader.u8() for _ in range(count)]
    else:
        values = [reader.u16() for _ in range(count)]
    reader.pos = align4(reader.pos)
    return values


def read_per_track(reader, frames, is_rotation):
    packed = reader.u32()
    fmt = packed >> 28
    mask = (packed >> 24) & 0xF
    count = packed & 0xFFFFFF
    mins = [0.0, 0.0, 0.0]
    ranges = [0.0, 0.0, 0.0]
    if fmt == ACF_INTERVAL32:
        for index, bit in enumerate((1, 2, 4)):
            if mask & bit:
                mins[index] = reader.f32()
                ranges[index] = reader.f32()
    keys = []
    for _ in range(count):
        keys.append(read_quat(reader, fmt, mask, mins, ranges) if is_rotation else read_vector(reader, fmt, mask, mins, ranges, True))
    reader.pos = align4(reader.pos)
    times = read_times(reader, count, frames) if mask & 8 else None
    return keys, times


def read_key_lerp(reader, offset, count, fmt, frames, has_times, is_rotation):
    reader.pos = offset
    if is_rotation and count == 1:
        fmt = ACF_FLOAT96
    elif not is_rotation and count == 1:
        fmt = ACF_NONE
    mins = [0.0, 0.0, 0.0]
    ranges = [0.0, 0.0, 0.0]
    if fmt == ACF_INTERVAL32:
        mins = list(struct.unpack("<3f", reader.read(12)))
        ranges = list(struct.unpack("<3f", reader.read(12)))
    keys = [read_quat(reader, fmt, 7, mins, ranges) if is_rotation else read_vector(reader, fmt, 7, mins, ranges, False) for _ in range(count)]
    reader.pos = align4(reader.pos)
    times = read_times(reader, count, frames) if has_times else None
    return keys, times


class TrackData:
    __slots__ = ("pos", "pos_t", "rot", "rot_t", "scale", "scale_t")

    def __init__(self):
        self.pos = self.rot = self.scale = None
        self.pos_t = self.rot_t = self.scale_t = None


class AnimationData:
    def __init__(self, frames, length, track_bones, tracks):
        self.frames = frames
        self.length = length
        self.track_bones = track_bones
        self.tracks = tracks


def parse_compressed(package, export, values):
    properties.load_export(package, export)
    reader = properties.object_reader(package, export)
    reader.skip(4)
    reader.skip(16)
    strip = reader.u8()
    reader.u8()
    if not strip & 1:
        raise PackageError("animacao com dados de editor nao suportada")
    if not reader.u32():
        raise PackageError("animacao sem dados comprimidos")
    reader.i32()
    count = reader.i32()
    if not 0 <= count <= MAX_TRACKS:
        raise PackageError("mapa de trilhas invalido")
    track_bones = [reader.i32() for _ in range(count)]
    reader.skip(8 * reader.i32())
    stream_size = reader.i32()
    external = reader.u32()
    if external:
        raise PackageError("animacao em bulk data nao suportada")
    serialized = reader.read(stream_size)
    reader.fstring()
    reader.fstring()
    reader.skip(reader.i32())
    frames = reader.i32()
    editor_only = bool(package.flags & 0x80000000)
    if not editor_only:
        reader.skip(ERROR_STATS_BYTES)
    key_format, trans_fmt, rot_fmt, scale_fmt = reader.u8(), reader.u8(), reader.u8(), reader.u8()
    byte_stream_size = reader.i32()
    offset_count = reader.i32()
    scale_offset_count = reader.i32()
    strip_size = reader.i32()
    head = Reader(serialized)
    offsets = [head.i32() for _ in range(offset_count)]
    scale_offsets = [head.i32() for _ in range(scale_offset_count)]
    stream = serialized[head.pos:head.pos + byte_stream_size]
    return {
        "frames": frames or int(values.get("NumFrames") or 0),
        "key_format": key_format,
        "formats": (trans_fmt, rot_fmt, scale_fmt),
        "offsets": offsets,
        "scale_offsets": scale_offsets,
        "strip": strip_size,
        "stream": stream,
        "track_bones": track_bones,
    }


def decode_tracks(info):
    stream = info["stream"]
    frames = info["frames"]
    reader = Reader(stream)
    tracks = []
    count = len(info["track_bones"])
    offsets = info["offsets"]
    scale_offsets = info["scale_offsets"]
    for index in range(count):
        track = TrackData()
        if info["key_format"] == AKF_PER_TRACK:
            trans_offset, rot_offset = offsets[index * 2], offsets[index * 2 + 1]
            scale_offset = scale_offsets[index] if scale_offsets else -1
            if trans_offset != -1:
                reader.pos = trans_offset
                track.pos, track.pos_t = read_per_track(reader, frames, False)
            if rot_offset != -1:
                reader.pos = rot_offset
                track.rot, track.rot_t = read_per_track(reader, frames, True)
            if scale_offset != -1:
                reader.pos = scale_offset
                track.scale, track.scale_t = read_per_track(reader, frames, False)
        else:
            variable = info["key_format"] == AKF_VARIABLE
            t_off, t_cnt, r_off, r_cnt = offsets[index * 4:index * 4 + 4]
            if t_cnt > 0:
                track.pos, track.pos_t = read_key_lerp(reader, t_off, t_cnt, info["formats"][0], frames, variable, False)
            if r_cnt > 0:
                track.rot, track.rot_t = read_key_lerp(reader, r_off, r_cnt, info["formats"][1], frames, variable, True)
            if scale_offsets and index * 2 + 1 < len(scale_offsets):
                s_off, s_cnt = scale_offsets[index * 2], scale_offsets[index * 2 + 1]
                if s_cnt > 0 and s_off > 0:
                    track.scale, track.scale_t = read_key_lerp(reader, s_off, s_cnt, info["formats"][2], frames, variable, False)
        tracks.append(track)
    return tracks


def sample_keys(keys, times, frame, frames, default):
    if not keys:
        return default
    if len(keys) == 1:
        return keys[0]
    span = max(frames - 1, 1)
    positions = times if times else [index * span / (len(keys) - 1) for index in range(len(keys))]
    if frame <= positions[0]:
        return keys[0]
    if frame >= positions[-1]:
        return keys[-1]
    low, high = 0, len(positions) - 1
    while high - low > 1:
        mid = (low + high) // 2
        if positions[mid] <= frame:
            low = mid
        else:
            high = mid
    width = positions[high] - positions[low]
    alpha = 0.0 if width <= 0 else (frame - positions[low]) / width
    a, b = np.array(keys[low], dtype=np.float64), np.array(keys[high], dtype=np.float64)
    if len(a) == 4:
        if np.dot(a, b) < 0:
            b = -b
        blended = a + (b - a) * alpha
        norm = np.linalg.norm(blended)
        return tuple(blended / norm) if norm > 0 else tuple(a)
    return tuple(a + (b - a) * alpha)


def skeleton_pose(skeleton_package, skeleton_export):
    properties.load_export(skeleton_package, skeleton_export)
    reader = properties.object_reader(skeleton_package, skeleton_export)
    reader.skip(4)
    return mesh.read_ref_skeleton(skeleton_package, reader)


def bone_world_frames(infos, pose, animation, sample_frames):
    bones = len(infos)
    by_bone = {bone: track for bone, track in zip(animation.track_bones, animation.tracks)}
    result = np.zeros((len(sample_frames), bones, 3), dtype=np.float32)
    for slot, frame in enumerate(sample_frames):
        rotations = [None] * bones
        translations = [None] * bones
        scales = [None] * bones
        for index in range(bones):
            base = pose[index]
            quat, trans, scale = tuple(base[0:4]), tuple(base[4:7]), tuple(base[7:10])
            track = by_bone.get(index)
            if track is not None:
                quat = sample_keys(track.rot, track.rot_t, frame, animation.frames, quat)
                trans = sample_keys(track.pos, track.pos_t, frame, animation.frames, trans)
                scale = sample_keys(track.scale, track.scale_t, frame, animation.frames, scale)
            parent = infos[index][1]
            quat_a, trans_a, scale_a = np.array(quat), np.array(trans), np.array(scale)
            if 0 <= parent < index:
                rotations[index] = mesh.multiply_quat(rotations[parent], quat_a)
                translations[index] = mesh.rotate(rotations[parent], scales[parent] * trans_a) + translations[parent]
                scales[index] = scales[parent] * scale_a
            else:
                rotations[index], translations[index], scales[index] = quat_a, trans_a, scale_a
            result[slot, index] = translations[index]
    return result


def decode(package, export):
    values = properties.load_export(package, export)
    info = parse_compressed(package, export, values)
    tracks = decode_tracks(info)
    length = float(values.get("SequenceLength") or 0.0)
    return AnimationData(info["frames"], length, info["track_bones"], tracks), values


def sample_indices(frames):
    if frames <= MAX_SAMPLED_FRAMES:
        return list(range(frames))
    step = frames / MAX_SAMPLED_FRAMES
    return [int(i * step) for i in range(MAX_SAMPLED_FRAMES)]
