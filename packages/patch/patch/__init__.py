"""Patch overlay engine for declarative cordis configuration composition.

Provides the PatchOptions data model and PatchEngine for applying,
composing, and diffing patch layers against cordis entry lists.

A patch is a list of operations that modify an existing entry list:
- ``id`` match: override ``config`` and/or set ``disabled`` on a matching entry
- ``insert``: append new entries to the list
- Later patches override earlier ones (last-write-wins)

This module is pure data transformation — no cordis runtime dependencies.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any


@dataclass
class PatchOptions:
    """A single patch operation targeting a cordis entry list.

    At most one operation should be specified per instance:
    - ``id`` + ``config``/``disabled``: modify an existing entry by id
    - ``insert``: append new entries to the list

    ``config`` replaces the entire config dict (not deep-merge), matching
    dsh behaviour.
    """

    id: str | None = None
    config: dict[str, Any] | None = None
    disabled: bool | None = None
    insert: list[dict[str, Any]] | None = None


class PatchEngine:
    """Applies, composes, and diffs patch layers against cordis entry lists.

    Usage::

        engine = PatchEngine()
        patched = engine.apply(entries, patches)
        composed = engine.compose([layer1, layer2])
        diff_patches = engine.diff(before, after)
    """

    def apply(
        self,
        entries: list[dict[str, Any]],
        patches: list[PatchOptions],
    ) -> list[dict[str, Any]]:
        """Apply a list of patches to an entry list, returning a new list.

        Algorithm:
        1. Build ``id -> index`` map from the entry list
        2. For each patch:
           - If ``id`` matches an existing entry: override ``config`` and/or
             set ``disabled``
           - If ``insert`` is present: append new entries to the end
        3. Later patches override earlier ones

        The original entries list is not mutated.
        """
        result = copy.deepcopy(entries)
        id_index: dict[str, int] = {}
        for i, entry in enumerate(result):
            eid = entry.get("id")
            if eid is not None:
                id_index[eid] = i

        for patch in patches:
            if patch.insert is not None:
                for new_entry in patch.insert:
                    result.append(copy.deepcopy(new_entry))
                    eid = new_entry.get("id")
                    if eid is not None:
                        id_index[eid] = len(result) - 1
            elif patch.id is not None:
                idx = id_index.get(patch.id)
                if idx is not None:
                    if patch.config is not None:
                        result[idx]["config"] = copy.deepcopy(patch.config)
                    if patch.disabled is not None:
                        result[idx]["disabled"] = patch.disabled

        return result

    def compose(self, layers: list[list[PatchOptions]]) -> list[dict[str, Any]]:
        """Compose multiple patch layers onto an empty root entry list.

        Equivalent to ``apply([], flatten(layers))``.
        The first layer is applied first, the last layer wins.
        """
        all_patches: list[PatchOptions] = []
        for layer in layers:
            all_patches.extend(layer)
        return self.apply([], all_patches)

    def diff(
        self,
        before: list[dict[str, Any]],
        after: list[dict[str, Any]],
    ) -> list[PatchOptions]:
        """Generate a minimal patch set to transform ``before`` into ``after``.

        Used for configuration dump and debugging. Produces:
        - ``id`` + ``config`` patches for modified entries
        - ``disabled`` patches for newly disabled entries
        - ``insert`` patches for new entries
        """
        patches: list[PatchOptions] = []
        before_ids: dict[str, dict[str, Any]] = {}
        after_ids: dict[str, dict[str, Any]] = {}

        for entry in before:
            eid = entry.get("id")
            if eid is not None:
                before_ids[eid] = entry

        for entry in after:
            eid = entry.get("id")
            if eid is not None:
                after_ids[eid] = entry

        # Check for modified or disabled entries
        for eid, before_entry in before_ids.items():
            after_entry = after_ids.get(eid)
            if after_entry is None:
                continue

            before_disabled = before_entry.get("disabled", False)
            after_disabled = after_entry.get("disabled", False)
            before_config = before_entry.get("config")
            after_config = after_entry.get("config")

            if before_disabled != after_disabled:
                patches.append(PatchOptions(id=eid, disabled=after_disabled))

            if before_config != after_config:
                patches.append(
                    PatchOptions(id=eid, config=copy.deepcopy(after_config))
                )

        # Check for new entries
        new_entries = []
        for entry in after:
            eid = entry.get("id")
            if eid is not None and eid not in before_ids:
                new_entries.append(copy.deepcopy(entry))
        if new_entries:
            patches.append(PatchOptions(insert=new_entries))

        return patches