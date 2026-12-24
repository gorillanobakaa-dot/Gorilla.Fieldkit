"""Read the text in a picture (Tesseract or Windows WinRT OCR fallback, word boxes, deterministic dark-mode terminal
preprocessing) and find personal text in it with the detectors of `fieldkit privacy scan`. Fail closed: a picture that
could not be read is a finding, not a pass."""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from fieldkit import proc as fkproc

from ..core import privacy
from . import measure, tools

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
MIN_CONF = 30           # below this a "word" is noise; the line text still goes through the detectors
DARK_LUMA_MAX = 110.0   # terminal screenshots in dark mode sit around 10..65 mean luminance


def _sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for blk in iter(lambda: fh.read(1 << 16), b""):
            h.update(blk)
    return h.hexdigest()


def _preprocess_dark_terminal(path: str | Path) -> tuple[str | None, int, bool]:
    """Deterministically invert and 2x-upscale dark-background terminal screenshots so Tesseract/WinRT read crisp
    black-on-white glyphs without corrupting monospace terminal characters (`Windows PowerShell 5.1`, `124.3K`).
    Returns `(temp_png_path_or_None, scale_factor, was_dark)`."""
    try:
        from PIL import Image, ImageOps, ImageStat
    except ImportError:
        return None, 1, False
    try:
        im = Image.open(path).convert("RGB")
        gray = im.convert("L")
        mean_luma = float(ImageStat.Stat(gray).mean[0])
        if mean_luma >= DARK_LUMA_MAX:
            return None, 1, False
        inv = ImageOps.invert(gray)
        inv = ImageOps.autocontrast(inv, cutoff=1)
        w, h = inv.size
        scale = 2 if max(w, h) <= 3200 else 1
        if scale > 1:
            resample = getattr(getattr(Image, "Resampling", Image), "BICUBIC")
            inv = inv.resize((w * scale, h * scale), resample=resample)
        fd, tmp_name = tempfile.mkstemp(prefix="fk-ocr-", suffix=".png")
        os.close(fd)
        inv.save(tmp_name, format="PNG")
        return tmp_name, scale, True
    except Exception:  # noqa: BLE001
        return None, 1, False


def _linux_tesseract_path() -> str | None:
    """Locate system Tesseract on headless Linux runners even when PATH is minimal."""
    if sys.platform.startswith("linux"):
        for cand in ("/usr/bin/tesseract", "/usr/local/bin/tesseract"):
            if os.path.isfile(cand) and os.access(cand, os.X_OK):
                return cand
    return None


def _winrt_words(text):
    """`line x y width height word` per output line -> the words with the place each one has in the picture."""
    out = []
    for ln in text.splitlines():
        m = re.match(r"(\d+) (-?\d+) (-?\d+) (\d+) (\d+) (\S.*)", ln)
        if m:
            out.append({"text": m.group(6).strip(), "conf": 85.0, "box": [int(m.group(i)) for i in (2, 3, 4, 5)],
                        "line": f"1-1-{m.group(1)}"})
    return out


def _winrt_ocr_fallback(path: str | Path, timeout: int = 120) -> dict | None:
    """Offline Windows Media OCR fallback when `tesseract` is not installed on Windows."""
    if sys.platform != "win32":
        return None
    ps_script = (
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
        "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | "
        "Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
        "$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]; "
        "function Await($WinRtTask, $ResultType) { "
        "$asTask = $asTaskGeneric.MakeGenericMethod($ResultType); "
        "$netTask = $asTask.Invoke($null, @($WinRtTask)); "
        "$netTask.Wait(-1) | Out-Null; $netTask.Result } "
        "[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] | Out-Null; "
        "[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime] | Out-Null; "
        "[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime] | Out-Null; "
        "$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($args[0])) ([Windows.Storage.StorageFile]); "
        "$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream]); "
        "$dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder]); "
        "$bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]); "
        "$eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages(); "
        "$res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult]); "
        "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); $n = 0; "
        "foreach ($l in $res.Lines) { $n++; foreach ($w in $l.Words) { $b = $w.BoundingRect; "
        "'{0} {1} {2} {3} {4} {5}' -f $n, [int]$b.X, [int]$b.Y, [int]$b.Width, [int]$b.Height, $w.Text } }"
    )
    fd, ps_path = tempfile.mkstemp(prefix="fk-winrt-ocr-", suffix=".ps1")
    os.close(fd)
    try:
        Path(ps_path).write_text(ps_script, encoding="utf-8")
        r = fkproc.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_path, str(Path(path).resolve())],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=timeout,
        )
        if r.returncode != 0:
            return None
        words = _winrt_words(r.stdout or "")
        rows = {}
        for w in words:
            rows.setdefault(w["line"], []).append(w["text"])
        return {"file": str(path), "lang": "eng", "text": "\n".join(" ".join(x) for x in rows.values()), "words": words}
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        try:
            os.unlink(ps_path)
        except OSError:
            pass


def _score_ocr(res: dict) -> float:
    words = res.get("words") or []
    good = [w for w in words if w.get("conf", 0) >= MIN_CONF]
    if not good:
        return float(len((res.get("text") or "").strip())) * 0.1
    return sum(float(w.get("conf", 0)) for w in good)


def _scale_boxes(res: dict, scale: int) -> dict:
    if scale <= 1:
        return res
    for w in res.get("words") or []:
        b = w.get("box")
        if isinstance(b, list) and len(b) == 4:
            w["box"] = [max(0, int(round(v / scale))) for v in b]
    return res


