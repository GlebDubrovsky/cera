"""Rolling dispatch of independent tasks to a bounded worker pool."""

from __future__ import annotations

import contextvars
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Generic, TypeVar

TaskItem = TypeVar("TaskItem")
TaskValue = TypeVar("TaskValue")


@dataclass(frozen=True)
class ParallelTaskResult(Generic[TaskItem, TaskValue]):
    """One completed item, returned to the caller/coordinator thread."""

    item: TaskItem
    value: TaskValue | None
    error: Exception | None


def iter_parallel_tasks(
    items: Iterable[TaskItem],
    worker_count: int,
    process_item: Callable[[TaskItem], TaskValue],
    *,
    stop_event: threading.Event | None = None,
    worker_delay_seconds: float = 0.0,
    thread_name_prefix: str = "parallel-task",
) -> Iterator[ParallelTaskResult[TaskItem, TaskValue]]:
    """Run bounded tasks with immediate refill and an independent cooldown per slot.

    Completed values are yielded as soon as they finish so callers can serialize
    database writes and progress updates. A stop request prevents new submissions
    but lets already-running calls return normally; each slot's cooldown does not
    delay other slots. The current context is copied for each task so contextual
    logging (including SSE job identifiers) remains available in worker threads.
    """
    if worker_count < 1:
        raise ValueError("worker_count must be at least one")
    if worker_delay_seconds < 0:
        raise ValueError("worker_delay_seconds cannot be negative")

    cancellation = stop_event or threading.Event()
    item_iterator = iter(items)
    slot_ready_at = [0.0] * worker_count
    active_slots: set[int] = set()
    futures: dict[Future[TaskValue], tuple[int, TaskItem]] = {}
    exhausted = False

    with ThreadPoolExecutor(
        max_workers=worker_count, thread_name_prefix=thread_name_prefix
    ) as executor:
        while futures or not exhausted:
            if cancellation.is_set():
                exhausted = True

            now = time.monotonic()
            if not exhausted:
                for slot in range(worker_count):
                    if slot in active_slots or slot_ready_at[slot] > now:
                        continue
                    if cancellation.is_set():
                        exhausted = True
                        break
                    try:
                        item = next(item_iterator)
                    except StopIteration:
                        exhausted = True
                        break
                    context = contextvars.copy_context()
                    future = executor.submit(context.run, process_item, item)
                    futures[future] = (slot, item)
                    active_slots.add(slot)

            if not futures:
                if exhausted:
                    break
                next_ready_at = min(slot_ready_at)
                wait_seconds = max(0.0, next_ready_at - time.monotonic())
                cancellation.wait(wait_seconds)
                continue

            free_slot_deadlines = [
                slot_ready_at[slot]
                for slot in range(worker_count)
                if slot not in active_slots
            ]
            timeout = (
                max(0.0, min(free_slot_deadlines) - time.monotonic())
                if free_slot_deadlines and not exhausted
                else None
            )
            completed, _ = wait(futures, timeout=timeout, return_when=FIRST_COMPLETED)
            if not completed:
                continue

            finished: list[ParallelTaskResult[TaskItem, TaskValue]] = []
            finished_at = time.monotonic()
            for future in completed:
                slot, item = futures.pop(future)
                active_slots.remove(slot)
                slot_ready_at[slot] = finished_at + worker_delay_seconds
                try:
                    finished.append(ParallelTaskResult(item, future.result(), None))
                except Exception as error:
                    finished.append(ParallelTaskResult(item, None, error))

            yield from finished


__all__ = ["ParallelTaskResult", "iter_parallel_tasks"]
