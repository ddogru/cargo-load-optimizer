"""Sentetik problem örneği üretici.

Aynı seed her zaman aynı veriyi üretir (tekrarlanabilirlik).
Boyut/ağırlık aralıkları gerçekçi görünsün diye seçilmiş VARSAYIMLARDIR;
gerçek veri geldiğinde buradaki sayılar güncellenebilir.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace

from .models import Cargo, CargoKind, Instance, Vehicle

# (ad, seçilme olasılığı, (boy aralığı), (en), (yükseklik), (kg))
SIZE_CLASSES = [
    ("small", 0.55, (20, 40), (15, 30), (10, 25), (0.5, 5)),
    ("medium", 0.35, (40, 70), (30, 50), (25, 45), (5, 20)),
    ("large", 0.10, (70, 120), (50, 80), (40, 70), (20, 60)),
]

# Örnek filo (değerler yaklaşık/örnektir)
DEFAULT_FLEET = [
    Vehicle("V1", "Panelvan", 300, 170, 170, 1000, 1500),
    Vehicle("V2", "Kamyonet", 420, 200, 200, 2000, 2400),
    Vehicle("V3", "Kamyon", 600, 240, 240, 5000, 4200),
]


def generate_instance(
    n_cargos: int = 30,
    n_stops: int = 5,
    fragile_ratio: float = 0.15,
    soft_ratio: float = 0.10,
    seed: int = 42,
    name: str | None = None,
) -> Instance:
    rng = random.Random(seed)
    weights = [s[1] for s in SIZE_CLASSES]
    cargos: list[Cargo] = []

    for i in range(n_cargos):
        _, _, lr, wr, hr, kr = rng.choices(SIZE_CLASSES, weights=weights)[0]
        length = round(rng.uniform(*lr))
        width = round(rng.uniform(*wr))
        height = round(rng.uniform(*hr))
        weight = round(rng.uniform(*kr), 1)

        is_soft = rng.random() < soft_ratio
        is_fragile = (not is_soft) and rng.random() < fragile_ratio

        if is_soft:
            kind, max_top = CargoKind.SOFT, 0.0  # üstüne bir şey konmaz
        elif is_fragile:
            kind, max_top = CargoKind.BOX, round(rng.uniform(0, 5), 1)
        else:
            kind, max_top = CargoKind.BOX, round(weight * rng.uniform(1.5, 4), 1)

        cargos.append(
            Cargo(
                id=f"C{i + 1:03d}",
                length=length,
                width=width,
                height=height,
                weight=weight,
                stop=rng.randint(1, n_stops),
                fragile=is_fragile,
                max_load_on_top=max_top,
                can_rotate=rng.random() > 0.2,  # %20'si döndürülemez
                kind=kind,
            )
        )

    return Instance(
        name=name or f"synthetic_n{n_cargos}_s{n_stops}_seed{seed}",
        num_stops=n_stops,
        cargos=cargos,
        # Kopya: bir örnekteki aracı değiştirmek DEFAULT_FLEET'i ve diğer örnekleri etkilemesin.
        vehicles=[replace(v) for v in DEFAULT_FLEET],
    )


# --------------------------------------------------------------------------------------
# Difficulty levels (Phase 6)
#
# `generate_instance` above is kept unchanged so every earlier seed reproduces the same
# data. The level generator below is a separate, documented function that also fixes the
# small quirks of the original one (exact fragile share, every stop gets a parcel) and
# offers a second, area-based model for the load a parcel can carry.
# --------------------------------------------------------------------------------------

LOAD_MODELS = ("weight", "area")


@dataclass(frozen=True)
class LevelSpec:
    """How a difficulty level is generated.

    Parcels are drawn one by one until their total volume reaches `volume_ratio` × the
    volume of the reference vehicle (`ref_vehicle`), but never fewer than `n_min` nor more
    than `n_max` parcels. The "hard" level therefore fills ~90 % of a light truck's volume
    – more than any of our heuristics can pack into one, so it also tests fleet selection.
    """

    n_min: int
    n_max: int
    n_stops: int
    fragile_ratio: float
    soft_ratio: float
    volume_ratio: float
    ref_vehicle: str


LEVELS: dict[str, LevelSpec] = {
    "easy": LevelSpec(30, 60, 3, 0.05, 0.05, 0.35, "V1"),
    "medium": LevelSpec(80, 150, 5, 0.15, 0.10, 0.50, "V2"),
    "hard": LevelSpec(150, 300, 8, 0.25, 0.15, 0.92, "V2"),
}


def _max_load_on_top(
    rng: random.Random, weight: float, base_cm2: float, fragile: bool, model: str
) -> float:
    """Load a parcel may carry on top, in kg (soft parcels are handled by the caller).

    * "weight" (the original rule): robust boxes carry 1.5–4 × their own weight,
      fragile ones 0–5 kg. Light boxes can then carry very little, which keeps stacks low.
    * "area": robust boxes carry 0.01–0.03 kg per cm² of base (a 40×30 cm box: 12–36 kg),
      fragile ones up to 0.003 kg/cm². Box compression strength grows with box size
      rather than with content weight, so this is the more physical ASSUMPTION; the
      numbers are illustrative, not measured.
    """
    if model == "weight":
        return round(rng.uniform(0, 5), 1) if fragile else round(weight * rng.uniform(1.5, 4), 1)
    if fragile:
        return round(base_cm2 * rng.uniform(0, 0.003), 1)
    return round(base_cm2 * rng.uniform(0.01, 0.03), 1)


def generate_level(
    level: str, seed: int = 0, *, load_model: str = "weight", **overrides: float
) -> Instance:
    """Seeded instance of a difficulty level: "easy", "medium" or "hard".

    `overrides` replace fields of the level's `LevelSpec` (e.g. `soft_ratio=0.3`); used by
    the sensitivity experiments. The random stream depends only on level, seed and load
    model, so two variants of the same seed differ only where the override matters.
    """
    if level not in LEVELS:
        raise ValueError(f"unknown level {level!r}; choose from {sorted(LEVELS)}")
    if load_model not in LOAD_MODELS:
        raise ValueError(f"unknown load_model {load_model!r}; choose from {LOAD_MODELS}")
    spec = replace(LEVELS[level], **overrides) if overrides else LEVELS[level]
    rng = random.Random(f"{level}-{seed}-{load_model}")
    ref = next(v for v in DEFAULT_FLEET if v.id == spec.ref_vehicle)
    target = spec.volume_ratio * ref.volume
    weights = [s[1] for s in SIZE_CLASSES]
    # P(fragile | rigid) so that the overall fragile share equals fragile_ratio
    p_fragile = spec.fragile_ratio / (1 - spec.soft_ratio)

    cargos: list[Cargo] = []
    volume = 0.0
    while len(cargos) < spec.n_max and (volume < target or len(cargos) < spec.n_min):
        i = len(cargos)
        _, _, lr, wr, hr, kr = rng.choices(SIZE_CLASSES, weights=weights)[0]
        length, width, height = (round(rng.uniform(*r)) for r in (lr, wr, hr))
        weight = round(rng.uniform(*kr), 1)
        soft = rng.random() < spec.soft_ratio
        fragile = not soft and rng.random() < p_fragile
        max_top = (
            0.0 if soft else _max_load_on_top(rng, weight, length * width, fragile, load_model)
        )
        # The first n_stops parcels cover every stop once; the rest are uniform.
        stop = i + 1 if i < spec.n_stops else rng.randint(1, spec.n_stops)
        c = Cargo(
            id=f"C{i + 1:03d}",
            length=length,
            width=width,
            height=height,
            weight=weight,
            stop=stop,
            fragile=fragile,
            max_load_on_top=max_top,
            can_rotate=rng.random() > 0.2,
            kind=CargoKind.SOFT if soft else CargoKind.BOX,
        )
        cargos.append(c)
        volume += c.volume

    suffix = "" if load_model == "weight" else f"_{load_model}"
    suffix += "".join(f"_{k}{v}" for k, v in sorted(overrides.items()))
    return Instance(
        name=f"{level}_seed{seed}{suffix}",
        num_stops=spec.n_stops,
        cargos=cargos,
        vehicles=[replace(v) for v in DEFAULT_FLEET],
    )
