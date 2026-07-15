import re
import unittest
from pathlib import Path


class AnalysisDomBindingsTest(unittest.TestCase):
    def test_required_analysis_event_targets_exist_in_template(self):
        js = Path("static/analysis.js").read_text(encoding="utf-8")
        html = Path("templates/analysis.html").read_text(encoding="utf-8")
        template_ids = set(re.findall(r'id="([^"]+)"', html))
        required_ids = set(
            re.findall(
                r"document\.getElementById\('([^']+)'\)\.addEventListener",
                js,
            )
        )

        self.assertFalse(
            required_ids - template_ids,
            f"analysis.js binds missing required DOM ids: {sorted(required_ids - template_ids)}",
        )

    def test_running_history_is_reconciled_with_server_on_page_load(self):
        script = Path("static/app.js").read_text(encoding="utf-8")

        self.assertIn("await reconcileTaskHistory();", script)
        start = script.index("async function reconcileTaskHistory()")
        end = script.index("\nfunction formatHistoryTime", start)
        reconciliation = script[start:end]
        self.assertIn("api(`/api/task/${row.task_id}`)", reconciliation)


if __name__ == "__main__":
    unittest.main()
