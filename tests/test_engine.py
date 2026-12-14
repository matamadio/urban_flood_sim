"""How the engine is found and called, without running it."""
from pathlib import Path

from urbanflood import lisflood


def test_docker_engine_from_environment(monkeypatch, tmp_path):
    monkeypatch.delenv("LISFLOOD_BIN", raising=False)
    monkeypatch.setenv("LISFLOOD_DOCKER", "urbanflood/lisflood:8.3-cuda")
    assert lisflood.find_binary() == "docker:urbanflood/lisflood:8.3-cuda"
    cmd = lisflood.command(["-v", "run.par"], tmp_path)
    assert cmd[:5] == ["docker", "run", "--rm", "--gpus", "all"]
    assert cmd[cmd.index("-v") + 1] == f"{tmp_path.resolve()}:/work"
    assert cmd[-3:] == ["urbanflood/lisflood:8.3-cuda", "-v", "run.par"]


def test_docker_without_gpu_and_plain_binary(monkeypatch, tmp_path):
    monkeypatch.setenv("LISFLOOD_DOCKER_GPUS", "")
    assert "--gpus" not in lisflood.command(["-v", "x.par"], tmp_path, "docker:img")
    assert lisflood.command(["-v", "x.par"], tmp_path, Path("/opt/lisflood")) == [str(Path("/opt/lisflood")), "-v",
                                                                                   "x.par"]


def _mass(folder: Path, rain_col: float, qout: float, stored: float, inputs_rain: float) -> None:
    import json

    out = folder / "out"
    out.mkdir(parents=True)
    head = "Time Tstep MinTstep NumTsteps Area Vol Qin Hds Qout Qerror Verror Rain-(Inf+Evap)\n"
    rows = [f"60 1 1 60 0 {stored / 2} 0 0 {qout} 0 0 {rain_col / 2}",
            f"120 1 1 120 0 {stored} 0 0 {qout} 0 0 {rain_col}"]
    (out / "res.mass").write_text(head + "\n".join(rows) + "\n")
    (folder / "inputs.json").write_text(json.dumps({"rain_m3": inputs_rain, "inflow_m3": 0}))


def test_balance_cpu_and_gpu_mass_files(tmp_path):
    from urbanflood.results import Results, balance_verdict

    _mass(tmp_path / "cpu", rain_col=100.0, qout=0.1, stored=88.0, inputs_rain=100.0)   # 12 m3 out over 120 s
    b = Results(tmp_path / "cpu").balance()
    assert b["complete"] and abs(b["residual_share"]) < 1e-9 and balance_verdict(b)[0]

    _mass(tmp_path / "gpu", rain_col=0.0, qout=0.0, stored=88.0, inputs_rain=100.0)     # GPU: no rain, no Qout
    b = Results(tmp_path / "gpu").balance()
    assert not b["complete"] and b["residual_share"] is None and b["rain_m3"] == 100.0
    ok, why = balance_verdict(b)
    assert ok and "not checked" in why

    _mass(tmp_path / "bad", rain_col=0.0, qout=0.0, stored=106.0, inputs_rain=100.0)    # water created
    ok, why = balance_verdict(Results(tmp_path / "bad").balance())
    assert not ok and "6.0% more water" in why


def test_water_created_then_lost_is_caught(tmp_path):
    """The released GPU solver created water on steep slopes that later left the box: the run ended with less
    water than fell, so only the peak shows it."""
    from urbanflood.results import Results, balance_verdict

    out = tmp_path / "out"
    _mass(tmp_path, rain_col=0.0, qout=0.0, stored=40.0, inputs_rain=100.0)
    rows = (out / "res.mass").read_text().splitlines()
    rows.insert(2, "90 1 1 90 0 5000.0 0 0 0 0 0 0")
    (out / "res.mass").write_text("\n".join(rows) + "\n")
    b = Results(tmp_path).balance()
    assert b["excess_share"] < 0 and b["peak_stored_m3"] == 5000.0
    ok, why = balance_verdict(b)
    assert not ok and "50.0 times" in why


def test_missing_outputs_named_with_reason(tmp_path):
    from urbanflood.results import Results

    out = tmp_path / "out"
    out.mkdir()
    for suffix in (".max", ".maxtm", ".inittm"):            # what the GPU solver writes
        (out / f"res{suffix}").write_text("")
    gpu = Results(tmp_path).missing(gpu=True)
    assert set(gpu) == {"max_speed", "depth_at_max_speed", "max_hazard"}
    assert all("GPU" in why for why in gpu.values())
    assert "GPU" not in Results(tmp_path).missing(gpu=False)["max_speed"]


def test_permanent_water_is_not_flooded(tmp_path):
    import numpy as np

    from urbanflood.results import Results

    _mass(tmp_path, rain_col=10.0, qout=0.0, stored=10.0, inputs_rain=10.0)
    head = "ncols 3\nnrows 2\nxllcorner 0\nyllcorner 0\ncellsize 2\nNODATA_value -9999\n"
    (tmp_path / "out" / "res.max").write_text(head + "2.0 0.5 0.0\n0.2 0.0 0.0\n")   # 2 m in the river
    river = np.array([[True, False, False], [False, False, False]])
    r = Results(tmp_path)
    assert r.summary()["max_depth_m"] == 2.0 and r.summary()["flooded_area_m2"][">0.1m"] == 12.0
    s = r.summary(permanent_water=river)
    assert s["max_depth_m"] == 0.5 and s["flooded_area_m2"][">0.1m"] == 8.0 and s["permanent_water_m2"] == 4.0
