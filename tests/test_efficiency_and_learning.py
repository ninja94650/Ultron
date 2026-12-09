"""Tests for ULTRON adaptive model routing, resource management, task scheduling, orchestrator, and web learning."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.model_router import IntelligenceLevel, ModelRouter
from core.orchestrator import build_ultron_graph
from core.resource_manager import ResourceManager, TTLCache
from core.task_scheduler import TaskScheduler
from tools.dev_tools import git_status, read_project_file, search_code
from tools.skills_manager import SkillsManager
from tools.web_learning import extract_from_html, plan_media_ingest, validate_public_url
from tools.workspace_writer import WorkspaceWriter


class ResourceManagerTests(unittest.TestCase):
    def test_ttl_cache_hit_miss_and_invalidate(self) -> None:
        cache: TTLCache[str] = TTLCache(max_entries=2, default_ttl_sec=60.0)
        self.assertIsNone(cache.get("a"))
        cache.set("a", "1")
        cache.set("b", "2")
        self.assertEqual(cache.get("a"), "1")
        cache.set("c", "3")  # evicts LRU ("b")
        self.assertIsNone(cache.get("b"))
        self.assertEqual(cache.invalidate("a"), 1)
        self.assertIsNone(cache.get("a"))

    def test_model_session_reuse_and_idle_unload(self) -> None:
        rm = ResourceManager(max_concurrent_models=1, model_idle_sec=0.05)
        unloaded: list[str] = []
        rm.register_model_session("m1", "ollama", session={"ok": True}, unload_fn=lambda: unloaded.append("m1"))
        self.assertEqual(rm.get_model_session("m1"), {"ok": True})
        time.sleep(0.08)
        removed = rm.unload_idle_models()
        self.assertEqual(removed, ["m1"])
        self.assertEqual(unloaded, ["m1"])


class ModelRouterTests(unittest.TestCase):
    def test_four_level_classification_and_trimming(self) -> None:
        router = ModelRouter()
        self.assertEqual(router.classify_level("what time is it", deterministic_ok=True), IntelligenceLevel.DETERMINISTIC)
        self.assertEqual(router.classify_level("hello"), IntelligenceLevel.LIGHTWEIGHT)
        self.assertEqual(router.classify_level("architect a microservice"), IntelligenceLevel.REASONING)
        self.assertEqual(router.classify_level("analyze screenshot", needs_vision=True), IntelligenceLevel.SPECIALIST)

        msgs = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "a" * 2000},
            {"role": "assistant", "content": "b" * 2000},
            {"role": "user", "content": "latest question"},
        ]
        trimmed = router.trim_messages(msgs, max_tokens=200)
        self.assertEqual(trimmed[0]["role"], "system")
        self.assertEqual(trimmed[-1]["content"], "latest question")


class TaskSchedulerTests(unittest.TestCase):
    def test_priority_dependencies_idempotency_and_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sched = TaskScheduler(db_path=os.path.join(tmp, "tasks.sqlite3"))
            sched.start()
            try:
                order: list[str] = []
                t1 = sched.submit("first", lambda: order.append("first") or "r1", priority=5, idempotency_key="job-1")
                t1_dup = sched.submit("first", lambda: order.append("dup") or "r1", priority=5, idempotency_key="job-1")
                self.assertEqual(t1, t1_dup)

                t2 = sched.submit("second", lambda: order.append("second") or "r2", depends_on=(t1,), priority=1)
                res2 = sched.wait(t2, timeout=3.0)
                self.assertIsNotNone(res2)
                self.assertEqual(res2.status, "completed")
                self.assertEqual(order, ["first", "second"])

                sched.save_checkpoint(t2, {"step": "done"})
                cp = sched.load_checkpoint(t2)
                self.assertIsNotNone(cp)
                self.assertEqual(cp["checkpoint"]["step"], "done")
            finally:
                sched.stop(wait=True)


class OrchestratorAndToolsTests(unittest.TestCase):
    def test_workspace_writer_blocks_traversal_and_graph_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            writer = WorkspaceWriter(base_path=tmp)
            proj = writer.create_project_dir("Build Secure API")
            with self.assertRaises(ValueError):
                writer.write_file(proj, "../escape.txt", "nope")

            router = ModelRouter()
            # Force deterministic mode so test never hits external Ollama/cloud
            router.provider_pref = "none"
            graph = build_ultron_graph(router, writer=writer)
            result = graph.invoke(
                {
                    "request": "Build Secure API",
                    "target_url": "",
                    "skills_context": "",
                    "memory_context": "",
                    "max_security_loops": 2,
                }
            )
            self.assertIn("docs/CODE_BLUEPRINT.md", result["written_files"])
            self.assertIn("docs/SECURITY_AUDIT.md", result["written_files"])
            self.assertFalse(result["has_blocking_security"])

    def test_skills_manager_discovers_toolkit_skills(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = Path(tmp) / "sample-skill"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text(\n                "---\\ndescription: A deterministic fixture skill\\n---\\n# Sample\\n",\n                encoding="utf-8",\n            )
            mgr = SkillsManager(tmp)
            status = mgr.sync_skills()
            self.assertEqual(status["skills_count"], 1)
            ctx = mgr.load_skills_context(max_chars=500)
            self.assertIn("sample-skill", ctx)
            self.assertLessEqual(len(ctx), 500)


class WebLearningTests(unittest.TestCase):
    def test_ssrf_guard_blocks_private_and_non_http(self) -> None:
        for bad in ("file:///etc/passwd", "http://localhost:8080", "http://127.0.0.1/admin", "http://169.254.169.254/latest"):
            with self.assertRaises(ValueError):
                validate_public_url(bad)
        self.assertEqual(validate_public_url("https://example.com/docs"), "https://example.com/docs")

    def test_html_extraction_and_media_plan(self) -> None:
        html = "<html><head><title>FastAPI Guide</title></head><body><p>Hello world</p><pre><code>def app():\n    return 1</code></pre><a href='https://example.com/a'>A</a></body></html>"
        extracted = extract_from_html(html, url="https://example.com")
        self.assertEqual(extracted["title"], "FastAPI Guide")
        self.assertIn("Hello world", extracted["summary"])
        self.assertEqual(len(extracted["code_blocks"]), 1)
        self.assertEqual(extracted["links"], ["https://example.com/a"])

        plan = plan_media_ingest("https://example.com/talk")
        self.assertEqual(len(plan["pipeline"]), 4)


class DevToolsTests(unittest.TestCase):
    def test_search_and_read_project_file_with_traversal_guard(self) -> None:
        hits = search_code("ModelRouter", rel_dir="core")
        self.assertIn("model_router.py", hits)
        snippet = read_project_file("core/config.py", start_line=1, end_line=10)
        self.assertIn("1:", snippet)
        with self.assertRaises(ValueError):
            read_project_file("../outside.txt")
        self.assertIsInstance(git_status(), str)


if __name__ == "__main__":
    unittest.main(verbosity=2)
