"""G19.331: a hold that could not be saved is logged once and still holds for the run."""
import time

from fieldkit.lifecycle import models


def test_g19_331_a_hold_that_could_not_be_saved_is_logged_and_kept_for_the_run(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(models, "_UNSAVED", {})
    monkeypatch.setattr(models, "_UNSAVED_SAID", [])
    monkeypatch.setattr(models, "availability_path", lambda d=None: tmp_path)  # a folder: the write fails
    now = time.time()
    rec = models.mark_unavailable("limited-model", "rate limit", until=now + 3600, now=now, data={})
    assert rec["saved"] is False
    models.mark_unavailable("limited-model", "rate limit", until=now + 3600, now=now, data={})
    assert capsys.readouterr().err.count("could not be saved") == 1
    ok, why = models.availability("limited-model", now=now + 5, data={})
    assert not ok and "unavailable" in why
