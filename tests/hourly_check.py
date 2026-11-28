"""Reproduce a saturated-catchment water balance using XAJ native executables.

The default test uses only the Python standard library. A plot is optional.
"""
import argparse
import csv
import hashlib
import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path


INPUT_NAMES = ("time.txt", "parameter.txt", "watershed.txt", "P.txt", "EM.txt")
STEPS = (1, 6, 24)
AREA = 3.6
SYNTH_PARAMS = [1, 10, 30, 0.15, 60, 0.3, 0.01, 10, 1, 0.25, 0.50, 0.125, 0.20, 0.40, 0.25, 24, 0.5]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def emit_inputs(folder, step, area, stations, weights, rain, evap, params):
    folder.mkdir(parents=True, exist_ok=True)
    def write(name, lines):
        (folder / name).write_text("\n".join(lines) + "\n", encoding="ascii")
    def numbers(row):
        return " ".join(format(x, ".15g") for x in row)
    write("time.txt", [str(step)])
    write("parameter.txt", [numbers([p]) for p in params])
    write("watershed.txt", [folder.name, str(area), str(len(stations)), "1", "1", str(area),
                            numbers(weights), "1", " ".join(stations), "E"])
    write("P.txt", [f"{len(rain)} {len(stations)}", *(numbers(row) for row in rain)])
    write("EM.txt", [f"{len(evap)} 1", *(numbers([n]) for n in evap)])


def synthetic_inputs(out):
    # Initial stores in the native model are WU=10, WL=30, WD=20 mm.
    # Setting WM=60 saturates this basin before the first drop. EM=0.
    # One 24 mm storm therefore generates 24 mm runoff independently of dt.
    hourly = [0.0] * (40 * 24)
    hourly[6:11] = [2, 6, 8, 6, 2]
    for step in STEPS:
        rain = [[sum(hourly[i:i + step])] for i in range(0, len(hourly), step)]
        emit_inputs(out / f"dt{step}", step, AREA, ["P"], [1.0],
                    rain, [0] * len(rain), SYNTH_PARAMS)
    return AREA * 1000 * sum(hourly)


def native(exe, inputs):
    # The historical program resolves files using argv[0]. No run writes to a case or binary directory.
    with tempfile.TemporaryDirectory(prefix="xaj_run_") as tmp:
        run_dir = Path(tmp).resolve()
        for name in INPUT_NAMES:
            shutil.copyfile(inputs / name, run_dir / name)
        binary = run_dir / exe.name
        shutil.copy2(exe, binary)
        subprocess.run([str(binary)], cwd=run_dir, capture_output=True, timeout=90, check=True)
        q = [float(line) for line in (run_dir / "Q.txt").read_text(encoding="ascii").splitlines()]
    n = int((inputs / "P.txt").read_text(encoding="ascii").split(maxsplit=1)[0])
    if len(q) != n or any(not math.isfinite(x) or x < 0 for x in q):
        raise ValueError(f"{exe.name} produced invalid discharge at {inputs.name}")
    return q


def synthetic_runs(binaries, volume, out):
    summary = []
    passed = True
    records = []
    for step in STEPS:
        series = {label: native(exe, out / f"dt{step}") for label, exe in binaries.items()}
        for label, q in series.items():
            v = math.fsum(q) * 3600 * step
            summary.append({"step_hours": step, "build": label, "count": len(q), "volume_m3": v,
                            "expected_m3": volume, "volume_ratio": v / volume,
                            "q_peak_m3s": max(q), "end_q_m3s": q[-1], "tail_drained": q[-1] < 1e-8})
            if label == "fixed":
                passed &= abs(v / volume - 1) < 2e-5 and q[-1] < 1e-8
        if step == 24 and len(series) == 2:
            passed &= all(math.isclose(x, y, rel_tol=1e-5, abs_tol=1e-10) for x, y in zip(*series.values()))
        q_count = len(next(iter(series.values())))
        for i in range(q_count):
            records.append([step, (i + 1) * step, *(q[i] for q in series.values())])
    write_json(out / "summary.json", {"exe_sha256": {k: sha(v) for k, v in binaries.items()},
               "builds": list(binaries), "results": summary,
               "fixed_acceptance_passed": bool(passed) if "fixed" in binaries else None})
    write_csv(out / "outlet.csv", ["step_hours", "end_hour", *(f"Q_{s}_m3s" for s in binaries)], records)
    return passed


