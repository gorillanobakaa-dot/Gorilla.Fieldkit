# Version: 1.0.0 · updated 26-12-16
"""`fieldkit antigravity send`: --help, positional text and --file (G15.48). Turns every accepted shape into the old
`--conversation ID --prompt TEXT` form, so the bridge itself does not change."""
from pathlib import Path

USAGE = """usage: fieldkit antigravity send [ID] [TEXT] [--file F] [--prompt TEXT] [--conversation ID] [--continue]
                                  [--project P] [--mode M] [--device D] [--station S] [--json]
  fieldkit antigravity send ID "text"      send text to conversation ID
  fieldkit antigravity send ID --file F    send the contents of file F
  fieldkit antigravity send "text"         text to a new conversation (--continue: the latest one)
Easier: fk send antigravity "text"  (fieldkit send --help)"""
VALUE = ("--conversation", "--project", "--mode", "--device", "--station", "--prompt")


def normalize(rest):
    """-> (argv, None) for the bridge, or (None, message) when it must stop (help, or an unreadable file)."""
    if any(a in ("-h", "--help") for a in rest):
        return None, USAGE
    out, pos, file, i = [], [], None, 0
    while i < len(rest):
        a = rest[i]
        if a == "--file" and i + 1 < len(rest):
            file, i = rest[i + 1], i + 2
        elif a.startswith("--file="):
            file, i = a.split("=", 1)[1], i + 1
        elif a in VALUE and i + 1 < len(rest):
            out += [a, rest[i + 1]]
            i += 2
        elif a.startswith("-"):
            out.append(a)
            i += 1
        else:
            pos.append(a)
            i += 1
    if "--prompt" in out:
        return out + pos, None
    has_conv = "--conversation" in out or "--station" in out or "--continue" in out
    if not has_conv and pos and (file is not None or len(pos) >= 2):
        out += ["--conversation", pos.pop(0)]
    if file is not None:
        try:
            out += ["--prompt", Path(file).read_text(encoding="utf-8")]
        except OSError as e:
            return None, f"ERROR: cannot read --file {file}: {e}"
    elif pos:
        out += ["--prompt", " ".join(pos)]
    return out, None
