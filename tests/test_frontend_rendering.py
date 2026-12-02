import asyncio
import os
import subprocess
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from starlette.requests import Request


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def render_home():
    from app.main import app, home

    request = Request(
        {
            "type": "http",
            "app": app,
            "router": app.router,
            "method": "GET",
            "scheme": "http",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [],
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
            "root_path": "",
        }
    )
    response = asyncio.run(home(request))
    return response.status_code, response.body.decode("utf-8")


class PageStructureParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []
        self.inline_scripts = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self.elements.append((tag, attributes))
        if tag == "script" and not attributes.get("src"):
            self.inline_scripts += 1

    def with_attribute(self, name):
        return [attrs for _tag, attrs in self.elements if name in attrs]

    def with_class(self, class_name):
        return [
            attrs
            for _tag, attrs in self.elements
            if class_name in attrs.get("class", "").split()
        ]


class FrontendRenderingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.status_code, cls.html = render_home()
        cls.parser = PageStructureParser()
        cls.parser.feed(cls.html)

    def test_home_renders_six_cards_but_only_educational_is_operational(self):
        operational_filters = self.parser.with_attribute("data-filter-name")
        filter_cards = self.parser.with_class("filter-card")
        unavailable_cards = self.parser.with_class("unavailable-filter-card")

        self.assertEqual(self.status_code, 200)
        self.assertEqual(len(filter_cards), 6)
        self.assertEqual(len(operational_filters), 1)
        self.assertEqual(operational_filters[0]["data-filter-name"], "Educacional")
        self.assertEqual(operational_filters[0]["data-filter-enabled"], "true")
        self.assertEqual(operational_filters[0]["data-filter-weight"], "1.0")
        self.assertEqual(len(unavailable_cards), 5)
        self.assertTrue(
            all(card.get("aria-disabled") == "true" for card in unavailable_cards)
        )
        self.assertFalse(
            any(
                tag == "input" and attrs.get("type") == "range"
                for tag, attrs in self.parser.elements
            )
        )
        self.assertFalse(self.parser.with_class("filter-enabled"))
        self.assertIn("Filtros de Segurança e Análise", self.html)
        for title in (
            "Conteúdo Educacional",
            "Duração",
            "Toxicidade",
            "Linguagem Imprópria",
            "Sentimento",
            "Faixa Etária",
        ):
            with self.subTest(title=title):
                self.assertIn(title, self.html)
        self.assertEqual(self.html.count("Não habilitado"), 5)
        self.assertIn("Busca Educacional de Vídeos Infantis", self.html)

    def test_filter_grid_declares_one_two_and_three_column_breakpoints(self):
        styles = (PROJECT_ROOT / "app" / "static" / "css" / "styles.css").read_text(
            encoding="utf-8"
        )

        self.assertRegex(
            styles,
            r"\.filter-cards-grid\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\);",
        )
        self.assertRegex(
            styles,
            r"@media\s*\(min-width:\s*640px\)[\s\S]*?\.filter-cards-grid\s*\{[^}]*repeat\(2,",
        )
        self.assertRegex(
            styles,
            r"@media\s*\(min-width:\s*1024px\)[\s\S]*?\.filter-cards-grid\s*\{[^}]*repeat\(3,",
        )

    def test_video_template_contains_structured_educational_result_regions(self):
        template_ids = [
            attrs.get("id")
            for tag, attrs in self.parser.elements
            if tag == "template"
        ]

        self.assertIn("video-card-template", template_ids)
        for class_name in (
            "educational-badge",
            "educational-unavailable-message",
            "analysis-toggle",
            "analysis-details",
            "educational-global-score",
            "educational-counts",
            "educational-strategy",
            "educational-region-scores",
            "educational-sentences",
            "educational-method-note",
            "educational-scope-note",
        ):
            with self.subTest(class_name=class_name):
                self.assertTrue(self.parser.with_class(class_name))
        self.assertFalse(self.parser.with_class("video-score"))
        self.assertFalse(self.parser.with_class("educational-analysis"))

        cards = self.parser.with_class("video-card")
        self.assertEqual(len(cards), 1)
        self.assertTrue(
            any(
                tag == "article" and "video-card" in attrs.get("class", "").split()
                for tag, attrs in self.parser.elements
            )
        )
        toggles = self.parser.with_class("analysis-toggle")
        self.assertEqual(toggles[0].get("type"), "button")
        self.assertEqual(toggles[0].get("aria-expanded"), "false")
        details = self.parser.with_class("analysis-details")
        self.assertEqual(
            details[0].get("aria-label"),
            "Detalhes da análise educacional",
        )

    def test_compact_result_styles_include_accessible_contrast_and_target_size(self):
        styles = (PROJECT_ROOT / "app" / "static" / "css" / "styles.css").read_text(
            encoding="utf-8"
        )

        self.assertRegex(
            styles,
            r"\.score-band-low\s*\{[^}]*background:\s*#b91c1c;",
        )
        self.assertRegex(
            styles,
            r"\.score-band-medium\s*\{[^}]*background:\s*#facc15;",
        )
        self.assertRegex(
            styles,
            r"\.score-band-high\s*\{[^}]*background:\s*#15803d;",
        )
        self.assertRegex(
            styles,
            r"\.analysis-toggle\s*\{[^}]*min-height:\s*2rem;",
        )
        self.assertRegex(
            styles,
            r"\.educational-scope-note\s*\{[^}]*color:\s*#475569;",
        )

    def test_page_has_one_external_main_script_and_no_inline_initialization(self):
        main_scripts = [
            attrs["src"]
            for tag, attrs in self.parser.elements
            if tag == "script" and attrs.get("src", "").endswith("/js/main.js")
        ]

        self.assertEqual(len(main_scripts), 1)
        self.assertEqual(self.parser.inline_scripts, 0)

    def test_diagnostic_export_controls_are_rendered_only_when_enabled(self):
        from app import main

        self.assertNotIn('id="export-evidence-toggle"', self.html)
        self.assertNotIn('id="evidence-export-status"', self.html)
        with patch.object(
            main,
            "settings",
            SimpleNamespace(EVIDENCE_EXPORT_ENABLED=True),
        ):
            status_code, enabled_html = render_home()

        self.assertEqual(status_code, 200)
        self.assertIn('id="export-evidence-toggle"', enabled_html)
        self.assertIn('id="evidence-export-status"', enabled_html)
        self.assertIn('type="checkbox"', enabled_html)

    def test_frontend_requests_and_displays_export_evidence_only_in_diagnostic_mode(self):
        script = (PROJECT_ROOT / "app" / "static" / "js" / "main.js").read_text(
            encoding="utf-8"
        )

        self.assertIn("export_evidence", script)
        self.assertIn("export-evidence-toggle", script)
        self.assertIn("evidence-export-status", script)
        self.assertIn("execution_id", script)

    def test_home_render_does_not_load_models_or_access_youtube(self):
        script = r'''
from unittest.mock import patch
import asyncio
import sys
from starlette.requests import Request

with patch(
    "transformers.AutoModelForSequenceClassification.from_pretrained",
    side_effect=AssertionError("modelo carregado"),
), patch(
    "transformers.AutoTokenizer.from_pretrained",
    side_effect=AssertionError("tokenizador carregado"),
), patch(
    "huggingface_hub.login",
    side_effect=AssertionError("autenticação externa"),
):
    from app.main import app, filter_manager, home
    request = Request({
        "type": "http", "app": app, "router": app.router,
        "method": "GET", "scheme": "http",
        "path": "/", "raw_path": b"/", "query_string": b"", "headers": [],
        "client": ("testclient", 50000), "server": ("testserver", 80),
        "root_path": "",
    })
    response = asyncio.run(home(request))
    assert response.status_code == 200
    assert b"Educacional" in response.body
    assert list(filter_manager.get_all_filters()) == ["Educacional"]
    assert "app.core.youtube" not in sys.modules
print("frontend-render-ok")
'''
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["YOUTUBE_API_KEY"] = ""
        environment["HUGGINGFACE_HUB_TOKEN"] = ""

        completed = subprocess.run(
            [sys.executable, "-c", script],
            cwd=PROJECT_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("frontend-render-ok", completed.stdout)


if __name__ == "__main__":
    unittest.main()
