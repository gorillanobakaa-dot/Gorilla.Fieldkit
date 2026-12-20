"""Report claims need proof (G15.46): an overloaded machine needs a measured number; a lost job needs its proof."""
from fieldkit import sitrep


def probs(*lines):
    return sitrep.conduct_claim_problems({"Where we are now": list(lines)})


def test_overload_without_a_number_fails_and_with_one_passes():
    assert probs("The machine is overloaded, so the job waits.")
    assert probs("There is no room for another build.")
    assert probs("Calculatorul e supraîncărcat.")
    assert not probs("The machine is overloaded: CPU 91 %, RAM 14 GB free.")
    assert not probs("No room: disk 3 GB free.")
    assert not probs("The build runs.")


def test_a_lost_job_needs_proof():
    assert probs("The job is lost.")
    assert probs("Session T-1 died overnight.")
    assert not probs("The job died: process gone and no checkpoint.")
    assert not probs("The job died: its run was a red run, CI failed.")
    assert probs("The job died: process gone.")              # gone alone is not proof (a checkpoint may say done)
    assert not probs("The job finished and its PR merged.")


def test_the_rules_are_data_and_name_the_section():
    assert sitrep.rules()["conduct_claims"]
    assert any("lost or dead" in p and "What happened" in p
               for p in sitrep.conduct_claim_problems({"What happened": ["The job is lost."]}))
