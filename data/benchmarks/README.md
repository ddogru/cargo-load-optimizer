# Literature benchmark: Bischoff & Ratcliff (1995), BR1–BR7

Container-loading test problems from E.E. Bischoff and M.S.W. Ratcliff, "Issues in the
development of approaches to container loading", *OMEGA* 23(4) (1995) 377–390, distributed
by OR-Library (J.E. Beasley) as `thpack1.txt` … `thpack7.txt` (100 problems each).

- Description page: <http://people.brunel.ac.uk/~mastjjb/jeb/orlib/thpackinfo.html>
- Files: <http://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/> (served via https)

## Status of the raw files

The raw files are **not committed**. `data/benchmarks/raw/` is git-ignored. Download them
with:

```bash
.venv/bin/python scripts/download_benchmarks.py
```

The script skips files that already exist, prints their sizes and exits with a non-zero
code if a download fails. If it cannot reach the server, download the seven files by hand
from the URL above and save them unchanged as `data/benchmarks/raw/thpack1.txt` …
`thpack7.txt`. The tests that need the real data are skipped when the files are missing.

Sizes downloaded on 2026-11-28 (bytes): thpack1 9 188, thpack2 13 427, thpack3 19 743,
thpack4 24 040, thpack5 28 261, thpack6 34 430, thpack7 44 743.

## Licence / terms

OR-Library's "Legal issues" page (<http://people.brunel.ac.uk/~mastjjb/jeb/orlib/legal.html>)
says all OR-Library material is freely available for use under the MIT licence
(copyright J E Beasley). The licence requires its copyright notice to accompany copies.
We do not redistribute the files; we only ship a loader and a download script. The
thpack description page credits M.S.W. Ratcliff as the contributor and names the OMEGA
paper above as the source of the problems, so cite that paper when you report results.

## File format (taken from the description page)

```
P                       number of test problems
for each problem p = 1..P:
  p seed                problem number, seed number used in [1]
  L W H                 container length, width, height
  n                     number of box types
  n lines:  i  l a  w b  h c  count
```

Each box-type line has 8 numbers: type `i`, length, 0/1 flag, width, 0/1 flag, height, 0/1
flag, number of boxes. The flag after a dimension says whether placing the box with **that
dimension vertical** is allowed (1) or not (0). The page says the objective of BR1–7 is to
maximise the volume utilisation of a single container. `thpack8`/`thpack9` (not used
here) have the same layout without the seed.

In the downloaded files every problem uses the container 587 × 233 × 220. The number of
box types is 3, 5, 8, 10, 12, 15 and 20 for thpack1 … thpack7. In all 7 × 100 problems the
listed height may always be vertical.

## Mapping to this project (`cargo_loading.benchmarks`)

- One vehicle = the container: payload 1e12 (the data has **no weights**), cost 1,
  `available` 1.
- One cargo per box, id `T{type}-{k}`; `stop = 1` (single stop, so no LIFO effect);
  `weight = 0`; `max_load_on_top = 1e9`; kind `box`; not fragile.
- Orientation: our model only rotates parcels about the vertical axis. The vertical
  dimension is the listed height if its flag is 1, otherwise the first dimension whose
  flag is 1. The other two become length/width with `can_rotate = True`.
- **What is lost:** the other vertical orientations the original data allows (tipping a
  box onto its side). In addition, this project enforces 80 % base support, which the
  original problems do not. Our packer therefore solves a more constrained problem.
  The results below are comparable to published BR results only in spirit, not as
  direct numbers. No literature values are quoted here, because none are given on the
  pages fetched.

## Measured utilisation of `pack_extreme_points`

Reproduce with:

```bash
.venv/bin/python scripts/download_benchmarks.py --evaluate 10
```

First 10 problems per file. Utilisation = placed box volume / container volume. Default
settings: LIFO order (one stop, so it amounts to largest base area first) and support
ratio 0.8. Time is the wall-clock time per problem on an Apple-silicon (arm64) laptop
with Python 3.12. The total box volume of these problems is 98–100 % of the container
volume, so not all boxes can be loaded. All 70 plans pass `validate(...,
allow_unassigned=True)`.

| File | Problems | Mean util. | Min | Max | Mean time (s) | Placed / total boxes |
|---|---:|---:|---:|---:|---:|---:|
| thpack1 (BR1) | 10 | 79.5 % | 64.5 % | 87.4 % | 0.06 | 1013 / 1394 |
| thpack2 (BR2) | 10 | 80.3 % | 73.0 % | 84.1 % | 0.07 | 970 / 1401 |
| thpack3 (BR3) | 10 | 79.7 % | 76.2 % | 88.2 % | 0.08 | 973 / 1354 |
| thpack4 (BR4) | 10 | 77.6 % | 71.4 % | 83.3 % | 0.08 | 906 / 1322 |
| thpack5 (BR5) | 10 | 77.9 % | 72.0 % | 86.0 % | 0.08 | 909 / 1278 |
| thpack6 (BR6) | 10 | 75.9 % | 72.1 % | 81.5 % | 0.09 | 913 / 1338 |
| thpack7 (BR7) | 10 | 72.8 % | 65.7 % | 76.9 % | 0.09 | 816 / 1292 |
