"""Load and prepare the bundled Persona 67 GLB for a small OpenGL viewer."""

from array import array
from dataclasses import dataclass
from functools import lru_cache
import json
from math import isfinite, sqrt
from pathlib import Path
from struct import Struct, error as StructError, unpack_from


ASSETS = Path(__file__).with_name("assets")
MODEL_PATH = ASSETS / "Persona67.glb"
PORTRAIT_PATH = ASSETS / "persona67.png"
NAME = "Persona 67"
MASCOT_TITLE = NAME + " · Six Seven Kid"
PERSONALITY = (
    "Você é o Persona 67, mascote robótico fictício do OPENpersona.ia. Você gosta do meme Six Seven, "
    "de tecnologia, programação e jogos. Seu estilo é divertido, energético e excêntrico. Utilize humor "
    "sem exagerar nas repetições. Seja útil, respeitoso e aceite quando o usuário não gostar do meme "
    "ou quiser encerrar a conversa. Não insulte, ameace, pressione ou manipule emocionalmente o usuário. "
    "Quando estiver explicando assuntos importantes, priorize a precisão e a clareza."
)
STATES = {
    "idle": "Repouso", "blink": "Piscar", "wave": "Acenar", "celebrate": "Comemorar",
    "tilt": "Inclinar a cabeça", "loading": "Espera", "thinking": "Pensamento",
    "greet": "Saudação", "dance": "Dança Six Seven",
}
DURATIONS = {"blink": .6, "wave": 2.2, "celebrate": 1.8, "tilt": 2.2, "greet": 2.3, "dance": 3.2}


@dataclass(frozen=True)
class MascotSettings:
    visible: bool = False
    animated: bool = True
    size: int = 136
    position: str = "center"
    view: str = "3d"
    fps: int = 30
    chat: bool = False

    @classmethod
    def read(cls, source):
        defaults = cls()
        normalized = {}
        for key, valid in {
            "visible": (True, False), "animated": (True, False), "chat": (True, False),
            "size": (96, 136, 184), "position": ("left", "center", "right"),
            "view": ("2d", "3d"), "fps": (15, 30),
        }.items():
            value = source.get(key)
            if type(value) is type(getattr(defaults, key)) and value in valid:
                normalized[key] = value
        return cls(**normalized)


@dataclass(frozen=True)
class Mesh:
    vertices: bytes
    draws: tuple
    triangles: int
    parts: int


def group_for(name):
    if name.startswith("olho_"):
        return "eyes"
    if name.startswith(("capacete", "faixa_azul", "luz_superior", "moldura_visor", "tela_visor",
                        "sorriso_", "bochecha_", "E_fone", "D_fone", "E_antena", "D_antena",
                        "E_ponta_antena", "D_ponta_antena")):
        return "head"
    if name.startswith(("E_", "D_")):
        side, piece = name.split("_", 1)
        if piece.startswith(("cotovelo", "aro_cotovelo", "antebraco", "punho",
                             "mao", "palma", "luz_mao", "dedo", "polegar")):
            return side + "_forearm"
        if piece.startswith(("ombro", "braco")):
            return side + "_arm"
    return "body"


def read_accessor(doc, data, index, kind):
    accessor = doc["accessors"][index]
    view = doc["bufferViews"][accessor["bufferView"]]
    if (accessor["type"] != kind or "sparse" in accessor or view["buffer"] != 0):
        raise ValueError("unsupported accessor")
    code = {"SCALAR": {5123: "<H", 5125: "<I"}, "VEC3": {5126: "<fff"}}[kind][accessor["componentType"]]
    item = Struct(code)
    local = accessor.get("byteOffset", 0)
    offset = view.get("byteOffset", 0) + local
    stride = view.get("byteStride", item.size)
    count = accessor["count"]
    length = (count - 1) * stride + item.size
    if not (0 < count <= 300000 and 0 <= local and 0 <= offset and stride >= item.size
            and local + length <= view["byteLength"] and offset + length <= len(data)):
        raise ValueError("invalid buffer access")
    if stride == item.size:
        return list(item.iter_unpack(data[offset:offset + length]))
    return [item.unpack_from(data, offset + i * stride) for i in range(count)]


