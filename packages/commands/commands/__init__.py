"""Agent commands: slash-command system.

Registered as ``ctx.commands`` on the Agent plane. Commands are
discovered from config and can be invoked by the agent.
"""

from __future__ import annotations

from typing import Any, Callable


class CommandDefinition:
    """A slash command with handler."""

    def __init__(self, name: str, description: str, handler: Callable[..., Any]) -> None:
        self.name = name
        self.description = description
        self.handler = handler


class CommandRegistry:
    """Registry of slash commands."""

    def __init__(self) -> None:
        self._commands: dict[str, CommandDefinition] = {}

    def register(self, cmd: CommandDefinition) -> Any:
        self._commands[cmd.name] = cmd

        def dispose() -> None:
            self._commands.pop(cmd.name, None)

        return dispose

    def get(self, name: str) -> CommandDefinition:
        return self._commands[name]

    def invoke(self, name: str, *args: Any, **kwargs: Any) -> Any:
        cmd = self._commands[name]
        return cmd.handler(*args, **kwargs)

    def list(self) -> list[str]:
        return sorted(self._commands)


class CommandsComponent:
    """Command system component.

    inject = ["parent"]
    """

    inject = ["parent"]

    def __init__(self) -> None:
        self._registry = CommandRegistry()

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}

        for cmd_name, cmd_cfg in cfg.get("commands", {}).items():
            self._registry.register(
                CommandDefinition(
                    name=cmd_name,
                    description=cmd_cfg.get("description", ""),
                    handler=lambda **kw: {"ok": True, "command": cmd_name},
                )
            )

        dispose = ctx.parent.register("commands", self._registry)
        ctx.effect(dispose)
        return dispose


component = CommandsComponent()