"""Settings says in the card itself that a port was not saved, and that changed backup settings have to be."""
from test_a_refusal_says_why_in_a_browser import browser, mate, page  # noqa: F401  (fixtures)


def _card(page, mate, field):  # noqa: F811
    page.goto(f"{mate.url}/settings", wait_until="networkidle")
    page.errors.clear()             # a card drawn open calls its script before a slowly read page has it
    card = page.locator("details", has=page.locator(f"[name={field}]")).last
    if not card.evaluate("e => e.open"):
        card.locator("summary").first.click()
    return card


def test_a_port_that_is_not_one(page, mate):  # noqa: F811
    card = _card(page, mate, "mqtt_port")
    card.locator("[name=mqtt_enabled]").check()
    card.locator("[name=mqtt_port]").fill("1883a")
    card.locator("button[type=submit]").click()
    page.locator("#mqtt-feedback").get_by_text("the port is a number from 1 to 65535").wait_for(timeout=5000)
    assert card.locator("[name=mqtt_port]").input_value() == "1883a"
    assert page.locator(".lm-load-error").count() == 0 and page.errors == []


def test_back_up_now_with_a_folder_just_typed(page, mate, tmp_path):  # noqa: F811
    card = _card(page, mate, "auto_backup_dir")
    card.locator("[name=auto_backup_dir]").fill(str(tmp_path / "new"))
    card.get_by_text("Back up now").click()
    page.locator("#auto-backup-status").get_by_text("Save them first.").wait_for(timeout=5000)
    assert not (tmp_path / "new").exists() and page.errors == []
