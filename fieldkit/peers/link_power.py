"""G14.35: `peers link power ACTION`: sleep, hibernate, hybrid-sleep or power off the OTHER computer over the cable.

Before this the link had no power-off verb and no exec, so an owner order to shut the VAIO down died with a lost job.
The verb is a fixed table (fieldkit/power/control.py): the sender names an action, never a command. Cable only
(link.JOB_VERBS). A real action (--apply) is the owner's: it needs --owner-order at a real terminal, as `stop` does; a
dry run (the command it would run) is open to any paired station. The answer goes back before the machine goes down.
"""
import json
import socket


def power_verb(req, do=None, log=None):
    """Answer `power`. -> {"ok", "host", "action", "applied", "why"}."""
    from ..power import control
    do = do or control.do
    action = control.normalize(str((req or {}).get("action") or ""))
    apply = bool((req or {}).get("apply"))
    if apply and not (req or {}).get("owner_order"):
        return {"ok": False, "host": socket.gethostname(), "action": action, "applied": False,
                "error": "a real power action needs the owner's order (--owner-order at a real terminal)"}
    res = do(action, apply=apply)
    if log:
        log(f"power {action} apply={apply} from {(req or {}).get('from_host')}: {res.get('why')}")
    return dict(res, host=socket.gethostname(), **({} if res.get("ok") else {"error": res.get("why")}))


def power_remote(action, device=None, apply=False, owner_order=False, as_json=False, call_fn=None, owner_why=None):
    """`peers link power ACTION [--device D] [--apply --owner-order]`. -> exit code."""
    if apply and not owner_order:
        print("REFUSED: --apply needs --owner-order (the owner's, at a real terminal)")
        return 3
    if owner_order:
        if owner_why is None:
            from ..buildh.task import owner_terminal_why as owner_why
        why = owner_why()
        if why:
            print(f"REFUSED: --owner-order is the owner's, at a real terminal ({why})")
            return 3
    if call_fn is None:
        from . import link
        call_fn = link.call
    r = call_fn({"verb": "power", "action": action, "apply": bool(apply), "owner_order": bool(owner_order)},
                timeout=120, device=device)
    if as_json:
        print(json.dumps(r, indent=1, ensure_ascii=False))
    elif r.get("ok"):
        print(f"{r.get('host') or device}: {r.get('action')} " + ("done" if r.get("applied") else "dry run (" + " ".join(r.get("argv") or []) + ")"))
    else:
        print(f"NOT DONE {r.get('host') or device or ''}: {r.get('error')}")
    print("NEXT: fieldkit peers link hello" + (f" --device {device}" if device else ""))
    return 0 if r.get("ok") else 3
