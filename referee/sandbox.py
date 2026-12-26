"""Sandboxed runner for pure-python toy experiments.

Best-effort isolation, NOT a security boundary. Layers:
  - isolated interpreter (-I -S), minimal env (HOME/TMPDIR point at a fresh scratch dir), scratch cwd
  - rlimits: CPU, address space, file size, core dumps off, open files
  - stdout/stderr go to capped files in a separate dir (a chatty toy cannot exhaust our memory)
  - wall-clock timeout kills the whole process group (SIGKILL), so children die with the toy
  - network: a fresh network namespace (`unshare -rn`) when the kernel allows it, plus in-process
    socket/spawn blocking as a fallback
HONEST LIMITS: the in-process blocks are monkeypatches that hostile code can undo (ctypes, os.posix_spawn
variants, importing _socket); the filesystem is NOT hidden (toys can read anything the user can read);
no RLIMIT_NPROC, no seccomp, no cgroups; a toy that calls setsid() escapes the process-group kill.
Use a container/VM for untrusted code. This is meant to contain buggy toys, not attackers.
Protocol: params as JSON on stdin; last stdout line must be a JSON object.
"""
from __future__ import annotations
import json, os, shutil, signal, subprocess, sys, tempfile
from pathlib import Path

TOY_DIR = Path(__file__).resolve().parent.parent / "toys"
BOOTSTRAP = Path(__file__).resolve().parent / "_bootstrap.py"
MAX_OUT = 64 * 1024


class SandboxError(RuntimeError):
    pass


_NETNS = None


def netns_available() -> bool:
    """True if `unshare -rn` works here (probed once)."""
    global _NETNS
    if _NETNS is None:
        exe = shutil.which("unshare")
        try:
            _NETNS = bool(exe) and subprocess.run([exe, "-rn", "true"], capture_output=True, timeout=5).returncode == 0
        except Exception:
            _NETNS = False
    return _NETNS


def _limits(timeout: float):
    def apply():
        import resource
        cpu = int(timeout) + 1
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
        resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
        resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUT, MAX_OUT))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    return apply


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)  # start_new_session => pgid == pid
    except (ProcessLookupError, PermissionError):
        pass
    proc.kill()
    proc.wait()


def resolve_toy(name: str, toy_dir: Path = TOY_DIR) -> Path:
    p = (toy_dir / name).resolve()
    if toy_dir.resolve() not in p.parents or p.suffix != ".py" or not p.is_file():
        raise SandboxError(f"toy '{name}' must be a .py file inside {toy_dir}")
    return p


def run_toy(script: Path, params: dict, timeout: float = 10.0) -> dict:
    cmd = [sys.executable, "-I", "-S", str(BOOTSTRAP), str(script)]
    if netns_available():
        cmd = [shutil.which("unshare"), "-rn", *cmd]
    with tempfile.TemporaryDirectory(prefix="referee-") as root:
        scratch, outd = Path(root) / "work", Path(root) / "out"
        scratch.mkdir(); outd.mkdir()
        env = {"HOME": str(scratch), "TMPDIR": str(scratch), "PYTHONHASHSEED": "0"}
        with open(outd / "o", "wb") as fo, open(outd / "e", "wb") as fe:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=fo, stderr=fe, cwd=scratch,
                                    env=env, preexec_fn=_limits(timeout), start_new_session=True)
            try:
                proc.communicate(json.dumps(params).encode(), timeout=timeout)
            except subprocess.TimeoutExpired:
                _kill_group(proc)
                raise SandboxError(f"timeout after {timeout:g}s") from None
            finally:
                _kill_group(proc) if proc.poll() is None else None
                try:
                    os.killpg(proc.pid, signal.SIGKILL)  # reap stragglers left behind by a finished toy
                except (ProcessLookupError, PermissionError):
                    pass
        stdout = (outd / "o").read_bytes()[:MAX_OUT].decode("utf-8", "replace")
        stderr = (outd / "e").read_bytes()[:MAX_OUT].decode("utf-8", "replace")
    if proc.returncode != 0:
        tail = (stderr.strip().splitlines() or ["no stderr"])[-1]
        raise SandboxError(f"exit {proc.returncode}: {tail}")
    out = stdout.strip().splitlines()
    try:
        res = json.loads(out[-1])
        assert isinstance(res, dict)
        return res
    except Exception:
        raise SandboxError("toy did not print a JSON object on its last line") from None
