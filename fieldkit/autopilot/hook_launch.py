# Version: 1.0.0 · updated 26-12-23
"""Start a hook module from THIS copy of fieldkit, never from the folder the session stands in (G17.86).

    python PATH/hook_launch.py fieldkit.zero.anchor --hook

`python -m fieldkit.X` takes the code of the current folder; for a job that is its own work folder, where a merge
can leave conflict marks and stop the guard. This file puts its own copy first, then runs the module as `-m` would."""
import os
import runpy
import sys

if __name__ == "__main__":
    sys.path[0] = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    module = sys.argv[1]
    sys.argv = [module] + sys.argv[2:]
    runpy.run_module(module, run_name="__main__", alter_sys=True)
