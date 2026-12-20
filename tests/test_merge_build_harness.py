"""Tool merge phase 2 (P59), area build-harness: old cards are aliases of `build-harness`."""
import pytest
import yaml

from fieldkit.core import settings

CHILDREN = ('bh-start', 'bh-approve', 'bh-status', 'bh-next', 'bh-submit', 'bh-proposals', 'bh-accept', 'bh-withdraw', 'bh-drop', 'bh-unblock', 'bh-rewind', 'bh-describe', 'bh-lessons', 'bh-log', 'bh-stats', 'bh-drive', 'bh-compare', 'bh-watch', 'bh-report', 'bh-audit', 'bh-briefs', 'bh-brief', 'bh-decide', 'bh-deferred', 'bh-decisions', 'bh-claims', 'bh-preflight', 'bh-verify', 'bh-creep', 'bh-repair', 'bh-record', 'bh-check-change', 'bh-export-hand', 'bh-carry', 'bh-replay', 'bh-rebase-set', 'bh-set-proof', 'bh-techniques', 'bh-truthbound', 'bh-snapshot', 'bh-fluent-check', 'bh-companions', 'bh-archive-gap', 'bh-api-drift', 'bh-loss-audit', 'bh-binary-patches', 'bh-whole-files', 'bh-search-strip', 'bh-timebombs', 'bh-lists-refresh', 'bh-platform-steps', 'bh-migrate', 'bh-latest', 'bh-vault', 'bh-build-gate', 'bh-build-verify', 'bh-repro', 'bh-install', 'bh-post-install', 'bh-release-check', 'bh-probe', 'bh-probe-compare', 'bh-visual', 'bh-images', 'bh-weigh', 'bh-about-pages', 'bh-about-registry', 'bh-satellite', 'bh-calibrate', 'bh-profile-diff', 'bh-profile-fresh', 'bh-profile-keep', 'bh-leakgate-scope', 'bh-leakgate-status', 'bh-leakgate-context', 'bh-leakgate-summary', 'bh-leakgate-propose', 'bh-leakgate-approve', 'bh-leakgate-proposal', 'bh-leakgate-dispositions', 'bh-leakgate-rejudge', 'bh-leakgate-baseline', 'bh-netbench', 'bh-window', 'bh-awake', 'bh-follow', 'bh-herald', 'bh-symptom', 'bh-stops', 'bh-runbook', 'bh-hidden-pages-doc', 'bh-release-cover', 'bh-ui-check', 'bh-release-page')


def _cards():
    p = settings.ROOT / "fieldkit" / "desk" / "tools.yaml"
    return {c["id"]: c for c in yaml.safe_load(p.read_text(encoding="utf-8"))["tools"]}


@pytest.mark.parametrize("child", CHILDREN)
def test_child_is_an_alias_of_build_harness(child):
    cards = _cards()
    assert child not in cards
    assert child in cards["build-harness"]["aliases"]
