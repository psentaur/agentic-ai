"""Scheduling-only stop hook around the unchanged durable result writer."""
from pathlib import Path


class CheckpointStop(BaseException):
    """The completed response is already durable; this is not an inference error."""


def checkpoint_writer(writer, stop_file):
    stop_file = Path(stop_file)

    def append(path, row):
        writer(path, row)
        if (Path(path).name in {"qwen3-1.7b.jsonl", "qwen3-4b.jsonl"}
                and row.get("status") == "complete" and stop_file.exists()):
            raise CheckpointStop("Stop requested; last completed response was saved and fsynced")
    return append
