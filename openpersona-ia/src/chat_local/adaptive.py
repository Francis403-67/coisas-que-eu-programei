"""Memory estimates and token limits shared by the chat and Adaptive dialog."""

from dataclasses import dataclass, field

GIB = 1024**3
MODES = ("auto", "economy", "balanced", "performance")
PRESETS = {"economy": (2048, 192), "balanced": (4096, 512), "performance": (16384, 1536)}
CONTEXTS = (512, 1024, 2048, 4096, 8192, 16384)


@dataclass(frozen=True)
class AdaptivePreferences:
    enabled: bool = False
    mode: str = "auto"
    context: int = 0
    reply: int = 0

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict):
            raise ValueError("Invalid Adaptive preferences")
        enabled, mode = value.get("enabled", False), value.get("mode", "auto")
        context, reply = value.get("context", 0), value.get("reply", 0)
        if (type(enabled) is not bool or mode not in MODES
                or type(context) is not int or not (context == 0 or 512 <= context <= 16384)
                or type(reply) is not int or not (reply == 0 or 32 <= reply <= 4096)):
            raise ValueError("Invalid Adaptive preferences")
        return cls(enabled, mode, context, reply)


@dataclass(frozen=True)
class GraphicsAdapter:
    name: str
    total: int | None = None
    used: int | None = None

    @property
    def available(self):
        if self.total is None or self.used is None:
            return None
        return max(0, self.total - self.used)


@dataclass(frozen=True)
class Hardware:
    os_name: str = ""
    cpu: str = ""
    cores: int | None = None
    threads: int | None = None
    ram_total: int | None = None
    ram_available: int | None = None
    gpus: tuple[GraphicsAdapter, ...] = ()


@dataclass(frozen=True)
class ModelInfo:
    context: int | None = None
    completion: bool | None = None


@dataclass(frozen=True)
class Snapshot:
    hardware: Hardware = field(default_factory=Hardware)
    sizes: dict[str, int | None] = field(default_factory=dict)
    models: dict[str, ModelInfo] = field(default_factory=dict)


@dataclass(frozen=True)
class Recommendation:
    mode: str
    context: int
    reply: int
    low_memory: bool


def memory_budget(hardware: Hardware):
    available = hardware.ram_available
    if available is None:
        return None
    reserve = max(GIB, int((hardware.ram_total or available) * 0.12))
    if available <= reserve:
        return 0
    return available - reserve + video_budget(hardware)


def video_budget(hardware: Hardware):
    # Use only the best measured adapter. Never add shared GPU memory to RAM.
    free = max((gpu.available or 0 for gpu in hardware.gpus), default=0)
    return int(free * 0.8)


def estimated_bytes(size, context):
    # Quantization, architecture, KV cache and backend can change actual allocation.
    return int(size * 1.2) + GIB // 2 + context * (512 * 1024)


def model_candidates(snapshot: Snapshot, current=""):
    budget = memory_budget(snapshot.hardware)
    video = video_budget(snapshot.hardware)
    cores = snapshot.hardware.cores or snapshot.hardware.threads
    eligible = [
        (name, size) for name, size in snapshot.sizes.items()
        if snapshot.models.get(name, ModelInfo()).completion is not False
    ]

    def rank(item):
        name, size = item
        if size is None:
            return (3, name != current, name.casefold())
        if budget is not None and estimated_bytes(size, 2048) <= budget:
            tier = 0 if estimated_bytes(size, 2048) <= video else 1
            if tier == 1 and cores is not None and cores <= 4:
                return (tier, size, name.casefold())
            return (tier, -size, name.casefold())
        return (2, size, name.casefold())

    return [name for name, _ in sorted(eligible, key=rank)]


def recommend(preferences: AdaptivePreferences, snapshot: Snapshot, model: str) -> Recommendation:
    budget = memory_budget(snapshot.hardware)
    size = snapshot.sizes.get(model)
    metadata = snapshot.models.get(model, ModelInfo())
    if budget is None or size is None:
        ceiling, low_memory = (512 if budget == 0 else 1024), budget == 0
    else:
        fitting = [value for value in CONTEXTS if estimated_bytes(size, value) <= budget]
        ceiling = max(fitting, default=512)
        low_memory = not fitting
        cores = snapshot.hardware.cores or snapshot.hardware.threads
        if preferences.mode == "auto" and cores is not None and cores <= 4:
            video = video_budget(snapshot.hardware)
            in_video = [value for value in fitting if estimated_bytes(size, value) <= video]
            ceiling = min(ceiling, max(in_video, default=4096))
    if metadata.context is not None:
        ceiling = min(ceiling, metadata.context)
    mode = preferences.mode
    if mode == "auto":
        mode = "performance" if ceiling >= 8192 else "balanced" if ceiling >= 4096 else "economy"

    default_context, default_reply = PRESETS[mode]
    context = min(preferences.context or default_context, ceiling)
    # Leave space for input and templates even when the user requests a long answer.
    reply = min(preferences.reply or default_reply, max(1, context // 4))
    return Recommendation(mode, context, reply, low_memory)


def resolve_limits(preferences, snapshot, model, light_mode, profile):
    light_enabled, context, reply = light_mode
    if not preferences.enabled or snapshot.models.get(model, ModelInfo()).completion is False:
        return tuple(profile) if profile else (context, reply) if light_enabled else None
    chosen = recommend(preferences, snapshot, model)
    context, reply = chosen.context, chosen.reply
    if light_enabled:
        context, reply = min(context, light_mode[1]), min(reply, light_mode[2])
    if profile:
        context, reply = min(context, profile[0]), min(reply, profile[1])
    return context, min(reply, max(1, context // 4))
