"""`size find --head N FILE` printed nothing for a single file (2026-12-01): the file's lines are shown."""
from fieldkit.desk import size


def test_a_single_file_shows_its_lines(tmp_path, capsys):
    f = tmp_path / "log.txt"
    f.write_text("one\ntwo\nthree\n", encoding="utf-8")
    for args, want, gone in ((["--head", "2"], "two", "three"), (["--tail", "1"], "three", "two"),
                             (["--lines", "2:2"], "two", "one")):
        assert size.main(["find", *args, str(f)]) == 0
        body = capsys.readouterr().out.split("\n", 1)[1]
        assert want in body and gone not in body, args


def test_the_output_is_bounded_and_binary_is_not_dumped(tmp_path, capsys):
    big, raw = tmp_path / "big.txt", tmp_path / "raw.bin"
    big.write_text("x" * 100 + "\n", encoding="utf-8")
    raw.write_bytes(b"MZ\0\0secret")
    assert size.main(["find", "--head", "5", "--max-bytes", "10", str(big)]) == 0
    assert "truncated at 10 bytes" in capsys.readouterr().out
    assert size.main(["find", "--head", "5", str(raw)]) == 0
    assert "secret" not in capsys.readouterr().out


def test_folders_and_other_filters_stay_with_the_program(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("a", encoding="utf-8")
    assert size.read_files(["find", "--head", "1", str(tmp_path)]) is None
    assert size.read_files(["find", "--grep", "a", "--head", "1", str(f)]) is None
    assert size.read_files(["find", str(f)]) is None
