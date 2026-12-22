# Teaching log

preamble line that is ignored

### 2026-10-14 09:00:01  $ cd /srv/demo/proj && git status --short
```text
 M README.md
On branch main, nothing staged for commit
```
exit=0

### 2026-10-14 09:00:05  $ FOO=1 BAR=x pytest -q tests/test_a.py | tail -3
```text
12 passed in 0.40s
/tmp/x
```
exit=0

### 2026-10-14 09:00:09  $ pytest -q tests/test_b.py
```text
FAILED tests/test_b.py::test_it - assert [1] == (2)
1 failed in 0.10s
```
exit=1

### 2026-10-14 09:00:12  $ ls /srv/demo/proj/src
```text
a.py
```
exit=0

### 2026-10-14 09:00:15  $ ~/bin/tool.sh --flag one
```text
(no output)
```
exit=0

### 2026-10-14 09:00:16  $ ~/bin/tool.sh --flag two
```text
tool finished with 3 warnings
```
exit=0

### 4. 2026-10-14 09:01:00  Bash: build it
```bash
make all && make test
```
```text
build complete, all targets ok
```
ok

### 5. 2026-10-14 09:01:09  PowerShell
```powershell
Get-ChildItem C:\x | Select-Object -First 1
```
```text
```
FAILED

### 6. 2026-10-14 09:02:00  Bash: no fence
echo hi
ok
