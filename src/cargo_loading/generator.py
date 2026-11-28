"""Sentetik problem örneği üretici.

Aynı seed her zaman aynı veriyi üretir (tekrarlanabilirlik).
Boyut/ağırlık aralıkları gerçekçi görünsün diye seçilmiş VARSAYIMLARDIR;
gerçek veri geldiğinde buradaki sayılar güncellenebilir.
"""

from __future__ import annotations

import random
from dataclasses import replace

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
