"""F3.4: the resident hook server. A hook costs a new Python process that imports Fieldkit (120-300 ms per call); the
thin client (client.py) hands the call to one warm process (server.py) that runs the same hook function.

    python -m fieldkit.hookd.switch on|off|status      point Claude Code's two hooks at the client, or back
    python -m fieldkit.hookd.server                    the server (the client starts it when none answers)

Same checks, same verdicts: the server calls the very hook() functions, with the caller's environment, folder and
process id, and drops every Fieldkit module after each call so no state survives to the next one. Any doubt (no
server, a stranger on the port, a slow or failing server) runs the old cold path: nothing is ever skipped."""
