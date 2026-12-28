from pathlib import Path

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "tests.yml"


def test_g19_281_the_nightly_run_skips_only_an_unchanged_main_and_never_the_weekly_run():
    text = WF.read_text(encoding="utf-8")
    assert 'cron: "17 3 * * *"' in text  # the schedule stays; the skip is inside
    assert 'date -u +%u)" != 7' in text  # Sunday is never skipped
    assert '"$GITHUB_EVENT_NAME" = schedule' in text  # only the nightly run is skipped
    assert '"$last" = "$GITHUB_SHA"' in text  # only when main equals the last green nightly head
    assert "--status success" in text
    for out in ("n_windows", "n_ubuntu"):
        assert f"{out}: ${{{{ steps.unchanged.outputs.skip == '1' && '0' || " in text
    assert '"e2e=[]" "e2e_l15=[]" "e2e_pack=[]" >> "$GITHUB_OUTPUT"' in text
