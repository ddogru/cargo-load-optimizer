"""Download the Bischoff & Ratcliff (1995) test problems (OR-Library thpack1-7).

Files go to data/benchmarks/raw/ (git-ignored; OR-Library data is MIT-licensed, see
data/benchmarks/README.md). Existing files are skipped. Exit code 1 if any download fails.

Usage:
    python scripts/download_benchmarks.py              # download thpack1..7
    python scripts/download_benchmarks.py --evaluate 10  # also run pack_extreme_points on
                                                         # the first 10 problems per file
"""

from __future__ import annotations

import argparse
import ssl
import sys
import time
import urllib.request
from pathlib import Path

BASE_URL = "https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/"
FILES = [f"thpack{i}.txt" for i in range(1, 8)]
RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "benchmarks" / "raw"
USER_AGENT = "Mozilla/5.0 (compatible; benchmark-downloader)"


def _ssl_context() -> ssl.SSLContext:
    """Verifying TLS context; adds certifi / the OS bundle when Python ships without CAs."""
    ctx = ssl.create_default_context()
    try:
        import certifi  # optional

        ctx.load_verify_locations(certifi.where())
    except ImportError:
        pass
    for bundle in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
        if Path(bundle).exists():
            ctx.load_verify_locations(bundle)
    return ctx


def download(raw_dir: Path = RAW_DIR) -> bool:
    """Download missing thpack files; return True if all files are present afterwards."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    ok = True
    ctx = _ssl_context()
    for name in FILES:
        target = raw_dir / name
        if target.exists() and target.stat().st_size > 0:
            print(f"skip   {name:12s} {target.stat().st_size:>8d} bytes (exists)")
            continue
        req = urllib.request.Request(BASE_URL + name, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=60, context=ctx) as resp:
                data = resp.read()
        except OSError as exc:
            print(f"FAILED {name:12s} {exc}", file=sys.stderr)
            ok = False
            continue
        if not data.strip() or data.lstrip()[:1] == b"<":  # empty or an HTML error page
            print(f"FAILED {name:12s} unexpected content", file=sys.stderr)
            ok = False
            continue
        target.write_bytes(data)
        print(f"saved  {name:12s} {len(data):>8d} bytes")
    return ok


def evaluate(n: int, raw_dir: Path = RAW_DIR) -> None:
    """Pack the first `n` problems of every available file and print a Markdown table."""
    from cargo_loading.benchmarks import load_thpack, to_instance
    from cargo_loading.packing import pack_extreme_points

    print("\n| File | Problems | Mean util. | Min | Max | Mean time (s) | Placed / total boxes |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for name in FILES:
        path = raw_dir / name
        if not path.exists():
            print(f"| {name} | missing | | | | | |")
            continue
        utils, times, placed, total = [], [], 0, 0
        for problem in load_thpack(path)[:n]:
            inst = to_instance(problem)
            vehicle = inst.vehicles[0]
            t0 = time.perf_counter()
            res = pack_extreme_points(vehicle, inst.cargos)
            times.append(time.perf_counter() - t0)
            vol = sum(p.length * p.width * p.height for p in res.placements)
            utils.append(vol / (vehicle.length * vehicle.width * vehicle.height))
            placed += len(res.placements)
            total += len(inst.cargos)
        k = len(utils)
        print(
            f"| {name} | {k} | {100 * sum(utils) / k:.1f} % | {100 * min(utils):.1f} % | "
            f"{100 * max(utils):.1f} % | {sum(times) / k:.2f} | {placed} / {total} |"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--evaluate", type=int, metavar="N", help="evaluate first N problems")
    args = parser.parse_args()
    ok = download()
    if args.evaluate:
        evaluate(args.evaluate)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
