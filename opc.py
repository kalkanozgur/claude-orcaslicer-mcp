"""Reader for OrcaSlicer's compiled system-preset cache (<vendor>.opc).

OrcaSlicer 2.5+ ships system profiles only as one binary cache per vendor
under <data_dir>/system/. Layout (src/libslic3r/PresetCacheFormat.cpp,
CACHE_VERSION 2): a 20-byte header (magic "ZCRO", version, body size, CRC32)
then a cereal binary body — stamps, an option dictionary, the vendor
profiles, and three preset lists (process, filament, machine). Each preset is
stored in source form: its own diff plus `inherits`/`includes` names.

Values are returned as the text OrcaSlicer's JSON presets carry (scalars as
strings, vectors as lists of strings) so they merge with user JSON presets.
"""
from __future__ import annotations

import json
import math
import struct
import zlib
from functools import lru_cache
from pathlib import Path

MAGIC = 0x4F52435A  # bytes "ZCRO" on disk
CACHE_VERSION = 2
KINDS = ("process", "filament", "machine")  # order the cache writes them in

# ConfigOptionType (src/libslic3r/Config.hpp)
VEC = 0x4000
FLOAT, INT, STRING, PERCENT, FLOAT_OR_PERCENT, POINT, POINT3, BOOL, ENUM = 1, 2, 3, 4, 5, 6, 7, 8, 9
POINTS_GROUPS, INTS_GROUPS = 10 | VEC, 11 | VEC
INT_NIL = 2**31 - 1  # ConfigOptionIntsNullable::nil_value()
BOOL_NIL = 255       # ConfigOptionBoolsNullable::nil_value()


class OpcError(ValueError):
    pass


def _g(v: float) -> str:
    """C++ `ostream << double` (6 significant digits), nil as 'nil'."""
    return "nil" if math.isnan(v) else f"{v:g}"


class _Reader:
    def __init__(self, buf: bytes):
        self.b, self.p = buf, 0

    def take(self, fmt: str):
        v = struct.unpack_from("<" + fmt, self.b, self.p)
        self.p += struct.calcsize("<" + fmt)
        return v[0] if len(v) == 1 else v

    def str(self) -> str:
        n = self.take("Q")
        if n > len(self.b) - self.p:
            raise OpcError("string length past end of file")
        s = self.b[self.p:self.p + n].decode("utf-8")
        self.p += n
        return s

    def strs(self) -> list[str]:
        return [self.str() for _ in range(self.take("Q"))]

    def vec(self, one) -> list:
        return [one() for _ in range(self.take("Q"))]


def _value(r: _Reader, t: int, enums: list[str]):
    """One option value as Orca's JSON text: str for scalars, list for vectors."""
    if t in (ENUM, ENUM | VEC):
        names = []
        for _ in range(r.take("I")):
            i = r.take("H")
            if i >= len(enums):
                raise OpcError("enum index past the end of the dictionary")
            if i == 0:  # a value the writer could not name follows verbatim
                raw = r.take("i")
                names.append("nil" if raw == INT_NIL else str(raw))
            else:
                names.append(enums[i])
        return names[0] if t == ENUM else names
    base, is_vec = t & ~VEC, bool(t & VEC)

    def one():
        if base in (FLOAT, PERCENT):
            v = _g(r.take("d"))
            return v + "%" if base == PERCENT and v != "nil" else v
        if base == INT:
            v = r.take("i")
            return "nil" if v == INT_NIL and is_vec else str(v)
        if base == STRING:
            return r.str()
        if base == FLOAT_OR_PERCENT:
            v, pct = r.take("d?")
            return _g(v) + ("%" if pct else "")
        if base == POINT:
            x, y = r.take("dd")
            return f"{_g(x)}x{_g(y)}" if is_vec else f"{_g(x)},{_g(y)}"
        if base == POINT3:
            return ",".join(_g(c) for c in r.take("ddd"))
        if base == BOOL:
            v = r.take("B")
            return "nil" if v == BOOL_NIL and is_vec else str(int(bool(v)))
        raise OpcError(f"unknown option type {t}")

    if t == POINTS_GROUPS:
        return [",".join(f"{_g(x)}x{_g(y)}" for x, y in r.vec(lambda: r.take("dd")))
                for _ in range(r.take("Q"))]
    if t == INTS_GROUPS:
        return [",".join(str(v) for v in r.vec(lambda: r.take("i")))
                for _ in range(r.take("Q"))]
    return r.vec(one) if is_vec else one()