def read(path, lang="eng", run=fkproc.run, timeout=180):
    """-> {'file','sha256','lang','preprocessed','text','words':[{'text','conf','box':[x,y,w,h],'line'}]}.
    Raises ImageError."""
    if not os.path.isfile(path):
        raise measure.ImageError(f"{path} does not exist")
    digest = _sha256_file(path)
    exe = tools.find("tesseract") or _linux_tesseract_path()
    use_default_runner = (run is fkproc.run)
    prep_path, scale, was_dark = _preprocess_dark_terminal(path) if use_default_runner else (None, 1, False)
    try:
        if not exe:
            if use_default_runner:
                target = prep_path or path
                wres = _winrt_ocr_fallback(target, timeout=timeout)
                if wres is not None:
                    wres["file"] = str(path)
                    wres["sha256"] = digest
                    wres["preprocessed"] = bool(prep_path)
                    return _scale_boxes(wres, scale)
            raise measure.ImageError("tesseract is not installed: run `fieldkit image doctor`")

        r = run([exe, str(path), "stdout", "-l", lang, "tsv"], capture_output=True, text=True, timeout=timeout, moving=True)
        if r.returncode != 0 and not prep_path:
            raise measure.ImageError(f"tesseract failed: {(r.stderr or '').strip()[:200]}")
        best = parse_tsv(r.stdout, path, lang) if r.returncode == 0 else {"file": str(path), "lang": lang, "text": "", "words": []}
        used_prep = False

        if prep_path and was_dark:
            rp = run([exe, str(prep_path), "stdout", "-l", lang, "--psm", "6", "tsv"],
                     capture_output=True, text=True, timeout=timeout, moving=True)
            if rp.returncode == 0:
                cand = _scale_boxes(parse_tsv(rp.stdout, path, lang), scale)
                if _score_ocr(cand) >= _score_ocr(best):
                    best = cand
                    used_prep = True
        best["file"] = str(path)
        best["sha256"] = digest
        best["preprocessed"] = used_prep
        return best
    finally:
        if prep_path:
            try:
                os.unlink(prep_path)
            except OSError:
                pass


def parse_tsv(tsv, path="", lang="eng"):
    words, lines = [], {}
    for row in tsv.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or c[0] != "5" or not c[11].strip():
            continue
        try:
            conf = float(c[10])
            box = [int(c[6]), int(c[7]), int(c[8]), int(c[9])]
        except ValueError:
            continue
        key = (c[2], c[3], c[4])
        words.append({"text": c[11].strip(), "conf": conf, "box": box, "line": key})
        lines.setdefault(key, []).append(c[11].strip())
    text = "\n".join(" ".join(w) for w in lines.values())
    for w in words:
        w["line"] = "-".join(w["line"])
    return {"file": str(path), "lang": lang, "text": text, "words": words}


def findings(res, terms=None):
    """Personal text in one OCR result -> [{'kind','excerpt','line','boxes'}]. The boxes are the words to black out:
    the words that are findings on their own, else (a term spanning words) the whole line."""
    terms = privacy.private_terms() if terms is None else terms
    by_line = {}
    for w in res["words"]:
        by_line.setdefault(w["line"], []).append(w)
    out = []
    for n, ws in enumerate(by_line.values(), 1):
        hits = privacy.scan_text(" ".join(w["text"] for w in ws), terms)
        if not hits:
            continue
        single = [w for w in ws if privacy.scan_text(w["text"], terms)]
        for h in hits:
            out.append({"kind": h["kind"], "excerpt": h["excerpt"], "line": n,
                        "boxes": [w["box"] for w in (single or ws)]})
    return out


def check(path, lang="eng", terms=None, run=fkproc.run):
    """-> (findings, ocr result). A picture that cannot be read gives one not-scanned finding."""
    try:
        res = read(path, lang, run)
    except (measure.ImageError, OSError, subprocess.SubprocessError) as e:
        return [{**privacy.not_scanned(str(e)), "boxes": []}], None
    return findings(res, terms), res


def _placed(hit):
    return bool(hit["boxes"]) and all(w > 0 and h > 0 for _, _, w, h in hit["boxes"])


def redact(path, hits, out=None):
    """A copy with the boxes of HITS blacked out. Never the original. -> the copy's path."""
    from ..shot import look
    look.need_pil()
    from PIL import Image, ImageDraw
    src = Path(path)
    dst = Path(out) if out else src.with_name(src.stem + ".redacted.png")
    if dst.resolve() == src.resolve():
        raise measure.ImageError("the redacted copy would overwrite the original")
    if not all(map(_placed, hits)):
        raise measure.ImageError("a finding has no place in the picture: it cannot be blacked out, no copy was written")
    im = Image.open(src).convert("RGB")
    dr = ImageDraw.Draw(im)
    for h in hits:
        for x, y, w, hh in h["boxes"]:
            dr.rectangle([x - 3, y - 3, x + w + 3, y + hh + 3], fill=(0, 0, 0))
    im.save(dst)
    return str(dst)


def image_files(path, git_only=False):
    p = Path(path)
    if p.is_file():
        files = [p]
    elif git_only:
        files = [f for f in (privacy.git_publishable(p) or []) if f.is_file()]
    else:
        files = [Path(r) / n for r, ds, ns in os.walk(p) for n in sorted(ns)
                 if not set(Path(r).relative_to(p).parts) & privacy.SKIP_DIRS]
    return [f for f in files if f.suffix.lower() in IMAGE_EXT]


def scan_images(paths, git_only=False, lang="eng", run=fkproc.run):
    """For `fieldkit privacy scan --images`: {file: [findings]} in the shape privacy.scan_path returns."""
    rep = {}
    for p in paths:
        for f in image_files(p, git_only):
            hits, _ = check(f, lang, run=run)
            if hits:
                rep[str(f)] = [{"kind": h["kind"], "line": h.get("line", 0), "excerpt": h["excerpt"]} for h in hits]
    return rep
