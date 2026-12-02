import io
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from app.core import logging as logging_config


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class LoggingSecurityTests(unittest.TestCase):
    def setUp(self):
        self.root_logger = logging.getLogger()
        self.previous_handlers = list(self.root_logger.handlers)
        self.previous_level = self.root_logger.level
        self.external_levels = {
            name: logging.getLogger(name).level
            for name in (
                "googleapiclient",
                "googleapiclient.discovery",
                "httplib2",
                "urllib3",
                "requests",
            )
        }

    def tearDown(self):
        for handler in list(self.root_logger.handlers):
            self.root_logger.removeHandler(handler)
            handler.close()
        for handler in self.previous_handlers:
            self.root_logger.addHandler(handler)
        self.root_logger.setLevel(self.previous_level)
        for name, level in self.external_levels.items():
            logging.getLogger(name).setLevel(level)

    def _close_current_handlers(self):
        for handler in list(self.root_logger.handlers):
            self.root_logger.removeHandler(handler)
            handler.close()

    def test_console_file_and_traceback_redact_fake_credentials(self):
        fake_query_secret = "fake-query-secret-123"
        fake_bearer_secret = "fake-bearer-secret-456"
        fake_header_secret = "fake-header-secret-789"
        output = io.StringIO()
        previous_directory = Path.cwd()

        with tempfile.TemporaryDirectory() as temporary_directory:
            try:
                os.chdir(temporary_directory)
                with redirect_stdout(output):
                    logging_config.setup_logging()
                    logger = logging.getLogger("app.security-test")
                    logger.warning(
                        "GET https://example.invalid/data?part=x&key=%s "
                        "Authorization: Bearer %s",
                        fake_query_secret,
                        fake_bearer_secret,
                    )
                    try:
                        raise RuntimeError(
                            f"X-API-Key: {fake_header_secret}"
                        )
                    except RuntimeError:
                        logger.exception("Falha externa controlada")
                    for handler in logging.getLogger().handlers:
                        handler.flush()
                file_output = Path("logs/app.log").read_text(encoding="utf-8")
                self._close_current_handlers()
            finally:
                os.chdir(previous_directory)

        combined = output.getvalue() + file_output
        for secret in (
            fake_query_secret,
            fake_bearer_secret,
            fake_header_secret,
        ):
            self.assertNotIn(secret, combined)
        self.assertIn("[REDACTED]", combined)

    def test_external_http_loggers_are_not_left_at_debug(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            previous_directory = Path.cwd()
            try:
                os.chdir(temporary_directory)
                with redirect_stdout(io.StringIO()):
                    logging_config.setup_logging()
                self._close_current_handlers()
            finally:
                os.chdir(previous_directory)

        for name in self.external_levels:
            self.assertGreaterEqual(logging.getLogger(name).level, logging.WARNING)
        self.assertGreaterEqual(logging.getLogger().level, logging.INFO)

    def test_redactor_covers_structured_headers_tokens_and_url_userinfo(self):
        secrets = (
            "fake-json-bearer",
            "fake-cookie-value",
            "fake-user",
            "fake-password",
            "fake-plain-token",
            "fake-refresh-token",
        )
        message = (
            'headers={"Authorization": "Bearer fake-json-bearer", '
            "'Cookie': 'sid=fake-cookie-value'} "
            "https://fake-user:fake-password@example.invalid/path "
            "token=fake-plain-token "
            "https://example.invalid/refresh?refresh_token=fake-refresh-token"
        )

        sanitized = logging_config.redact_sensitive_data(message)

        for secret in secrets:
            self.assertNotIn(secret, sanitized)
        self.assertGreaterEqual(sanitized.count("[REDACTED]"), 5)

    def test_log_sanitizer_rewrites_in_place_without_secret_backup(self):
        fake_secret = "fake-existing-secret-123"
        sanitizer = getattr(
            logging_config,
            "sanitize_log_file",
            lambda path: None,
        )

        with tempfile.TemporaryDirectory() as temporary_directory:
            log_path = Path(temporary_directory, "app.log")
            log_path.write_text(
                "GET https://example.invalid/api?key=" + fake_secret + "\n",
                encoding="utf-8",
            )

            sanitizer(log_path)

            contents = log_path.read_text(encoding="utf-8")
            siblings = list(log_path.parent.iterdir())

        self.assertNotIn(fake_secret, contents)
        self.assertIn("key=[REDACTED]", contents)
        self.assertEqual([path.name for path in siblings], ["app.log"])

    def test_backend_does_not_call_duplicate_basic_config(self):
        script = """
from unittest.mock import patch

with patch(
    'logging.basicConfig',
    side_effect=AssertionError('configuração duplicada'),
):
    import app.main
print('single-logging-configuration')
"""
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
        self.assertIn("single-logging-configuration", completed.stdout)


if __name__ == "__main__":
    unittest.main()
