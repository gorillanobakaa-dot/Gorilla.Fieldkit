"""The installers take the newest PUBLISHED version and compare it with its own SHA256SUMS (2026-12-24: they took the zip
of the main branch, so a new computer never got the ready audit program, and nothing was compared). A small web server on
this computer stands for GitHub's releases page; the real installer of this system runs against it."""
import hashlib
import http.server
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from tests import test_install_ps1, test_install_sh

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = sys.platform == "win32"
pytestmark = pytest.mark.skipif(not shutil.which("powershell" if WINDOWS else "curl"), reason="the installer's own downloader is not here")


@pytest.fixture
def site(tmp_path):
    """serve(pages) -> address; pages: path -> bytes, or a str (a redirect to that path). `asked` lists every request."""
    pages, asked = {}, []

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            page = pages.get(self.path)
            self.send_response(404 if page is None else 302 if isinstance(page, str) else 200)
            if isinstance(page, str):
                self.send_header("Location", page)
            body = page if isinstance(page, bytes) else b""
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/releases"

    def publish(tag="v9.8.7", sums=None):
        z = test_install_ps1.make_zip(tmp_path / "fk.zip") if WINDOWS else test_install_sh._zip(tmp_path, doctor_ok=True)
        data = z.read_bytes()
        name = f"fieldkit-{tag}.zip"
        pages.update({"/releases/latest": f"/releases/tag/{tag}", f"/releases/tag/{tag}": b"the page",
                      f"/releases/download/{tag}/{name}": data})
        line = f"{hashlib.sha256(data).hexdigest()}  {name}\n" if sums is None else sums
        if line:
            pages[f"/releases/download/{tag}/SHA256SUMS-{tag}.txt"] = line.encode()
        return base
    yield publish, asked
    server.shutdown()
    server.server_close()


def install(tmp_path, base):
    work = tmp_path / "alone"
    work.mkdir()
    target = work / "Fieldkit"
    env = {**os.environ, "FIELDKIT_RELEASES_PAGE": base, "FIELDKIT_SKIP_PIP": "1", "FIELDKIT_RETRY_WAIT": "0",
           "FIELDKIT_RULES_HOME": str(tmp_path / "rules-home"), "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
    env.pop("FIELDKIT_ZIP_URL", None)
    if WINDOWS:
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "install.ps1"), "-Target", str(target), "-NoRules"]
    else:
        shutil.copy(ROOT / "install.sh", work / "install.sh")
        cmd = ["sh", str(work / "install.sh"), "--yes", "--no-rules", str(target)]
    r = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, errors="replace", timeout=300,
                       input="y\n" * 4 if WINDOWS else "")
    return r.returncode, r.stdout + r.stderr, target


def test_the_newest_published_version_is_installed_and_compared_with_its_sum(tmp_path, site):
    publish, asked = site
    code, out, target = install(tmp_path, publish())
    assert code == 0, out[-2500:]
    assert "The newest published version is v9.8.7." in out and "The download is the published one" in out, out[-2500:]
    assert (target / "fieldkit" / "core" / "doctor.py").is_file()
    assert "fieldkit-v9.8.7.zip" in (target / "INSTALLED.txt").read_text(encoding="utf-8-sig")
    assert "/releases/download/v9.8.7/fieldkit-v9.8.7.zip" in asked


def test_a_download_that_is_not_the_published_one_is_never_unpacked(tmp_path, site):
    publish, _ = site
    code, out, target = install(tmp_path, publish(sums=f"{'0' * 64}  fieldkit-v9.8.7.zip\n"))
    assert code == 3 and not target.exists(), out[-2500:]


@pytest.mark.parametrize("sums", ["", "not a list of sums\n", f"{'0' * 64}  another-file.zip\n"])
def test_without_a_readable_sum_nothing_is_downloaded(tmp_path, site, sums):
    publish, asked = site
    code, out, target = install(tmp_path, publish(sums=sums))
    assert code == 3 and "sums of v9.8.7 could not be read" in out and not target.exists(), out[-2500:]
    assert not [a for a in asked if a.endswith(".zip")]


def test_an_odd_name_for_the_newest_version_stops_the_install(tmp_path, site):
    publish, asked = site
    code, out, target = install(tmp_path, publish(tag="nightly"))
    assert code == 3 and "did not say which version is the newest" in out and not target.exists(), out[-2500:]
    assert not [a for a in asked if "/download/" in a]
