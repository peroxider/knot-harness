"""Dynamic configuration expression resolver.

Extends the simple ``{{cwd}}`` / ``{{install_dir}}`` template replacement
with a pluggable expression system supporting:

- ``{{cwd}}``, ``{{install_dir}}`` — working directory and install path
- ``{{env.VAR}}`` — environment variable lookup
- ``{{model}}``, ``{{provider}}`` — current LLM model/provider name
- ``{{home:path}}`` — harness home directory path resolution
- ``${VAR}`` / ``${VAR:-default}`` — shell-style env var substitution

Expression evaluation happens at config load time, not runtime.
"""

from __future__ import annotations

import ast
import os
import re
from typing import Any, Callable

# Reuse the existing env var resolver from the configuration package
from knot_harness.packages.configuration.configuration import resolve_env_vars


_TEMPLATE_PATTERN = re.compile(r"\{\{([\w.:/-]+)\}\}")


class ExpressionResolver:
    """Resolves template expressions in configuration values.

    Built-in resolvers:
    - ``cwd``: current working directory
    - ``install_dir``: installation directory
    - ``env.VARNAME``: environment variable
    - ``model``: current model name
    - ``provider``: current provider name
    - ``home:PATH``: harness home path resolution

    Custom resolvers can be registered via ``register_resolver()``.
    """

    def __init__(self) -> None:
        self._resolvers: dict[str, Callable[[str], str]] = {}

    def register_resolver(self, prefix: str, fn: Callable[[str], str]) -> None:
        """Register a custom expression resolver.

        When a template ``{{prefix:rest}}`` is encountered, ``fn(rest)`` is
        called to produce the replacement value.
        """
        self._resolvers[prefix] = fn

    def resolve(
        self,
        value: str,
        context: dict[str, Any] | None = None,
    ) -> str:
        """Resolve all template expressions in a string value.

        First resolves ``{{...}}`` templates, then passes through
        the existing ``${VAR}`` env var resolver.
        """
        if context is None:
            context = {}

        # Resolve {{...}} templates
        def _replace_template(m: re.Match[str]) -> str:
            expr = m.group(1)
            return self._evaluate(expr, context)

        result = _TEMPLATE_PATTERN.sub(_replace_template, value)

        # Resolve ${VAR} and ${VAR:-default} shell-style env vars
        result = resolve_env_vars(result)

        return result

    def resolve_config(
        self,
        config: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Recursively resolve all expressions in a config dict.

        Returns a new dict; the original is not mutated.
        """
        result: dict[str, Any] = {}
        for key, val in config.items():
            if isinstance(val, str):
                result[key] = self.resolve(val, context)
            elif isinstance(val, dict):
                result[key] = self.resolve_config(val, context)
            elif isinstance(val, list):
                result[key] = [
                    self.resolve(item, context) if isinstance(item, str)
                    else self.resolve_config(item, context) if isinstance(item, dict)
                    else item
                    for item in val
                ]
            else:
                result[key] = val
        return result

    def resolve_entries(
        self,
        entries: list[dict[str, Any]],
        context: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Resolve expressions in all entries' config sections.

        Each entry's ``config`` dict is resolved recursively.
        """
        return [
            {**entry, "config": self.resolve_config(entry.get("config") or {}, context)}
            if entry.get("config") is not None
            else entry
            for entry in entries
        ]

    def _evaluate(self, expr: str, context: dict[str, Any]) -> str:
        """Evaluate a single template expression against the context."""
        # Built-in simple keys
        if expr == "cwd":
            return str(context.get("cwd", os.getcwd()))
        if expr == "install_dir":
            return str(context.get("install_dir", ""))
        if expr == "model":
            return str(context.get("model", ""))
        if expr == "provider":
            return str(context.get("provider", ""))

        # env.VARNAME -> os.environ.get("VARNAME", "")
        if expr.startswith("env."):
            var_name = expr[4:]
            return os.environ.get(var_name, "")

        # home:path -> resolve relative to harness home
        if expr.startswith("home:"):
            path = expr[5:]
            home = context.get("home_dir", os.path.expanduser("~/.knot"))
            return os.path.join(home, path)

        # Custom resolver: prefix:rest
        if ":" in expr:
            prefix, rest = expr.split(":", 1)
            if prefix in self._resolvers:
                return self._resolvers[prefix](rest)

        # Unknown expression — leave as-is
        return f"{{{{{expr}}}}}"


class SafeExpression:
    """Constrained Python expression evaluator for ``!!py`` YAML tags.

    Only a whitelist of safe builtins is available. This is NOT a sandbox
    in the security sense — it prevents accidental misuse but is not
    suitable for evaluating untrusted input.

    Allowed names: ``os.environ.get``, ``bool``, ``int``, ``str``,
    ``list``, ``dict``, ``len``, ``True``, ``False``, ``None``.
    """

    ALLOWED_NAMES: dict[str, Any] = {
        "os.environ.get": os.environ.get,
        "bool": bool,
        "int": int,
        "str": str,
        "list": list,
        "dict": dict,
        "len": len,
        "True": True,
        "False": False,
        "None": None,
        "os.getcwd": os.getcwd,
    }

    def evaluate(self, expr: str) -> Any:
        """Evaluate a Python expression in a restricted namespace.

        Uses AST-based name checking to correctly handle both simple names
        (e.g. ``len``, ``True``) and dotted attribute chains
        (e.g. ``os.getcwd``, ``os.environ.get``).

        Raises ``ValueError`` if the expression uses disallowed names.
        """
        try:
            code = compile(expr, "<config-expression>", "eval")
        except SyntaxError as exc:
            raise ValueError(f"Invalid expression syntax: {exc}") from exc

        # Check all names used in the expression via AST, which correctly
        # handles dotted attribute chains (unlike code.co_names which splits
        # "os.getcwd" into separate "os" and "getcwd" entries).
        try:
            tree = ast.parse(expr, mode="eval")
        except SyntaxError:
            raise ValueError(f"Invalid expression syntax: {expr!r}")

        # Collect Name nodes that are the root of an Attribute chain
        # so we don't reject them as standalone disallowed names.
        attr_root_ids: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                current: ast.expr = node
                while isinstance(current, ast.Attribute):
                    current = current.value
                if isinstance(current, ast.Name):
                    attr_root_ids.add(id(current))

        # Collect Attribute nodes that are values of other Attribute nodes
        # (intermediate chains like os.environ in os.environ.get). These
        # should be skipped — only the outermost chain is checked.
        child_attr_ids: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                if isinstance(node.value, ast.Attribute):
                    child_attr_ids.add(id(node.value))

        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                # Skip if this Name is the root of an Attribute chain —
                # it will be checked as part of the full dotted name below.
                if id(node) in attr_root_ids:
                    continue
                if node.id not in self.ALLOWED_NAMES:
                    raise ValueError(
                        f"Expression uses disallowed name: {node.id!r}. "
                        f"Allowed: {sorted(self.ALLOWED_NAMES)}"
                    )
            elif isinstance(node, ast.Attribute):
                # Skip intermediate chains (e.g. os.environ in os.environ.get)
                if id(node) in child_attr_ids:
                    continue
                # Reconstruct the full dotted chain (e.g. os.getcwd)
                parts: list[str] = []
                current: ast.expr = node
                while isinstance(current, ast.Attribute):
                    parts.append(current.attr)
                    current = current.value
                if isinstance(current, ast.Name):
                    parts.append(current.id)
                    full_name = ".".join(reversed(parts))
                    if full_name not in self.ALLOWED_NAMES:
                        raise ValueError(
                            f"Expression uses disallowed name: {full_name!r}. "
                            f"Allowed: {sorted(self.ALLOWED_NAMES)}"
                        )

        return eval(code, {"__builtins__": {}, "os": os}, dict(self.ALLOWED_NAMES))