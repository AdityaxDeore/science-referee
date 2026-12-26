"""Sandboxed runner for pure-python toy experiments.

Best-effort isolation, NOT a security boundary: isolated interpreter (-I -S), empty env,
scratch cwd, CPU/memory/file-size rlimits, wall-clock timeout, network + spawn blocked in-process.
Protocol: params as JSON on stdin; last stdout line must be a JSON object.
"""
from __future__ import annotations
import json, os, subprocess, sys, tempfile
from pathlib import Path

TOY_DIR = Path(__file__).resolve().parent.parent / "toys"
BOOTSTRAP = Path(__file__).resolve().parent / "_bootstrap.py"
MAX_OUT = 64 * 1024


class SandboxError(RuntimeError):
    pass


def _limits(timeout: float):
    def apply():
        import resource
        cpu = int(timeout) + 1
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
        resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
        resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 20, 1 << 20))
    return apply


def resolve_toy(name: str, toy_dir: Path = TOY_DIR) -> Path:
    p = (toy_dir / name).resolve()
    if toy_dir.resolve() not in p.parents or p.suffix != ".py" or not p.is_file():
        raise SandboxError(f"toy '{name}' must be a .py file inside {toy_dir}")
    return p


def run_toy(script: Path, params: dict, timeout: float = 10.0) -> dict:
    with tempfile.TemporaryDirectory(prefix="referee-") as scratch:
        try:
            r = subprocess.run(
                [sys.executable, "-I", "-S", str(BOOTSTRAP), str(script)],
                input=json.dumps(params), capture_output=True, text=True, timeout=timeout,
                cwd=scratch, env={}, preexec_fn=_limits(timeout), start_new_session=True)
        except subprocess.TimeoutExpired:
            raise SandboxError(f"timeout after {timeout:g}s") from None
    if r.returncode != 0:
        tail = (r.stderr.strip().splitlines() or ["no stderr"])[-1]
        raise SandboxError(f"exit {r.returncode}: {tail}")
    out = r.stdout[:MAX_OUT].strip().splitlines()
    try:
        res = json.loads(out[-1])
        assert isinstance(res, dict)
        return res
    except Exception:
        raise SandboxError("toy did not print a JSON object on its last line") from None
