"""Run the real MCU sketch on the host against a simulated board (#74, #75, #88).

tests/sketch_host/ replaces the Arduino, Zephyr, DHT and Bridge headers with small
stand-ins, so uno-q-app/sketch/sketch.ino is compiled unchanged. This checks the
logic only: it does not replace a build for the UNO Q or a test on the board.
Needs a C++17 compiler (CXX, or c++, g++ or clang++ on PATH); CI has one.
"""

import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess

import pytest

HOST = Path(__file__).parent / "sketch_host"
SOURCE = HOST / "scenarios.cpp"
SCENARIOS = re.findall(r'^\s+\{"(\w+)", \w+\},$', SOURCE.read_text(encoding="utf-8"), re.MULTILINE)


def _compiler() -> list[str] | None:
    if os.environ.get("CXX"):
        return shlex.split(os.environ["CXX"], posix=os.name != "nt")
    found = next(filter(None, map(shutil.which, ("c++", "g++", "clang++"))), None)
    return [found] if found else None


@pytest.fixture(scope="module")
def program(tmp_path_factory) -> Path:
    compiler = _compiler()
    if compiler is None:
        if os.environ.get("CI"):
            pytest.fail("CI has no C++ compiler, so the sketch is not tested")
        pytest.skip("no C++ compiler")
    binary = tmp_path_factory.mktemp("sketch") / "scenarios.exe"
    build = subprocess.run(
        [*compiler, "-std=c++17", "-O1", "-Wall", "-Wextra", "-Wno-unused-parameter",
         f"-I{HOST}", str(SOURCE), "-o", str(binary)],
        capture_output=True, text=True,
    )
    assert build.returncode == 0, build.stderr
    return binary


def test_every_scenario_is_listed():
    assert len(SCENARIOS) == SOURCE.read_text(encoding="utf-8").count("\nstatic void ") - 6


@pytest.mark.parametrize("name", SCENARIOS)
def test_sketch(program, name):
    run = subprocess.run([str(program), name], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr
