"""G9.6: no card compiles when it starts, and a built program's card names the recipe that builds it."""
import pytest

from fieldkit.core import settings
from fieldkit.desk import buildcheck, cardcheck, registry
from fieldkit.emerge import recipe as R

RECIPES = ["demo"]


def test_no_public_card_compiles_at_start_or_lacks_its_recipe():
    names = R.available()
    tools = settings.read_file(registry.REGISTRY)["tools"]
    bad = {t["id"]: p for t in tools if not t.get("retired") and (p := buildcheck.problems(t, names))}
    assert bad == {}


@pytest.mark.parametrize("entry", [
    ["cargo", "run", "--release", "--manifest-path", "x/Cargo.toml"],
    ["cargo", "+nightly", "--manifest-path", "x/Cargo.toml", "run"],
    ["go", "run", "./cmd/schema"],
    ["dotnet", "run", "--project", "x.csproj"],
    ["powershell", "-Command", "cd x; cargo run --release"],
])
def test_a_card_that_compiles_at_start_is_refused(entry):
    assert "compiles when it starts" in buildcheck.problems({"entry": entry, "recipe": "demo"}, RECIPES)[0]


@pytest.mark.parametrize("entry", [
    ["python", "-m", "fieldkit", "emerge", "run", "demo"],
    ["cargo", "build", "--release"],
    ["go", "test", "./..."],
    ["cargo-run-helper"],
])
def test_other_commands_pass(entry):
    assert buildcheck.problems({"entry": entry}, RECIPES) == []


@pytest.mark.parametrize("binary", ["${FIELDKIT}/x/target/release/x${EXE}", "C:\\x\\bin\\Release\\x.exe",
                                    "/x/target/x86_64-unknown-linux-gnu/release/x"])
def test_a_built_binary_needs_a_recipe_that_exists(binary):
    assert "no `recipe:`" in buildcheck.problems({"entry": [binary]}, RECIPES)[0]
    assert "is not an emerge recipe" in buildcheck.problems({"entry": [binary], "recipe": "gone"}, RECIPES)[0]
    assert buildcheck.problems({"entry": [binary], "recipe": "demo"}, RECIPES) == []


@pytest.mark.parametrize("source", ["Cargo.toml", "go.mod", "tool.csproj", "helper.cs", "driver.c"])
def test_a_project_folder_of_a_compiled_program_needs_a_recipe(tmp_path, source):
    (tmp_path / source).write_text("x", encoding="utf-8")
    card = {"entry": ["python", "-V"], "path": str(tmp_path)}
    assert "no `recipe:`" in buildcheck.problems(card, RECIPES)[0]
    assert buildcheck.problems(dict(card, recipe="demo"), RECIPES) == []


def test_cards_check_reports_it():
    found, _ = cardcheck.check_card({"entry": ["cargo", "run"], "effects": []})
    assert any("compiles when it starts" in p for p in found)


def test_the_gui_probe_recipe_exists():
    assert "gui-probe" in R.available()
