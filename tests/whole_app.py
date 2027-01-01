"""The whole web app on the demo's database, for the tests that go through every page of it.

What there is to go through is found, not listed: the pages from the routes and from the links and the blocks the
pages load, the fields of the forms from the templates and the code that reads them. A new page is covered the day
it is added.
"""
import html
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from html.parser import HTMLParser

ROOT = pathlib.Path(__file__).resolve().parent.parent
_seeded = None                                               # a TemporaryDirectory, gone with the process

# Files, pictures and the pages that ask the network; none of them is a page of the app.
NOT_A_PAGE = re.compile(r"export|logout|bundle|\.csv$|\.gpx|openapi|^/docs|^/redoc|/api/nav/|car-picture|/api/research")


def demo(tmp_path, range_extender=False):
    """A copy of the demo's database, seeded once per process, with the outside temperatures the lookups add to a real
    one, so that no page sets them off. As a range-extender, the car has a tank and every other trip ran the generator."""
    global _seeded
    if _seeded is None:
        _seeded = tempfile.TemporaryDirectory(prefix="mate-demo-")
        subprocess.run([sys.executable, str(ROOT / "poller" / "seed_demo.py")],
                       env={**os.environ, "DB_PATH": f"{_seeded.name}/demo.db"}, check=True, capture_output=True)
    path = tmp_path / "whole_app.db"
    shutil.copyfile(f"{_seeded.name}/demo.db", path)
    con = sqlite3.connect(path)
    con.execute("UPDATE trips SET outside_temp_start_c = 2 + id % 23, outside_temp_end_c = 4 + id % 23, "
                "elev_done = 1")
    # The tunables as saving the Advanced card stores them, the noise floor above some of the demo's parks.
    con.executemany("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    [("vampire_min_drop_pct", "1.5"), ("vampire_min_hours", "1.0"), ("charge_dc_min_kw", "12.5"),
                     ("soh_temp_min_c", "15.0")])
    if range_extender:
        con.execute("UPDATE vehicles SET car_type = 'C10'")
        con.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('is_reev', '1')")
        con.execute("UPDATE positions SET fuel_level_pct = 60, fuel_liters = 28.5, fuel_range_km = 500, combined_range_km = 800")
        con.execute("UPDATE trips SET fuel_start_pct = 60, fuel_start_l = 28.5, fuel_end_pct = 60 - 4 * (id % 2), "
                    "fuel_end_l = 28.5 - 1.9 * (id % 2)")
    con.commit()
    con.close()
    return str(path)


def web(path, monkeypatch, lang="en", **settings):
    """The app on the database at `path`, with nothing behind it: no cloud, no Home Assistant."""
    import db_reader
    import main
    from starlette.testclient import TestClient
    for var in ("MATE_AUTH_PASSWORD", "SUPERVISOR_TOKEN", "HASSIO_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    for name, value in {"language": lang, "demo_mode": "0", **settings}.items():
        db_reader.set_setting(name, value)
    for cache in ("_period_cache",):
        getattr(main, cache, {}).clear()
    return TestClient(main.app, raise_server_exceptions=False)


def pages(client, per_shape=2):
    """{address: response} of every page and block reached from the routes, the links and the blocks pages load.
    Of the addresses that differ only in their numbers or in what is asked of them, the first `per_shape`."""
    todo = [r.path for r in client.app.routes if "GET" in (getattr(r, "methods", None) or ()) and "{" not in r.path]
    got, shapes = {}, {}
    while todo:
        address = todo.pop(0)
        shape = re.sub(r"=[^&]*", "=", re.sub(r"\d+", "#", address))
        if address in got or NOT_A_PAGE.search(address) or shapes.get(shape, 0) >= per_shape:
            continue
        shapes[shape] = shapes.get(shape, 0) + 1
        got[address] = answer = client.get(address, follow_redirects=False)
        if "html" in answer.headers.get("content-type", ""):
            for link in re.findall(r'(?:href|hx-get)="([^"]+)"', answer.text):
                link = " ".join(html.unescape(link).split()).split("#")[0]
                if link.startswith("?"):
                    link = address.split("?")[0] + link
                if link and not re.match(r"[a-z]+:|//|/?static/", link):        # <base href> makes the rest start at /
                    todo.append("/" + link.lstrip("./"))
    assert len(got) > 60, f"only {len(got)} pages were reached: does the crawl still find the links?"
    return got


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.words, self.tags, self.silent = [], set(), 0

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.silent += tag in ("script", "style")
        self.words += [v for k, v in attrs if k in ("data-tip", "title", "aria-label") and v]

    def handle_endtag(self, tag):
        self.silent -= tag in ("script", "style")

    def handle_data(self, data):
        if not self.silent and data.strip():
            self.words.append(" ".join(data.split()))


def crashed(answer):
    """A page that failed, not one that says a schedule could not be read: nothing here answers for the cloud."""
    return answer.status_code >= 500 and not (answer.status_code == 503 and answer.text == '{"error":"unreadable"}')


def read(markup):
    """What a reader gets of a page: `.words`, tips included and scripts not, and its `.tags`."""
    r = _Reader()
    r.feed(markup)
    return r


def form_fields():
    """The name of every field a form sends or a route reads."""
    names = set()
    for template in (ROOT / "web" / "templates").rglob("*.html"):
        names |= set(re.findall(r'name="([a-z][a-z0-9_]*)"', template.read_text(encoding="utf-8")))
    source = (ROOT / "web" / "main.py").read_text(encoding="utf-8")
    names |= set(re.findall(r'form\.get(?:list)?\("([a-z0-9_]+)"', source))
    names |= set(re.findall(r"(\w+): [^,=)]*= (?:Form|Query)\(", source))
    assert len(names) > 100, f"only {len(names)} form fields found"
    return names
