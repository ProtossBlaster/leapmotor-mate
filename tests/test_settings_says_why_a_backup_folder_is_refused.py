"""Settings says why a backup folder is refused, and each refusal has its own reason.

Inside Mate's installation the backup would land where the web page serves files, so it and the
key could be downloaded. The data folder is not served: there the key would be copied over itself
and the backups would sit beside the database they are meant to survive. One message for both
told the data-folder case a reason that is not true for it.
"""
import os

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("httpx", reason="Starlette TestClient needs httpx")

import db as D
import db_reader
import i18n
import main
from starlette.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    D.Database(str(tmp_path / "p.db")).close()
    monkeypatch.setattr(db_reader, "DB_PATH", str(tmp_path / "p.db"))
    return TestClient(main.app)


def _save(client, folder):
    return client.post("/api/settings/auto-backup",
                       data={"auto_backup_enabled": "1", "auto_backup_dir": folder}).text


def test_a_folder_in_the_installation_is_refused_as_downloadable(client):
    t = i18n.get_t(db_reader.get_language())
    static = os.path.join(main._auto_backup_module()._INSTALL_DIR, "web", "static")
    html = _save(client, static)
    assert t("auto_backup_own_folder") in html
    assert t("auto_backup_data_folder") not in html


def test_the_data_folder_is_refused_for_its_own_reason(client, tmp_path):
    t = i18n.get_t(db_reader.get_language())
    html = _save(client, str(tmp_path))
    assert t("auto_backup_data_folder") in html
    assert t("auto_backup_own_folder") not in html
    assert db_reader.get_setting("auto_backup_dir", "") == ""


def test_a_folder_inside_the_data_folder_is_saved(client, tmp_path):
    _save(client, str(tmp_path / "backup"))
    assert db_reader.get_setting("auto_backup_dir", "") == str(tmp_path / "backup")


def test_a_refused_folder_does_not_keep_the_backup_switched_on(client, tmp_path):
    """The whole form was refused, the switch with it, and the daily backup went on."""
    t = i18n.get_t(db_reader.get_language())
    _save(client, str(tmp_path / "backup"))
    html = client.post("/api/settings/auto-backup", data={"auto_backup_dir": "nas/mate", "auto_backup_keep": "3"}).text
    assert t("retention_saved") in html and t("auto_backup_full_path") in html
    assert db_reader.get_setting("auto_backup_enabled") == "0"
    assert (db_reader.get_setting("auto_backup_dir"), db_reader.get_setting("auto_backup_keep")) == (str(tmp_path / "backup"), "14")


def test_back_up_now_asks_to_save_what_was_changed_above_it(client, tmp_path):
    """It went by the saved settings and said nothing: a folder just typed stayed empty, and "✓ Last backup"
    was about the old one."""
    t = i18n.get_t(db_reader.get_language())
    first, second = tmp_path / "first", tmp_path / "second"
    def run(**shown):
        return client.post("/api/auto-backup/run", data={"auto_backup_dir": str(first), "auto_backup_keep": "14", **shown}).text
    assert t("auto_backup_save_first") in run()                                   # typed, never saved
    _save(client, str(first))
    for changed in ({"auto_backup_dir": str(second)}, {"auto_backup_keep": "3"}, {"auto_backup_key": "1"}):
        assert t("auto_backup_save_first") in run(**changed), changed
    assert not first.exists() and not second.exists()
    assert t("auto_backup_save_first") not in run()
    assert len(list(first.glob("*.gz"))) == 1


@pytest.mark.parametrize("lang", ["en", "it", "fr", "de", "pl", "pt-PT", "nl", "es", "cs", "hr"])
def test_every_language_has_both_reasons(lang):
    t = i18n.get_t(lang)
    assert t("auto_backup_own_folder") != "auto_backup_own_folder"
    assert t("auto_backup_data_folder") != "auto_backup_data_folder"
    assert t("auto_backup_own_folder") != t("auto_backup_data_folder")


# #542 (@ikorpershoek): a network path typed as on Windows, or as a URL, is not a path on a Linux
# machine. It was resolved against Mate's working folder, inside the install in Docker and the
# add-on, and refused as "inside Mate's installation" — true of the resolved path, useless to the
# person who typed it. Such a path now gets a message of its own that says what is wrong.

@pytest.mark.parametrize("folder", ["backup", "smb://nas/mate", "nas/share/mate"]
                         + ([] if os.name == "nt" else [r"\\nas\mate", "//nas/mate"]))
def test_a_path_that_is_not_full_says_so(client, folder):
    t = i18n.get_t(db_reader.get_language())
    html = _save(client, folder)
    assert t("auto_backup_full_path") in html
    assert t("auto_backup_own_folder") not in html
    assert db_reader.get_setting("auto_backup_dir", "") == ""


@pytest.mark.parametrize("addon", [False, True])
def test_only_the_add_on_gets_the_add_on_advice(client, monkeypatch, addon):
    monkeypatch.setattr(main.auth, "is_addon", lambda: addon)
    t = i18n.get_t(db_reader.get_language())
    html = _save(client, "smb://nas/mate")
    assert (t("auto_backup_full_path_addon") in html) == addon
    assert (t("auto_backup_full_path") in html) != addon