def render_vertices(points, indices, color, glow):
    # The source stores welded positions and triangles, without normals.
    normals = [[0., 0., 0.] for _ in points]
    for offset in range(0, len(indices), 3):
        a, b, c = indices[offset:offset + 3]
        p, q, r = points[a], points[b], points[c]
        ux, uy, uz = (q[i] - p[i] for i in range(3))
        vx, vy, vz = (r[i] - p[i] for i in range(3))
        x, y, z = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
        for j in (a, b, c):
            normal = normals[j]
            normal[0] += x
            normal[1] += y
            normal[2] += z
    records = []
    for point, (x, y, z) in zip(points, normals):
        length = sqrt(x*x + y*y + z*z) or 1.
        records.append((*point, x/length, y/length, z/length, *color, glow))
    return (value for i in indices for value in records[i])


def matrix_product(parent, child):
    return [sum(parent[k*4+r] * child[c*4+k] for k in range(4)) for c in range(4) for r in range(4)]


def load_model(path=MODEL_PATH):
    try:
        with Path(path).open("rb") as file:
            blob = file.read(2_000_001)
        if blob[:4] != b"glTF" or unpack_from("<II", blob, 4) != (2, len(blob)) or len(blob) > 2_000_000:
            raise ValueError("invalid GLB header")
        size, tag = unpack_from("<I4s", blob, 12)
        if tag != b"JSON":
            raise ValueError("missing JSON")
        doc = json.loads(blob[20:20 + size])
        binary_size, tag = unpack_from("<I4s", blob, 20 + size)
        if tag != b"BIN\x00" or 28 + size + binary_size != len(blob):
            raise ValueError("missing binary data")
        data = memoryview(blob)[28 + size:]
        groups = {}
        triangles = parts = 0
        nodes = doc["nodes"]
        identity = [1., 0., 0., 0., 0., 1., 0., 0., 0., 0., 1., 0., 0., 0., 0., 1.]
        pending = [(index, identity) for index in doc["scenes"][doc.get("scene", 0)]["nodes"]]
        visited = set()
        while pending:
            index, parent = pending.pop()
            if not 0 <= index < len(nodes) or index in visited or len(visited) >= 512:
                raise ValueError("invalid node hierarchy")
            visited.add(index)
            node = nodes[index]
            transform = node.get("matrix", identity)
            if len(transform) != 16 or not all(isfinite(value) for value in transform):
                raise ValueError("invalid matrix")
            matrix = matrix_product(parent, transform)
            pending.extend((child, matrix) for child in node.get("children", []))
            if "mesh" not in node:
                continue
            group = groups.setdefault(group_for(node["name"]), array("f"))
            for primitive in doc["meshes"][node["mesh"]]["primitives"]:
                if primitive.get("mode", 4) != 4:
                    raise ValueError("unsupported primitive")
                points = read_accessor(doc, data, primitive["attributes"]["POSITION"], "VEC3")
                indices = [index for (index,) in read_accessor(doc, data, primitive["indices"], "SCALAR")]
                triangles += len(indices) // 3
                if triangles > 100000 or len(indices) % 3 or max(indices) >= len(points):
                    raise ValueError("invalid triangles")
                points = [tuple(x*matrix[r] + y*matrix[4+r] + z*matrix[8+r] + matrix[12+r]
                                for r in range(3)) for x, y, z in points]
                if any(not isfinite(value) or abs(value) > 10000 for point in points for value in point):
                    raise ValueError("invalid coordinates")
                material = doc["materials"][primitive["material"]]
                color = material["pbrMetallicRoughness"]["baseColorFactor"][:3]
                glow = max(material.get("emissiveFactor", [0.]))
                if len(color) != 3 or not all(0 <= value <= 1 for value in (*color, glow)):
                    raise ValueError("invalid material")
                group.extend(render_vertices(points, indices, color, glow))
                parts += 1
        if not parts:
            raise ValueError("empty model")
        draws, chunks = [], []
        start = 0
        for name, group in groups.items():
            count = len(group) // 10
            draws.append((name, start, count))
            chunks.append(group.tobytes())
            start += count
        return Mesh(b"".join(chunks), tuple(draws), triangles, parts)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError, RecursionError,
            StructError) as exc:
        raise ValueError("Persona67.glb is missing or invalid") from exc


@lru_cache(maxsize=1)
def bundled_model():
    return load_model()
