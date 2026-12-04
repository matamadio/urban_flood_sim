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
