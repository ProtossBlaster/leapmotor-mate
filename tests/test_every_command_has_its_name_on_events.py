"""Events lists each command sent to the car by name. The name is the `command_client` function
that sent it (`execute` reads its caller), looked up as `events_cmd_<function>`. A command without
that label shows up as a command with no name, as the sunshade's percent move (`set_sunshade`) did
when it arrived. This keeps every sending function labelled in every language."""
import ast
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
LANGS = ("en", "it", "fr", "de", "pl", "pt-PT", "nl", "es", "cs", "hr")


def _senders() -> list[str]:
    tree = ast.parse((ROOT / "web" / "command_client.py").read_text(encoding="utf-8"))
    return [n.name for n in tree.body if isinstance(n, ast.FunctionDef) and any(
        isinstance(c, ast.Attribute) and c.attr == "execute"
        and isinstance(c.value, ast.Name) and c.value.id == "_session" for c in ast.walk(n))]


@pytest.mark.parametrize("lang", LANGS)
def test_every_command_sent_has_a_label(lang):
    import db_reader
    labels = json.loads((ROOT / "web" / "locales" / f"{lang}.json").read_text(encoding="utf-8"))["translations"]
    missing = [f for f in _senders()
               if f"events_cmd_{db_reader.EVENT_COMMAND_ALIASES.get(f, f)}" not in labels]
    assert not missing, f"{lang}: no events_cmd_ label for {missing}"
    assert "set_sunshade" in _senders()
