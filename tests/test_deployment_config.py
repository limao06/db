"""Regression coverage for deployment-specific application behaviour."""

import importlib
import os
import stat
import tempfile
import unittest
from unittest.mock import patch


class DeploymentConfigTest(unittest.TestCase):
    def test_data_directory_is_persistent_and_config_writes_are_private(self):
        import core.config as config

        original_data_dir = os.environ.get("APP_DATA_DIR")
        with tempfile.TemporaryDirectory() as data_dir:
            os.environ["APP_DATA_DIR"] = data_dir
            config = importlib.reload(config)
            payload = {"api_keys": {"deepseek": "test-key"}}
            config.save_config(payload)

            self.assertEqual(config.load_config(), payload)
            self.assertEqual(stat.S_IMODE(os.stat(config.CONFIG_PATH).st_mode), 0o600)
            self.assertTrue(os.path.isdir(config.UPLOAD_DIR))
            self.assertTrue(os.path.isdir(config.OUTPUT_DIR))
            self.assertTrue(os.path.isdir(config.ANALYSIS_MEDIA_DIR))

        if original_data_dir is None:
            os.environ.pop("APP_DATA_DIR", None)
        else:
            os.environ["APP_DATA_DIR"] = original_data_dir
        importlib.reload(config)

    def test_health_endpoint_returns_only_liveness_status(self):
        from app import app

        response = app.test_client().get("/healthz")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok"})

    def test_gitignore_excludes_generated_analysis_media_cache(self):
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root_dir, ".gitignore"), encoding="utf-8") as handle:
            ignored_paths = {line.strip() for line in handle if line.strip() and not line.startswith("#")}

        self.assertIn("analysis_media/", ignored_paths)

    def test_application_start_runs_analysis_media_cleanup(self):
        import app as application

        with patch("app.cleanup_analysis_media") as cleanup:
            application.create_app()

        cleanup.assert_called_once_with()
