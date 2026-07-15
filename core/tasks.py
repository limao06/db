"""In-memory labeling task state and progress snapshots."""

import queue
import time

# {task_id: {"status": "running"|"done"|"error", ...}}
tasks = {}
# {task_id: queue.Queue} used by SSE progress streams
task_queues = {}


def task_snapshot(task_id: str) -> dict:
    task = tasks.get(task_id)
    if not task:
        return {}

    done = int(task.get("done", 0) or 0)
    total = int(task.get("total", 0) or 0)
    status = task.get("status", "")
    started_at = float(task.get("started_at", time.time()) or time.time())
    elapsed_seconds = max(0, int(time.time() - started_at))
    eta_seconds = None
    if status == "running" and done > 0 and total > done:
        eta_seconds = int((elapsed_seconds / done) * (total - done))
    elif status in ("done", "error") or (total > 0 and done >= total):
        eta_seconds = 0

    return {
        "task_id": task_id,
        "status": status,
        "done": done,
        "total": total,
        "error": task.get("error", ""),
        "output_file": task.get("output_file", ""),
        "clean_stats": task.get("clean_stats", {}),
        "elapsed_seconds": elapsed_seconds,
        "eta_seconds": eta_seconds,
    }
