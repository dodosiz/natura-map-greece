import json
import sqlite3
import sys
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "etl"))
from natura_etl.load import SCHEMA  # noqa: E402  (reuse the ETL schema as the contract)


def _poly(x):
    return json.dumps({"type": "Polygon", "coordinates": [[[x, 38], [x + 1, 38], [x + 1, 39], [x, 39], [x, 38]]]})


@pytest.fixture()
def client(tmp_path, monkeypatch):
    path = tmp_path / "t.db"
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    rows = [("GR1", "SCI", "Alpha", 10.0, "R1", 22), ("GR2", "SPA", "Beta", 50.0, "R2", 24),
            ("GR3", "SCISPA", None, 5.0, "R1", 26)]
    for code, typ, name, area, region, x in rows:
        con.execute(
            "INSERT INTO sites (sitecode, sitetype, name_en, area_km2, region_primary, centroid_lon, centroid_lat,"
            " min_lon, min_lat, max_lon, max_lat, geom_simplified, geom_full) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (code, typ, name, area, region, x + .5, 38.5, x, 38, x + 1, 39, _poly(x), _poly(x)))
        con.execute("INSERT INTO site_regions VALUES (?,?,?)", (code, region, area))
    con.execute("INSERT INTO regions (name, name_el, name_en, area_km2, protected_km2, protected_pct, n_sites, geometry) "
                "VALUES ('R1', 'Περιφέρεια 1', 'Region 1', 100, 15, 15, 2, ?)", (_poly(22),))
    con.execute("INSERT INTO stats VALUES ('network_km2', 65)")
    con.execute("INSERT INTO etl_runs (finished_at, source, n_sites, n_named, n_regions) VALUES ('now','s',3,2,1)")
    con.commit()
    con.close()
    monkeypatch.setenv("NATURA_DB_PATH", str(path))
    from app.main import app
    return TestClient(app)


def test_sites_geojson(client):
    body = client.get("/api/sites/geojson").json()
    assert body["type"] == "FeatureCollection" and len(body["features"]) == 3
    f = next(x for x in body["features"] if x["id"] == "GR2")
    assert f["geometry"]["type"] == "Polygon"
    assert f["properties"]["sitetype"] == "SPA" and "geom_simplified" not in f["properties"]


def test_removed_endpoints_are_gone(client):
    assert client.get("/api/health").status_code == 404
    assert client.get("/api/sites").status_code == 404
    assert client.get("/api/sites/GR1").status_code == 404


def test_www_redirects_to_canonical_host_and_preserves_url(client):
    response = client.get(
        "/privacy?lang=en",
        headers={"host": "www.natura-map.gr"},
        follow_redirects=False,
    )

    assert response.status_code == 301
    assert response.headers["location"] == "https://natura-map.gr/privacy?lang=en"


def test_regions_and_stats(client):
    assert client.get("/api/regions").json()["features"][0]["properties"]["protected_pct"] == 15
    s = client.get("/api/stats").json()
    assert s["total_sites"] == 3 and s["by_type"]["SPA"]["count"] == 1 and s["last_etl_run"]["n_sites"] == 3


class PageHead(HTMLParser):
    def __init__(self):
        super().__init__()
        self.html_attrs = {}
        self.links = {}
        self.meta = {}
        self.title = ""
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "html":
            self.html_attrs = attrs
        if tag == "link" and attrs.get("rel") in ("canonical", "alternate"):
            self.links[(attrs["rel"], attrs.get("hreflang"))] = attrs["href"]
        if tag == "meta" and (attrs.get("name") or attrs.get("property")):
            self.meta[attrs.get("name") or attrs["property"]] = attrs.get("content")
        if tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


@pytest.mark.parametrize("path", ["/", "/privacy", "/imprint"])
@pytest.mark.parametrize("language", ["el", "en"])
def test_initial_html_has_page_and_language_specific_metadata(client, tmp_path, monkeypatch, path, language):
    from app import main

    web = Path(__file__).resolve().parents[2] / "web"
    frontend = tmp_path / "static"
    frontend.mkdir()
    (frontend / "index.html").write_text((web / "index.html").read_text(encoding="utf-8"), encoding="utf-8")
    metadata = (web / "public" / "seo-metadata.json").read_text(encoding="utf-8")
    (frontend / "seo-metadata.json").write_text(metadata, encoding="utf-8")
    monkeypatch.setattr(main, "frontend_dir", frontend)

    response = client.get(path, params={"lang": language, "utm_source": "test"})
    assert response.status_code == 200
    head = PageHead()
    head.feed(response.text)
    expected = json.loads(metadata)[language][path.lstrip("/") or "home"]
    url = f"https://natura-map.gr{path}"
    canonical = url + ("?lang=en" if language == "en" else "")
    assert head.html_attrs["lang"] == language
    assert head.title == expected["title"]
    assert head.meta["description"] == expected["description"]
    assert head.meta["og:url"] == canonical
    assert head.links[("canonical", None)] == canonical
    assert head.links[("alternate", "el")] == url
    assert head.links[("alternate", "en")] == url + "?lang=en"
    assert head.links[("alternate", "x-default")] == url
    assert ('"@type": "WebApplication"' in response.text) == (path == "/")
    if path != "/":
        assert "Χάρτης Natura 2000 στην Ελλάδα</h1>" not in response.text


def test_sitemap_lists_canonical_language_variants():
    sitemap = Path(__file__).resolve().parents[2] / "web" / "public" / "sitemap.xml"
    urls = {node.text for node in ElementTree.parse(sitemap).findall(
        ".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc"
    )}
    assert urls == {
        f"https://natura-map.gr{path}{query}"
        for path in ("/", "/privacy", "/imprint")
        for query in ("", "?lang=en")
    }


def test_missing_db_gives_503(tmp_path, monkeypatch):
    monkeypatch.setenv("NATURA_DB_PATH", str(tmp_path / "absent.db"))
    from app.main import app
    assert TestClient(app).get("/api/stats").status_code == 503
