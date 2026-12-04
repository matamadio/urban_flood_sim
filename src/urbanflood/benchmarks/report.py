"""Run a set of benchmark variants, compare them with a reference variant, and write report.md, results.json and
gauge plots."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .. import lisflood
from ..results import Results


@dataclass
class Variant:
    name: str
    label: str
    make: Callable[[], lisflood.Setup]


def run_variants(variants: list[Variant], out: Path, binary=None, rerun: bool = False) -> dict[str, dict]:
    done = {}
    for v in variants:
        folder = out / v.name
        info_path = folder / "run.json"
        if info_path.exists() and not rerun:
            done[v.name] = json.loads(info_path.read_text())
            continue
        setup = v.make()
        par = lisflood.write(setup, folder)
        print(f"running {v.name}: {v.label}", flush=True)
        r = lisflood.run(par, binary)
        info = {"ok": r.ok(), "wall_seconds": round(r.seconds, 1), "label": v.label,
                "cells": int(np.isfinite(lisflood.solver_dem(setup).values).sum()), "cell_m": setup.dem.cell,
                "gpu": setup.gpu, "solver": setup.solver}
        info_path.write_text(json.dumps(info, indent=2) + "\n")
        print(f"  {'ok' if r.ok() else 'FAILED'} in {r.seconds:.0f} s", flush=True)
        done[v.name] = info
    return done


def plot_gauges(series: dict[str, dict], labels: dict[str, str], path: Path, title: str) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    first = next(iter(series.values()))
    n = first["depth"].shape[1]
    cols = 3
    rows = int(np.ceil(n / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(12, 2.6 * rows), sharex=True, constrained_layout=True)
    styles = ["-", "--", ":", "-."]
    for g, ax in enumerate(np.ravel(axes)):
        if g >= n:
            ax.axis("off")
            continue
        for k, (name, s) in enumerate(series.items()):
            ax.plot(s["time"] / 3600, s["depth"][:, g], styles[k % 4], lw=1.4, label=labels[name])
        ax.set_title(f"Point {g + 1}", fontsize=10)
        ax.set_ylabel("depth (m)")
        ax.grid(alpha=0.3)
    for ax in np.ravel(axes)[-cols:]:
        ax.set_xlabel("time (h)")
    np.ravel(axes)[0].legend(fontsize=8)
    fig.suptitle(title)
    fig.savefig(path, dpi=110)
    plt.close(fig)


def table(rows: list[dict], columns: list[tuple[str, str, str]]) -> str:
    head = "| " + " | ".join(c[1] for c in columns) + " |\n|" + "---|" * len(columns) + "\n"
    body = "".join("| " + " | ".join(format(r[c[0]], c[2]) if isinstance(r.get(c[0]), (int, float)) else ("–" if r.get(c[0]) is None else str(r[c[0]]))
                                     for c in columns) + " |\n" for r in rows)
    return head + body


def balance_rows(out: Path, infos: dict[str, dict]) -> list[dict]:
    rows = []
    for name, info in infos.items():
        if not info["ok"]:
            rows.append({"variant": info["label"], "residual": "failed"})
            continue
        b = Results(out / name).balance()
        rows.append({"variant": info["label"], "cells": info["cells"], "wall_s": info["wall_seconds"],
                     "in_m3": b["rain_m3"] + b["inflow_m3"], "stored_m3": b["stored_m3"],
                     "residual_pct": None if b["residual_share"] is None else 100 * b["residual_share"]})
    return rows
