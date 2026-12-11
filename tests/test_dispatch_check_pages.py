from fieldkit.method import dispatch as d


def test_a_red_shard_on_the_second_page_is_seen():
    required = ["test (ubuntu-latest)"]
    first = [{"name": f"job {i}", "status": "completed", "conclusion": "success"} for i in range(99)]
    first.append({"name": required[0], "status": "completed", "conclusion": "success"})
    second = [{"name": "shard (ubuntu-latest, 8)", "status": "completed", "conclusion": "failure"}]

    class Client:
        def get(self, path, params):
            return 200, {"check_runs": {1: first, 2: second}.get(params.get("page", 1), [])}, {}

    gh = d.GH(".", slug="o/r", client=Client(), writer=object())
    assert d.verdict(gh.check_runs("abc"), required) == "red"
