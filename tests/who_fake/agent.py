"""A fake agent session for tests/test_who.py: it runs with the session variables, starts the fake server with a
clean environment (a server is started by the system, not by the session), connects to it and stays connected."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

log, portfile = sys.argv[1], Path(sys.argv[2])
env = {k: v for k, v in os.environ.items() if not k.startswith("FK_WHO_TEST")}
subprocess.Popen([sys.executable, str(Path(__file__).with_name("server.py")), log, str(portfile)], env=env)
for _ in range(200):
    if portfile.is_file() and portfile.read_text().strip():
        break
    time.sleep(0.05)
c = socket.create_connection(("127.0.0.1", int(portfile.read_text())))
c.sendall(b"x")
time.sleep(120)
