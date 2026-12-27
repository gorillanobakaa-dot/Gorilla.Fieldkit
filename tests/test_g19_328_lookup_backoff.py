from pathlib import Path

RELEASE = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "release.yml"


def test_g19_328_the_green_main_lookup_retries_with_backoff_before_the_fallback():
    text = RELEASE.read_text(encoding="utf-8")
    assert "for try in 1 2 3" not in text
    assert "deadline=$((SECONDS+300))" in text
    assert "wait=$((wait*2))" in text
    # the fallback stays: with no answer, no run is output and every shard runs
    assert 'echo "run=$run" >> "$GITHUB_OUTPUT"' in text
    assert "running the shards" in text
