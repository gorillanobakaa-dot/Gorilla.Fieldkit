"""A fake model server for tests/test_who.py: one client connects, the server logs the API call the way LM Studio
does, then starts a child (the "model") and keeps running. Its environment is its own, like a real server's."""
import socket
import subprocess
import sys
import time
from pathlib import Path

log, portfile = Path(sys.argv[1]), Path(sys.argv[2])
s = socket.socket()
s.bind(("127.0.0.1", 0))
s.listen(1)
portfile.write_text(str(s.getsockname()[1]))
conn, _ = s.accept()
conn.recv(16)
stamp = time.strftime("%Y-%m-%d %H:%M:%S")
log.write_text(f"[{stamp}][DEBUG] Received request: POST to /v1/chat/completions with body {{\n"
               f'  "model": "fake-35b",\n}}\n', encoding="utf-8")
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
Path(str(portfile) + ".child").write_text(str(child.pid))
time.sleep(120)
