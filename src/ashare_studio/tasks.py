"""Lightweight thread-safe background task manager for data fetch and factor jobs."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable


class StudioTaskManager:
    """Run long-running onboarding/fetch/compute tasks off the HTTP event loop."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: dict[str, dict[str, Any]] = {}

    def submit(self, title: str, fn: Callable[[Callable[[int, str], None]], Any]) -> dict[str, Any]:
        task_id = f"job_{uuid.uuid4().hex[:10]}"
        now = datetime.now(timezone.utc).isoformat()
        rec: dict[str, Any] = {
            "task_id": task_id,
            "title": title,
            "status": "running",
            "progress": 0,
            "message": "任务已启动...",
            "logs": [f"[{now[11:19]}] 任务已启动: {title}"],
            "result": None,
            "error": None,
            "created_at": now,
            "finished_at": None,
        }
        with self._lock:
            self._tasks[task_id] = rec

        def _progress(pct: int, msg: str) -> None:
            ts = datetime.now(timezone.utc).isoformat()[11:19]
            with self._lock:
                t = self._tasks[task_id]
                t["progress"] = max(0, min(100, int(pct)))
                t["message"] = msg
                t["logs"].append(f"[{ts}] {msg}")
                if len(t["logs"]) > 50:
                    t["logs"] = t["logs"][-50:]

        def _worker() -> None:
            try:
                res = fn(_progress)
                with self._lock:
                    t = self._tasks[task_id]
                    t["status"] = "done"
                    t["progress"] = 100
                    t["result"] = res
                    t["finished_at"] = datetime.now(timezone.utc).isoformat()
            except Exception as exc:  # noqa: BLE001
                ts = datetime.now(timezone.utc).isoformat()[11:19]
                with self._lock:
                    t = self._tasks[task_id]
                    t["status"] = "failed"
                    t["error"] = f"{type(exc).__name__}: {exc}"
                    t["message"] = f"执行失败: {exc}"
                    t["logs"].append(f"[{ts}] ERROR: {exc}")
                    t["finished_at"] = datetime.now(timezone.utc).isoformat()

        th = threading.Thread(target=_worker, name=f"studio-{task_id}", daemon=True)
        th.start()
        return self.get(task_id) or rec

    def get(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            t = self._tasks.get(task_id)
            return dict(t, logs=list(t["logs"])) if t else None

    def list_recent(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            items = sorted(self._tasks.values(), key=lambda x: x["created_at"], reverse=True)[:limit]
            return [dict(t, logs=list(t["logs"])) for t in items]