@pytest.mark.skipif(os.name != "nt", reason="a UNC path is a full path only on Windows")
def test_a_windows_network_path_is_a_full_path_on_windows():
    import auto_backup
    for share in (r"\\nas\mate", "//nas/mate"):
        assert auto_backup.refused_folder(share) != auto_backup.REFUSED_NOT_FULL


@pytest.mark.skipif(os.name == "nt", reason="//nas/share is a network share on Windows")
def test_a_share_with_forward_slashes_is_not_taken_for_a_local_folder():
    """On Linux //nas/mate is the local /nas/mate: the backup was reported as done and stayed
    inside the container."""
    import auto_backup
    assert auto_backup.refused_folder("//nas/mate") == auto_backup.REFUSED_NOT_FULL
    assert auto_backup.refused_folder("/nas/mate") == ""


@pytest.mark.parametrize("lang", ["en", "it", "fr", "de", "pl", "pt-PT", "nl", "es", "cs", "hr"])
def test_every_language_explains_a_full_path(lang):
    t = i18n.get_t(lang)
    everywhere, addon = t("auto_backup_full_path"), t("auto_backup_full_path_addon")
    assert "Windows" in everywhere and "Docker" in everywhere and "Home Assistant" not in everywhere
    assert "/data/backup" in addon and "Home Assistant" in addon


# @ikorpershoek (on #555): the add-on mounted only /data, took /share/Leapmotor, reported the backup as
# done and left it inside the container, where the next update throws it away. In a container a folder
# has to be on something mounted into it.

@pytest.fixture
def container(monkeypatch):
    import auto_backup
    monkeypatch.setenv("MATE_CONTAINER", "1")
    monkeypatch.setattr(auto_backup, "_mount_points", lambda: ["/", "/proc", "/data", "/share"])
    return auto_backup


@pytest.mark.skipif(os.name == "nt", reason="paths of a Linux container")
@pytest.mark.parametrize("folder, kept", [("/data/backup", True), ("/share/Leapmotor", True), ("/share", True),
                                          ("/shared/mate", False), ("/backup", False), ("/media/mate", False),
                                          ("/share/../backup", False)])
def test_a_folder_that_goes_with_the_container_is_refused(container, folder, kept):
    assert container.refused_folder(folder, "/data/mate.db") == ("" if kept else container.REFUSED_NOT_KEPT)


@pytest.mark.skipif(os.name == "nt", reason="paths of a Linux container")
def test_out_of_a_container_every_folder_is_kept(container, monkeypatch):
    monkeypatch.delenv("MATE_CONTAINER")
    assert container.refused_folder("/backup", "/data/mate.db") == ""


def test_the_image_says_it_is_a_container():
    with open(os.path.join(main._auto_backup_module()._INSTALL_DIR, "Dockerfile"), encoding="utf-8") as f:
        assert "\nENV MATE_CONTAINER=1\n" in f.read()


def test_the_mounts_are_read_as_the_kernel_writes_them(tmp_path):
    """By the list, not by comparing disks: where Docker keeps its containers in plain folders (the vfs
    driver) a mounted folder and the container's own are on one disk."""
    import auto_backup
    table = tmp_path / "mountinfo"
    table.write_text("1 0 0:50 / / rw,relatime - overlay overlay rw\n"
                     "2 1 8:1 /srv/a /data rw - ext4 /dev/sda1 rw\n"
                     "3 1 0:61 / /share/My\\040NAS rw shared:7 - cifs //nas/mate rw\n")
    assert auto_backup._mount_points(str(table)) == ["/", "/data", "/share/My NAS"]


@pytest.mark.skipif(os.name == "nt", reason="paths of a Linux container")
@pytest.mark.parametrize("addon", [False, True])
def test_settings_does_not_save_a_folder_that_goes_with_the_container(client, container, monkeypatch, addon):
    monkeypatch.setattr(main.auth, "is_addon", lambda: addon)
    t = i18n.get_t(db_reader.get_language())
    html = _save(client, "/backup")
    assert t("auto_backup_not_kept_addon" if addon else "auto_backup_not_kept") in html
    assert db_reader.get_setting("auto_backup_dir", "") == ""


@pytest.mark.skipif(os.name == "nt", reason="paths of a Linux container")
def test_a_folder_saved_before_is_refused_at_the_next_run_and_the_card_says_why(client, container, tmp_path):
    """5.13.0 and 5.14.0 saved it. The run writes nothing, and the card gives the reason in the page's language."""
    lost = tmp_path / "container" / "backup"
    db_reader.set_setting("language", "it")
    db_reader.set_setting("auto_backup_dir", str(lost))
    try:
        html = client.post("/api/auto-backup/run").text
    finally:
        db_reader.set_setting("language", "en")      # the language is remembered for the whole process
    assert i18n.get_t("it")("auto_backup_not_kept") in html and "✓" not in html
    assert not lost.exists()


@pytest.mark.parametrize("lang", ["en", "it", "fr", "de", "pl", "pt-PT", "nl", "es", "cs", "hr"])
def test_every_language_names_both_folders_of_the_add_on(lang):
    t = i18n.get_t(lang)
    for key in ("auto_backup_dir_hint_addon", "auto_backup_full_path_addon", "auto_backup_not_kept_addon"):
        assert "/data" in t(key) and "/share" in t(key), key
        assert "<" not in t(key), key            # Settings puts these in the page as they are
    assert "/backup" in t("auto_backup_not_kept") and "/share" not in t("auto_backup_not_kept")
