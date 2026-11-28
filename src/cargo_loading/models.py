"""Problemin veri modeli.

Birimler: uzunluk -> cm, ağırlık -> kg.

Araç koordinat sistemi (önemli, tüm proje bu varsayıma dayanır):
  x ekseni: aracın uzunluğu. x=0 kabin tarafı (ön duvar), x=uzunluk arka kapı.
  y ekseni: genişlik (soldan sağa).
  z ekseni: yükseklik (zeminden tavana).
Teslimat sırası (stop) küçük olan kargo ÖNCE inecek, bu yüzden kapıya
yakın (büyük x) olmalıdır. Bu, LIFO mantığının karşılığıdır.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path


class CargoKind(StrEnum):
    BOX = "box"  # sert kutu / koli
    SOFT = "soft"  # poşet, torba: ezilebilir, hiçbir şeyin altına konmaz


@dataclass
class Cargo:
    id: str
    length: float  # cm
    width: float  # cm
    height: float  # cm
    weight: float  # kg
    stop: int  # kaçıncı durakta inecek (1 = ilk durak)
    fragile: bool = False
    max_load_on_top: float = 1e9  # üstüne konabilecek en fazla ağırlık (kg)
    can_rotate: bool = True  # yatay düzlemde 90 derece döndürülebilir mi
    kind: CargoKind = CargoKind.BOX

    @property
    def volume(self) -> float:
        """Hacim, m3 cinsinden."""
        return self.length * self.width * self.height / 1_000_000


@dataclass
class Vehicle:
    id: str
    name: str
    length: float  # iç ölçü, cm
    width: float
    height: float
    max_payload: float  # taşıyabileceği en fazla yük, kg
    cost: float  # sefer maliyeti (birim: TL, örnek değer)
    # Bu tipten kaç araç var; None = sınırsız. Varsayılan değer eski JSON dosyalarının
    # (bu alan yokken kaydedilmiş) aynen okunabilmesi için None'dır.
    available: int | None = None

    @property
    def volume(self) -> float:
        return self.length * self.width * self.height / 1_000_000


@dataclass
class Instance:
    """Bir problem örneği: kargolar + kullanılabilecek araçlar."""

    name: str
    num_stops: int
    cargos: list[Cargo] = field(default_factory=list)
    vehicles: list[Vehicle] = field(default_factory=list)

    def total_weight(self) -> float:
        return sum(c.weight for c in self.cargos)

    def total_volume(self) -> float:
        return sum(c.volume for c in self.cargos)

    def cargo_by_id(self) -> dict[str, Cargo]:
        return {c.id: c for c in self.cargos}

    def vehicle_by_id(self) -> dict[str, Vehicle]:
        return {v.id: v for v in self.vehicles}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Instance:
        # "kind" eksikse kutu kabul edilir (eski/elle yazılmış dosyalarla uyum için).
        cargos = [Cargo(**{**c, "kind": CargoKind(c.get("kind", "box"))}) for c in data["cargos"]]
        vehicles = [Vehicle(**v) for v in data["vehicles"]]
        return cls(data["name"], data["num_stops"], cargos, vehicles)

    def to_json(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    @classmethod
    def from_json(cls, path: str | Path) -> Instance:
        """Read an instance without validation (see `schemas.load_instance` for a checked load)."""
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
