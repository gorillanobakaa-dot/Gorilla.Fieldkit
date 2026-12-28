from fieldkit.lifecycle import needs


class Gh:
    def __init__(self, rows, why=""):
        self.rows, self.why, self.args = rows, why, None

    def json(self, *args):
        self.args = args
        return self.rows, self.why


def test_row_naming_a_proofs_run_gets_the_last_run_read_by_the_keeper():
    gh = Gh([{"databaseId": 777, "status": "completed", "conclusion": "success", "createdAt": "2026-12-28T09:56:00Z"}])
    line = needs.proofs_line("waits for a green proofs run on main", gh)
    assert gh.args is not None
    assert "run 777, success" in line and "09:56" in line


def test_row_without_a_proofs_run_reads_nothing():
    gh = Gh([])
    assert needs.proofs_line("a plain row", gh) == "" and gh.args is None


def test_a_failed_read_is_said_not_left_empty():
    line = needs.proofs_line("green proofs run", Gh(None, "gh did not answer"))
    assert "NOT READ" in line and "gh did not answer" in line and "need: run N" in line
