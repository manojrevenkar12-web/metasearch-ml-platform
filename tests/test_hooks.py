import importlib.util

from .conftest import ROOT

spec = importlib.util.spec_from_file_location("guard", ROOT / "tools" / "hooks" / "guard.py")
assert spec and spec.loader
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def edit(path: str, text: str = "x = 1", old: str = "") -> dict:
    return {"tool_name": "Edit", "tool_input": {"file_path": str(ROOT / path), "new_string": text, "old_string": old}}


def test_generated_and_frozen_files_are_blocked():
    assert "generated" in guard.check(edit("README.md"))
    assert "generated" in guard.check(edit("dags/fare_advice.py"))
    assert "held-out record" in guard.check(edit("results/heldout.lock"))


def test_serving_cannot_read_the_outcome():
    assert "outcome" in guard.check(edit("src/msp/serving/app.py", "y = W.wait_better[idx]"))
    assert guard.check(edit("src/msp/serving/app.py", "y = 1")) is None


def test_heldout_and_network_commands_are_blocked():
    assert guard.check({"tool_name": "Bash", "tool_input": {"command": "uv run msp heldout"}})
    assert guard.check({"tool_name": "Bash", "tool_input": {"command": "curl https://example.com"}})
    assert guard.check({"tool_name": "Bash", "tool_input": {"command": "curl -s localhost:8080/healthz"}}) is None
