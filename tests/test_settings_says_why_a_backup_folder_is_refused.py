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
                         + ([] if os.name == "nt" else [r"\\nas\mate"]))
def test_a_path_that_is_not_full_says_so(client, folder):
    t = i18n.get_t(db_reader.get_language())
    html = _save(client, folder)
    assert t("auto_backup_full_path") in html
    assert t("auto_backup_own_folder") not in html
    assert db_reader.get_setting("auto_backup_dir", "") == ""


@pytest.mark.skipif(os.name != "nt", reason="a UNC path is a full path only on Windows")
def test_a_windows_network_path_is_a_full_path_on_windows():
    import auto_backup
    assert auto_backup.refused_folder(r"\\nas\mate") != auto_backup.REFUSED_NOT_FULL


@pytest.mark.parametrize("lang", ["en", "it", "fr", "de", "pl", "pt-PT", "nl", "es", "cs", "hr"])
def test_every_language_explains_a_full_path(lang):
    t = i18n.get_t(lang)
    assert t("auto_backup_full_path") != "auto_backup_full_path" and "/data/backup" in t("auto_backup_full_path")
