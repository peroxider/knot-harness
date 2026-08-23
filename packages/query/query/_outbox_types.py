"""Typed outbox events — vendored from clawcodex query/outbox_types.py."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Union

@dataclass
class CronPromptEvent:
    prompt: str = ""
    task_id: str = ""
    run_id: str = ""
    def get(self, key: str, default: Any = None) -> Any:
        if key == "type": return "cron_prompt"
        return getattr(self, key, default)
    def __getitem__(self, key: str) -> Any:
        if key == "type": return "cron_prompt"
        return getattr(self, key)
    def __contains__(self, key: str) -> bool:
        return key == "type" or hasattr(self, key)

@dataclass
class CronMissedEvent:
    tasks: list[str] = field(default_factory=list)
    notification: str = ""
    def get(self, key: str, default: Any = None) -> Any:
        if key == "type": return "cron_missed"
        return getattr(self, key, default)
    def __getitem__(self, key: str) -> Any:
        if key == "type": return "cron_missed"
        return getattr(self, key)
    def __contains__(self, key: str) -> bool:
        return key == "type" or hasattr(self, key)

@dataclass
class ProactivePromptEvent:
    prompt: str = ""
    source: str = "tick"
    def get(self, key: str, default: Any = None) -> Any:
        if key == "type": return "proactive_prompt"
        return getattr(self, key, default)
    def __getitem__(self, key: str) -> Any:
        if key == "type": return "proactive_prompt"
        return getattr(self, key)
    def __contains__(self, key: str) -> bool:
        return key == "type" or hasattr(self, key)

@dataclass
class GenericOutboxEvent:
    payload: dict[str, Any] = field(default_factory=dict)
    def get(self, key: str, default: Any = None) -> Any:
        return self.payload.get(key, default)
    def __getitem__(self, key: str) -> Any:
        return self.payload[key]
    def __contains__(self, key: str) -> bool:
        return key in self.payload
    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> GenericOutboxEvent:
        return cls(payload=dict(d))

OutboxEvent = Union[CronPromptEvent, CronMissedEvent, ProactivePromptEvent, GenericOutboxEvent]

def outbox_event_from_dict(d: dict[str, Any]) -> OutboxEvent:
    etype = d.get("type", "")
    if etype == "cron_prompt":
        return CronPromptEvent(prompt=d.get("prompt", ""), task_id=d.get("task_id", ""), run_id=d.get("run_id", ""))
    if etype == "cron_missed":
        return CronMissedEvent(tasks=d.get("tasks", []), notification=d.get("notification", ""))
    if etype == "proactive_prompt":
        return ProactivePromptEvent(prompt=d.get("prompt", ""), source=d.get("source", "tick"))
    return GenericOutboxEvent.from_dict(d)