def _skip_vendors(r: _Reader) -> None:
    """VendorMap: map<string, VendorProfile> — read and dropped."""
    for _ in range(r.take("Q")):
        r.str()                                    # map key
        for _ in range(5):                         # name, id, config_version, urls
            r.str()
        for _ in range(r.take("Q")):               # PrinterModel
            r.str(), r.str(), r.str()              # id, name, model_id
            r.take("B")                            # technology (u8 enum)
            r.str()                                # family
            r.strs()                               # variants (name only)
            r.strs(), r.strs()                     # default_materials, not_support_bed_types
            for _ in range(9):                     # bed_model .. hotend_model
                r.str()
        r.strs(), r.strs()                         # default_filaments, default_sla_materials


def _decode(buf: bytes) -> dict[str, dict[str, dict]]:
    if len(buf) < 20:
        raise OpcError("file shorter than its header")
    magic, _ver, size, crc = struct.unpack_from("<IIQI", buf)
    body = buf[20:]
    if magic != MAGIC or size != len(body):
        raise OpcError("not an OrcaSlicer preset cache (bad magic or size)")
    if zlib.crc32(body) != crc:
        raise OpcError("CRC mismatch")
    r = _Reader(body)
    if r.take("I") != CACHE_VERSION:
        raise OpcError("unsupported preset cache version")
    r.str(), r.str()                               # vendor name, vendor version
    keys = r.strs()
    types = list(r.vec(lambda: r.take("H")))
    enums = r.strs()
    if len(keys) != len(types):
        raise OpcError("dictionary key and type tables differ in length")
    _skip_vendors(r)
    out: dict[str, dict[str, dict]] = {}
    for kind in KINDS:
        presets = out.setdefault(kind, {})
        for _ in range(r.take("I")):
            name, _sub_path = r.str(), r.str()
            d: dict = {}
            for _ in range(r.take("I")):
                k = r.take("H")
                if k >= len(keys):
                    raise OpcError("option index past the end of the dictionary")
                d[keys[k]] = _value(r, types[k], enums)
            inherits, includes = r.str(), r.strs()
            description, instantiation, setting_id, filament_id = (
                r.str(), r.str(), r.str(), r.str())
            r.strs()                               # renamed_from
            d.update(name=name, inherits=inherits, instantiation=instantiation)
            if includes:
                d["include"] = includes
            for key, val in (("description", description),
                             ("setting_id", setting_id),
                             ("filament_id", filament_id)):
                if val:
                    d[key] = val
            presets[name] = d
    return out


@lru_cache(maxsize=32)
def _load_cached(path: str, mtime_ns: int, size: int) -> dict:
    return _decode(Path(path).read_bytes())


def load(path: Path) -> dict[str, dict[str, dict]]:
    """{kind: {preset name: source-form dict}} for one .opc file."""
    st = path.stat()
    return _load_cached(str(path), st.st_mtime_ns, st.st_size)


class OpcPreset:
    """Stands in for a preset's JSON file in server._preset_index: same
    `.parts` (so `"system" in p.parts` holds) and `.read_text()`."""

    def __init__(self, opc_path: Path, data: dict):
        self.path, self.parts, self._data = opc_path, opc_path.parts, data

    def read_text(self, *_, **__) -> str:
        return json.dumps(self._data)

    def __str__(self) -> str:
        return f"{self.path}::{self._data['name']}"


def index(system_dir: Path, kind: str) -> dict[str, OpcPreset]:
    """name -> OpcPreset for every <vendor>.opc in system_dir. A cache that
    cannot be read is skipped, as OrcaSlicer itself would reject it."""
    idx: dict[str, OpcPreset] = {}
    for f in sorted(system_dir.glob("*.opc")):
        try:
            presets = load(f).get(kind, {})
        except (OpcError, struct.error, UnicodeDecodeError, OSError):
            continue
        for name, d in presets.items():
            idx[name] = OpcPreset(f, d)
    return idx
