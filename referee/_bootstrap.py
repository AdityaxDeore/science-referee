"""Runs inside the sandbox subprocess: best-effort block network/process spawning, then run the toy."""
import sys, runpy

def _deny(*a, **k):
    raise PermissionError("blocked by Science Referee sandbox")

import socket, os, subprocess
socket.socket = _deny
socket.create_connection = _deny
socket.getaddrinfo = _deny
os.system = _deny
subprocess.Popen = _deny
for _n in ("fork", "forkpty", "posix_spawn", "posix_spawnp", "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp", "execvpe", "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe", "popen"):
    if hasattr(os, _n):
        setattr(os, _n, _deny)
runpy.run_path(sys.argv[1], run_name="__main__")
