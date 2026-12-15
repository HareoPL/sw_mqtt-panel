"""Testy statyczne i integracyjne plików strony panel/static/ oraz nagłówków HTTP."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from panel.app.adapters.event_hub import EventHub
from panel.app.api.http import create_app
from panel.app.api.main import DEFAULT_STATIC_DIR
from panel.app.domain.panel import PanelService
from panel.tests.fakes import FakeBrokerPort, fixed_clock, load_real_contract

PANEL_DIR = Path(__file__).resolve().parents[1]
STATIC_DIR = DEFAULT_STATIC_DIR
README_PATH = PANEL_DIR / "README.md"
PACKAGE_JSON_PATH = PANEL_DIR / "package.json"

EXPECTED_STATIC_FILES = {"index.html", "style.css", "model.js", "app.js", "main.js"}
EXPECTED_CACHE_CONTROL = "no-cache"
EXPECTED_CSP = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "base-uri 'none'; "
    "form-action 'none'; "
    "frame-ancestors 'none'"
)

FORBIDDEN_UNSAFE_DOM_RE = re.compile(
    r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|https?://"
)
FORBIDDEN_MQTT_KNOWLEDGE_RE = re.compile(r"iot\b|led/|/status|sim-01|topics\.json")
API_ROUTE_RE = re.compile(r"/api/[a-z0-9_-]+")
APP_ID_RE = re.compile(r'requireElement\(\s*doc\s*,\s*"([^"]+)"\s*\)|getElementById\(\s*"([^"]+)"\s*\)')


class _IndexHtmlInspector(HTMLParser):
    """Zbiera id elementów oraz wykrywa zakazany kod i style w treści index.html."""

    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.inline_violations: list[str] = []
        self._in_script = False
        self._in_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        element_id = attr_map.get("id")
        if element_id is not None:
            self.ids.append(element_id)

        if tag == "style":
            self._in_style = True
            self.inline_violations.append("<style>")
        if tag == "script":
            self._in_script = True
            if not attr_map.get("src"):
                self.inline_violations.append("<script> bez src")

        for name, _ in attrs:
            lower = name.lower()
            if lower == "style":
                self.inline_violations.append(f"atrybut style na <{tag}>")
            if lower.startswith("on"):
                self.inline_violations.append(f"atrybut {name} na <{tag}>")

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._in_script = False
        if tag == "style":
            self._in_style = False

    def handle_data(self, data: str) -> None:
        if self._in_script and data.strip():
            self.inline_violations.append("kod wewnątrz <script>")
        if self._in_style and data.strip():
            self.inline_violations.append("CSS wewnątrz <style>")


def _make_static_client() -> TestClient:
    contract = load_real_contract("sim-01")
    broker = FakeBrokerPort(connected=True)
    event_hub = EventHub()
    panel = PanelService(contract=contract, broker=broker, events=event_hub, clock=fixed_clock())
    app = create_app(panel, event_hub, static_dir=STATIC_DIR)
    return TestClient(app)


def test_static_dir_contains_exact_expected_files_and_package_json_is_minimal() -> None:
    actual_files = {entry.name for entry in STATIC_DIR.iterdir() if entry.is_file()}
    assert actual_files == EXPECTED_STATIC_FILES

    package_data = json.loads(PACKAGE_JSON_PATH.read_text(encoding="utf-8"))
    assert package_data == {"private": True, "type": "module"}


@pytest.mark.parametrize(
    ("url_path", "expected_media_type"),
    [
        ("/", "text/html"),
        ("/index.html", "text/html"),
        ("/style.css", "text/css"),
        ("/model.js", "javascript"),
        ("/app.js", "javascript"),
        ("/main.js", "javascript"),
    ],
)
def test_static_files_return_200_and_304_with_cache_control_and_csp_headers(
    url_path: str,
    expected_media_type: str,
) -> None:
    client = _make_static_client()

    first = client.get(url_path)
    assert first.status_code == 200
    assert expected_media_type in first.headers["content-type"]
    assert first.headers.get("cache-control") == EXPECTED_CACHE_CONTROL
    assert first.headers.get("content-security-policy") == EXPECTED_CSP
    assert "etag" in first.headers

    not_modified = client.get(url_path, headers={"If-None-Match": first.headers["etag"]})
    assert not_modified.status_code == 304
    assert not_modified.headers.get("cache-control") == EXPECTED_CACHE_CONTROL
    assert not_modified.headers.get("content-security-policy") == EXPECTED_CSP


def test_package_json_is_not_served_and_api_routes_keep_existing_headers() -> None:
    client = _make_static_client()

    assert client.get("/package.json").status_code == 404

    api_response = client.post("/api/led", json={"state": "ON"})
    assert api_response.status_code == 202
    assert "content-security-policy" not in api_response.headers


def test_index_html_has_no_inline_code_or_styles_and_exact_id_parity_with_app_js() -> None:
    html_text = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    inspector = _IndexHtmlInspector()
    inspector.feed(html_text)

    assert inspector.inline_violations == []
    assert len(inspector.ids) == len(set(inspector.ids))

    app_text = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    app_ids = {m.group(1) or m.group(2) for m in APP_ID_RE.finditer(app_text)}

    assert set(inspector.ids) == app_ids
    assert len(app_ids) > 0


def test_static_files_have_no_unsafe_dom_external_urls_or_mqtt_knowledge() -> None:
    for file_path in sorted(STATIC_DIR.iterdir()):
        content = file_path.read_text(encoding="utf-8")
        assert FORBIDDEN_UNSAFE_DOM_RE.search(content) is None, f"Zakazany wzorzec DOM/URL w {file_path.name}"
        assert FORBIDDEN_MQTT_KNOWLEDGE_RE.search(content) is None, f"Wiedza MQTT w {file_path.name}"


def test_api_routes_in_static_files_match_panel_readme() -> None:
    readme_text = README_PATH.read_text(encoding="utf-8")
    documented_routes = set(API_ROUTE_RE.findall(readme_text))

    used_routes: set[str] = set()
    for file_path in sorted(STATIC_DIR.iterdir()):
        used_routes.update(API_ROUTE_RE.findall(file_path.read_text(encoding="utf-8")))

    assert used_routes == {"/api/events", "/api/led", "/api/publish"}
    assert used_routes.issubset(documented_routes)