def draw(out):
    try:
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib import pyplot as plt
        from matplotlib.ticker import PercentFormatter
    except ImportError as exc:
        raise SystemExit("PNG export requires matplotlib. The CSV and JSON use only the standard library.") from exc
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    with (out / "outlet.csv").open(encoding="utf-8", newline="") as stream:
        hourly = [r for r in csv.DictReader(stream) if r["step_hours"] == "1" and int(r["end_hour"]) <= 144]
    fig, (curve, balance) = plt.subplots(2, 1, figsize=(8.1, 6.3), constrained_layout=True)
    palette = {"old": "#A2482E", "fixed": "#006C78"}
    names = {"old": "Original", "fixed": "Corrected"}
    labels = summary["builds"]
    for i, label in enumerate(labels):
        color = palette[label]
        curve.plot([int(r["end_hour"]) for r in hourly], [float(r[f"Q_{label}_m3s"]) for r in hourly],
                   color=color, label=names[label], linewidth=2, linestyle="--" if label == "old" else "-")
        items = [r for r in summary["results"] if r["build"] == label]
        x = [j + (i - (len(labels)-1)/2) * 0.34 for j in range(len(items))]
        bars = balance.bar(x, [r["volume_ratio"] for r in items], width=0.30, color=color)
        for rect, r in zip(bars, items):
            balance.text(rect.get_x() + rect.get_width()/2, rect.get_height()+0.025,
                         f'{r["volume_ratio"]:.1%}', ha="center", fontsize=9)
    curve.axvspan(6, 11, alpha=0.11, color="#256DB8", label="Rainfall (24 mm total)")
    curve.set(xlim=(0, 144), ylim=(0, None), xlabel="Hours after simulation start", ylabel="Discharge (m³/s)",
              title="Hourly outlet discharge during the first six days")
    curve.legend(frameon=False)
    balance.axhline(1, linewidth=1, color="#555555", linestyle=":", zorder=0)
    balance.set_xticks(range(len(STEPS)), [f"{s} h" for s in STEPS])
    balance.set(ylim=(0, 1.17), xlabel="Simulation time step", ylabel="Recovered volume",
                title="Cumulative outflow divided by the expected 86,400 m³ (40 days)")
    balance.yaxis.set_major_formatter(PercentFormatter(1))
    for ax in (curve, balance):
        ax.spines[["right", "top"]].set_visible(False)
        ax.grid(axis="y", linewidth=.6, alpha=.20)
        ax.set_axisbelow(True)
    fig.savefig(out / "hourly_water_balance.png", dpi=180)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Without a binary, only the five input files for each time step are generated. "
        "With --fixed, the exit code is nonzero if volumes, recession tails, "
        "or (with --old) daily discharges fail the checks."))
    parser.add_argument("--fixed", type=Path, metavar="EXE", help="Corrected standalone XAJ executable")
    parser.add_argument("--old", type=Path, metavar="EXE", help="Optional original standalone executable")
    parser.add_argument("--out", type=Path, default=Path("synthetic_hourly_check"),
                        help="Destination for case inputs, outlet.csv and summary.json")
    parser.add_argument("--plot", action="store_true", help="Also write hourly_water_balance.png (requires matplotlib)")
    args = parser.parse_args()
    out = args.out.resolve()
    binaries = {label: p.resolve() for label, p in (("old", args.old), ("fixed", args.fixed)) if p}
    if args.plot and not binaries:
        parser.error("--plot requires --fixed or --old")
    volume = synthetic_inputs(out)
    if not binaries:
        print(f"Input files written to {out}")
        return
    passed = synthetic_runs(binaries, volume, out)
    if args.plot:
        draw(out)
    print(f"Discharge and water balance written to {out}")
    if not passed:
        raise SystemExit("Synthetic water balance, tail or daily regression failed")


if __name__ == "__main__":
    main()
