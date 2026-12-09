# Kernel lessons (G9.15, owner order 2026-12-09)

The lessons of the first VAIO kernel builds (7.0.9 and 7.1.2, June 2026) as part of the kernel harness: each lesson
is a triage signature (the same failure is never diagnosed twice), a preflight check (the failure is stopped before a
25-minute build) or a rule written here. Originals stay in SECOND.BRAIN `Kernel.Lessons/`; this page is what the
harness keeps of them.

## Where each lesson went

| Lesson | What happened | Where it lives now |
|---|---|---|
| fixdep race | `make -j4` died with `fixdep: error opening file: ....o.d: No such file or directory`; the code was fine | triage signature `fixdep-race` (debian-kernel set): make clean, retry, lower -j; never edit code or the registry |
| .deb names doubled | `KDEB_PKGVERSION` equal to the kernel version made `linux-image-7.1.2-x_7.1.2_amd64.deb` | triage signature `deb-double-version`; preflight `deb-names` of `kernel-preflight` (set it to "1", strip the suffix when moving) |
| a patched file skipped | `alc269.c` was not in the patch registry, the installer skipped it, nothing failed, the sound fix was missing | triage signature `patched-file-skipped`; preflight `registry` of `kernel-preflight` (every patched file named in the registry) |
| the vault | the pristine tree is the only restore point of a tree without git: read-only, restore with `cp` only | preflight `vault` of `kernel-preflight` (no write, move, patch or delete aimed at it) |
| LTO needs clang | `CONFIG_LTO_CLANG_THIN=y` is only offered with `LLVM=1` | triage signature `lto-needs-clang` |
| the 64-character release name | long LOCALVERSION tags | already a signature (`localversion-too-long`) and `kernel.localversion()` |

Run before a build:

```
python -m fieldkit.build.kernel_lessons --script BUILD.sh --version 7.1.2 --vault VAULT_DIR --patched-dir PATCHED --registry REGISTRY.txt
```

Name a failed build: `fieldkit triage LOG --set debian-kernel`. Exit 3 means a check failed.

## Kept as rules (no tool can decide them)

- A port keeps every tweak of the old version: 47 of 47 went from 7.0.9 to 7.1.2; count them before and after.
- Hardware-specific tuning (a speaker gain offset, Wi-Fi regulatory and Bluetooth coexistence overrides, TCP window and
  buffer sizes, a timer rate, Ivy Bridge instruction target, power-protected SSD write barriers) is per machine, written
  as data in the project's own patch set, never copied to another computer without the owner's word.
- A distro `.config` needs its signing keys cleared (signature `debian-certs`); a parallel build is bounded (`-j4`,
  compiler cache) so the compiler is not killed by the out-of-memory killer (signature `oom-killed`).
- Documentation work: new text goes at the top of an old README, absolute local paths become relative ones before
  anything is published, and complex rewrites are done by a script, not by reading and re-typing a large file.

## What was not carded

`Dir_*.xml` (directory listings of the VAIO workspace, 1.4 MB, personal paths), `wave1_kernel_tuning` and
`wave2_kernel_tuning` (the userspace and source tuning of one machine) and the two "success" records are history, kept
in SECOND.BRAIN; their lessons are in the table above.
