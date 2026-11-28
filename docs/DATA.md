# Data

All instances are either generated synthetically from a seed (reproducible, no real
operator data) or loaded from a published benchmark. Nothing in this repository is real
customer or fleet data.

## 1. Synthetic generator

`cargo_loading.generator.generate_instance(n_cargos, n_stops, fragile_ratio, soft_ratio, seed)`
– the original generator (unchanged since the first draft, so every earlier seed gives
the same data).

| size class | share | length (cm) | width (cm) | height (cm) | weight (kg) |
|---|---|---|---|---|---|
| small | 55 % | 20–40 | 15–30 | 10–25 | 0.5–5 |
| medium | 35 % | 40–70 | 30–50 | 25–45 | 5–20 |
| large | 10 % | 70–120 | 50–80 | 40–70 | 20–60 |

Example fleet (**approximate values, not real data**; the vehicle names in the data and
plots are Turkish: Panelvan = panel van, Kamyonet = light truck, Kamyon = truck): panel van 300×170×170 cm, 1 000 kg,
1 500 TL; light truck 420×200×200 cm, 2 000 kg, 2 400 TL; truck 600×240×240 cm, 5 000 kg,
4 200 TL. 20 % of the parcels may not rotate.

Known quirks of the original generator (kept for reproducibility, fixed in the level
generator below): the effective fragile share is `fragile_ratio × (1 − soft_ratio)`, and
a stop can end up without parcels.

## 2. Difficulty levels

`cargo_loading.generator.generate_level(level, seed, load_model="weight")`;
`python run_demo.py --level hard --seed 1`. Example files: [`data/instances/`](../data/instances/).

Parcels are drawn until their total volume reaches a share of a reference vehicle's
volume, within a parcel-count range. Every stop gets at least one parcel; fragile and
soft shares are exact in expectation.

| level | parcels | stops | fragile | soft | target volume |
|---|---|---|---|---|---|
| easy | 30–60 | 3 | 5 % | 5 % | 35 % of a panel van |
| medium | 80–150 | 5 | 15 % | 10 % | 50 % of a light truck |
| hard | 150–300 | 8 | 25 % | 15 % | **92 % of a light truck** |

Measured over seeds 0–9 (load model "weight"):

| level | parcels (min–max, mean) | volume ÷ reference vehicle | fragile share | soft share |
|---|---|---|---|---|
| easy | 34–60, 50 | 0.32–0.38 | 7.3 % | 6.0 % |
| medium | 98–150, 129 | 0.48–0.51 | 16.6 % | 9.1 % |
| hard | 177–244, 220 | 0.92–0.94 | 25.2 % | 15.1 % |

(Easy instances that hit the 60-parcel cap stay slightly below their volume target.)

### Load models (`max_load_on_top`)

- **weight** (default, the original rule): a robust box carries 1.5–4 × its own weight,
  a fragile one 0–5 kg. A 2 kg box can then carry only 3–8 kg.
- **area**: a robust box carries 0.01–0.03 kg per cm² of base (a 40×30 cm box: 12–36 kg),
  a fragile one up to 0.003 kg/cm². Box strength grows with the box, not with its
  content, so this is the more physical **assumption** – the numbers are illustrative.

### What limits packing density? (measured)

Hard level, seed 0, area load model, Extreme Points into one light truck, relaxing one
constraint family at a time (volume utilisation of the truck):

| setting | utilisation |
|---|---|
| as generated | 35.5 % |
| no load-on-top limits | 44.3 % |
| … and soft parcels treated as rigid boxes | 62.1 % |
| … and a single stop (no LIFO) | 69.3 % |
| … and support ratio 0.5 instead of 0.8 | 73.0 % |

The 15 % soft parcels cost the most capacity: nothing can go on them, so the space above
each bag is lost. Load limits come second, the delivery order third. Each level
solved by the full solver with fleet selection (seeds 0–2, Extreme Points):

| level, load model | mean trip cost (TL) | vehicles per seed | volume util. |
|---|---|---|---|
| easy, weight | 1 800 | 1, 1, 1 | 29.5 % |
| easy, area | 1 500 | 1, 1, 1 | 35.4 % |
| medium, weight | 4 000 | 2, 2, 1 | 29.9 % |
| medium, area | 3 900 | 2, 2, 2 | 33.5 % |
| hard, weight | 7 600 | 3, 3, 2 | 27.4 % |
| hard, area | 7 100 | 2, 3, 2 | 29.0 % |

All 18 plans valid and complete. The systematic sensitivity study is
[RESULTS E3](RESULTS.md#e3--sensitivity-extreme-points-medium-level-5-seeds).

## 3. Literature benchmark: Bischoff & Ratcliff (1995)

`cargo_loading.benchmarks`; download and evaluate with
`python scripts/download_benchmarks.py --evaluate 10`. Details, licence and the full
mapping are in [`data/benchmarks/README.md`](../data/benchmarks/README.md).

- Source: OR-Library files thpack1–7 (BR1–BR7, 100 problems each, MIT licence per
  OR-Library). The raw files are downloaded on demand and **not** committed.
- One container (587×233×220 cm), 3–20 box types; the task is to maximise the loaded
  volume of one container (the boxes total 98–100 % of its volume, so not all fit).
- Mapping to our model: one stop, no weights, no load limits; the box keeps the height
  the file lists as allowed-vertical, and may only turn about the vertical axis. The
  original allows up to six orientations and has no 80 % support rule, so our version
  is **stricter** – results are comparable to published numbers only in spirit.

Measured (first 10 problems per file, Extreme Points, all plans valid):

| set | mean util. | min | max | mean time (s) |
|---|---|---|---|---|
| BR1 | 79.5 % | 64.5 % | 87.4 % | 0.07 |
| BR2 | 80.3 % | 73.0 % | 84.1 % | 0.07 |
| BR3 | 79.7 % | 76.2 % | 88.2 % | 0.08 |
| BR4 | 77.6 % | 71.4 % | 83.3 % | 0.08 |
| BR5 | 77.9 % | 72.0 % | 86.0 % | 0.08 |
| BR6 | 75.9 % | 72.1 % | 81.5 % | 0.09 |
| BR7 | 72.8 % | 65.7 % | 76.9 % | 0.09 |

Utilisation falls as the box assortment gets more heterogeneous (3 types in BR1, 20 in
BR7) – the expected pattern for constructive heuristics. Without weights, soft parcels
and delivery stops, the same packing core reaches 73–80 % of one full container here.
This is consistent with the ablation in §2 (one light truck: 35.5 % with all side
constraints, 73 % with them relaxed). Note that the ~30 % *average* utilisation of the
synthetic plans is not comparable: those parcels often fill only a part of the chosen
vehicles to begin with (an easy instance is 32–38 % of a panel van's volume).
