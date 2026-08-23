"""Profile and bundle composition system for declarative agent configuration.

Provides the Profile, Bundle dataclasses and ProfileLoader for composing
agent configurations from layered bundles and patch files.

The composition flow:
1. Load base ``agent.cordis.yml``
2. Apply each bundle's ``cordis.patch.yml`` in order
3. Apply the profile's own ``cordis.patch.yml`` (user overrides)
4. Apply CLI ``--patch`` overlays
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

from python_cordis.core.config import load_file

from knot_harness.packages.patch.patch import PatchEngine, PatchOptions


@dataclass
class Bundle:
    """A named bundle of cordis patch entries."""

    name: str
    patch_path: str
    patches: list[PatchOptions] = field(default_factory=list)


@dataclass
class Profile:
    """A named profile composed of bundles and user patches."""

    name: str
    display_name: str = ""
    description: str = ""
    bundles: list[str] = field(default_factory=list)
    patch_path: str | None = None
    patches: list[PatchOptions] = field(default_factory=list)
    default: bool = False


class ProfileLoader:
    """Loads and composes profiles from bundles and patch layers.

    Usage::

        loader = ProfileLoader(config_dir="/path/to/config")
        profile = loader.load_profile("code")
        entries = loader.compose(profile, overlays=[])
    """

    def __init__(
        self,
        config_dir: str,
        bundles_dir: str | None = None,
        profiles_dir: str | None = None,
    ) -> None:
        self._config_dir = config_dir
        self._bundles_dir = bundles_dir or os.path.join(config_dir, "bundles")
        self._profiles_dir = profiles_dir or os.path.join(config_dir, "profiles")

    def list_profiles(self) -> list[str]:
        """List available profile names from the profiles directory."""
        if not os.path.isdir(self._profiles_dir):
            return []
        names = []
        for entry in os.listdir(self._profiles_dir):
            profile_json = os.path.join(self._profiles_dir, entry, "profile.json")
            if os.path.isfile(profile_json):
                names.append(entry)
        return sorted(names)

    def load_profile(self, name: str) -> Profile:
        """Load a profile by name, resolving its bundles.

        Reads ``profile.json`` from ``profiles/{name}/`` and resolves
        each bundle's ``cordis.patch.yml``.
        """
        profile_dir = os.path.join(self._profiles_dir, name)
        profile_json = os.path.join(profile_dir, "profile.json")

        if not os.path.isfile(profile_json):
            raise FileNotFoundError(f"Profile not found: {name} ({profile_json})")

        with open(profile_json, "r", encoding="utf-8") as f:
            data = json.load(f)

        profile = Profile(
            name=data.get("name", name),
            display_name=data.get("displayName", name),
            description=data.get("description", ""),
            bundles=data.get("bundles", []),
            default=data.get("default", False),
        )

        # Load profile's own patch file
        profile_patch = os.path.join(profile_dir, "cordis.patch.yml")
        if os.path.isfile(profile_patch):
            profile.patch_path = profile_patch
            profile.patches = self._load_patch_file(profile_patch)

        return profile

    def load_bundle(self, name: str) -> Bundle:
        """Load a bundle by name, reading its ``cordis.patch.yml``."""
        bundle_dir = os.path.join(self._bundles_dir, name)
        patch_path = os.path.join(bundle_dir, "cordis.patch.yml")

        if not os.path.isfile(patch_path):
            raise FileNotFoundError(f"Bundle not found: {name} ({patch_path})")

        return Bundle(
            name=name,
            patch_path=patch_path,
            patches=self._load_patch_file(patch_path),
        )

    def compose(
        self,
        profile: Profile,
        overlays: list[PatchOptions] | None = None,
    ) -> list[dict[str, Any]]:
        """Compose the final entry list from a profile and optional overlays.

        Composition order:
        1. Empty base (or ``agent.cordis.yml`` as root)
        2. Bundle patches in order (``profile.bundles``)
        3. Profile's own ``cordis.patch.yml``
        4. CLI ``--patch`` overlays

        Later layers override earlier ones.
        """
        engine = PatchEngine()

        layers: list[list[PatchOptions]] = []

        for bundle_name in profile.bundles:
            try:
                bundle = self.load_bundle(bundle_name)
                layers.append(bundle.patches)
            except FileNotFoundError:
                pass

        if profile.patches:
            layers.append(profile.patches)

        if overlays:
            layers.append(overlays)

        return engine.compose(layers)

    def load_base_config(self) -> list[dict[str, Any]]:
        """Load the base agent.cordis.yml as the root entry list.

        Returns an empty list if the file doesn't exist.
        """
        base_path = os.path.join(self._config_dir, "agent.cordis.yml")
        if os.path.isfile(base_path):
            raw = load_file(base_path)
            return [dict(entry) for entry in raw]
        return []

    def compose_with_base(
        self,
        profile: Profile,
        overlays: list[PatchOptions] | None = None,
    ) -> list[dict[str, Any]]:
        """Compose starting from base agent.cordis.yml with profile patches.

        Flattens all bundle/profile/overlay patches and applies them to the
        base config in order. Each layer's id-based patches override matching
        entries from earlier layers.
        """
        base = self.load_base_config()
        engine = PatchEngine()

        all_patches: list[PatchOptions] = []

        for bundle_name in profile.bundles:
            try:
                bundle = self.load_bundle(bundle_name)
                all_patches.extend(bundle.patches)
            except FileNotFoundError:
                pass

        if profile.patches:
            all_patches.extend(profile.patches)

        if overlays:
            all_patches.extend(overlays)

        return engine.apply(base, all_patches)

    def _load_patch_file(self, path: str) -> list[PatchOptions]:
        """Load a ``cordis.patch.yml`` file into PatchOptions list."""
        data = load_file(path)
        patches: list[PatchOptions] = []
        for p in data:
            patches.append(
                PatchOptions(
                    id=p.get("id"),
                    config=dict(p.get("config")) if p.get("config") is not None else None,
                    disabled=p.get("disabled"),
                    insert=[dict(e) for e in p.get("insert")]
                    if p.get("insert") is not None
                    else None,
                )
            )
        return patches