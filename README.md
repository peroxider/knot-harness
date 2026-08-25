# knot-harness

> **Fiber is the thread, Context is the loom, and the agent is the knot.**

knot-harness is a **cordis-based declarative agent system** that converts clawcodex
subsystems into composable [python-cordis](https://github.com/) plugins. The
launcher is intentionally tiny — every capability (REPL, TUI, tools, LLM
providers, permissions, subagents, …) is a plugin loaded from a YAML manifest,
so an agent is *assembled*, not hardcoded.

- 🧩 **Plugin-first** — every subsystem is a `cordis` component with `inject` / `apply`
- 📜 **Declarative composition** — agent capabilities assembled via `cordis.yml`, not imports
- 🪢 **Dual-plane** — a *Host* context (process singletons) and an *Agent* context (per session)
- ♻️ **Reversible effects** — every registration returns a disposer; teardown is automatic LIFO
- 🔥 **Hot reload** — components support transactional HMR via `Loader.hot_reload()`
- 🧪 **Swappable presets** — switch between full / code / minimal / self-modifying agents with one flag

---

## Table of Contents

1. [Quick Start](#quick-start)
2. [Usage](#usage)
3. [Presets](#presets)
4. [Architecture](#architecture)
5. [Configuration](#configuration)
6. [Writing a Plugin](#writing-a-plugin)
7. [Project Layout](#project-layout)
8. [Dependencies](#dependencies)
9. [Development](#development)
10. [License](#license)

---

## Quick Start

```bash
# 1. Install (editable, into a venv)
python -m venv .venv && source .venv/bin/activate
pip install -e .

# 2. Run interactively
python main.py

# 3. Run a single prompt
python main.py -p "list the Python files in the current directory"

# 4. Try a focused preset
python main.py --preset code -p "refactor knot_harness/main.py for clarity"

# 5. Launch the Textual TUI instead of the plain REPL
python main.py --tui
```

That's it — no API key required for `default` / `minimal`. To target a real
model, plug an LLM provider into the registry (see [`packages/llm/`](packages/llm/)).

---

## Usage

`main.py` only parses bootstrap flags and mounts the host context. Everything
else is delegated to plugins.

| Flag | Default | Description |
|------|---------|-------------|
| `-p`, `--prompt` | — | Single prompt, non-interactive |
| `--preset` | `default` | Agent preset (`code`, `minimal`, `cordis`) |
| `--max-steps` | `30` | Maximum agent loop steps |
| `--cwd` | `os.getcwd()` | Working directory exposed to plugins |
| `--tui` | off | Use the Textual TUI instead of the plain REPL |
| `--profile` | — | Profile-based config loader (overrides `--preset`) |
| `--patch <file>` | — | Patch overlay file (repeatable; later patches win) |
| `--verify` / `--no-verify` | on | Skip startup health checks |
| `--dump-config` | off | Print resolved YAML config and exit |

Run `python main.py --help` for the canonical list.

---

## Presets

Presets live in [`config/presets/`](config/presets/). Each preset is a small
YAML file that overrides the agent-plane config.

| Preset | Description |
|--------|-------------|
| `default` | Full agent with all tools |
| `code` | Coding-focused agent — bash, fs, web, subagent, etc. |
| `minimal` | Read-only agent — persona + reasoning, no side effects |
| `cordis` | Self-modifying agent — can edit its own cordis configuration |

```bash
python main.py --preset minimal -p "summarize ./README.md"
python main.py --preset cordis -p "disable the goal tool and reload"
```

You can layer a one-off override on top of any preset with `--patch`.

---

## Architecture

```
                ┌──────────────────────────────┐
                │   main.py  (tiny launcher)   │
                └─────────────┬────────────────┘
                              │  loads host.cordis.yml
                              ▼
        ┌──────────────────────────────────────────────┐
        │              HOST PLANE  (Context)            │  ← process singletons
        │   hooks • sandbox • llm registry • approval   │
        │   tools • session • persistence • ...        │
        └────────────────────┬─────────────────────────┘
                             │  mounts agent config (per session)
                             ▼
        ┌──────────────────────────────────────────────┐
        │             AGENT PLANE  (Context)            │  ← per-session
        │   persona • instructions • tool-* • subagent │
        │   plan • compaction • permissions            │
        └──────────────────────────────────────────────┘
```

- **Host plane** ([`config/host.cordis.yml`](config/host.cordis.yml)) — process-level
  services that outlive any single agent run (LLM registry, hook registry,
  sandbox, persistence, session manager).
- **Agent plane** ([`config/agent.cordis.yml`](config/agent.cordis.yml) and the
  chosen preset) — per-session components: persona, prompt, tools, subagents.
- **Dual context** — the host and agent contexts are separate cordis
  `Context`s; the host survives across sessions, the agent is rebuilt (and
  disposed cleanly) for each session.

The whole system is a tree of plugins; nothing is hardcoded into the launcher.

---

## Configuration

knot-harness composes three layers of YAML at startup:

```
config/
├── host.cordis.yml          # Host plane (always loaded)
├── agent.cordis.yml         # Agent plane defaults
├── presets/
│   ├── code/agent.cordis.yml
│   ├── minimal/agent.cordis.yml
│   └── cordis/agent.cordis.yml
└── bundles/
    ├── base/cordis.patch.yml
    ├── code/cordis.patch.yml
    ├── minimal/cordis.patch.yml
    └── cordis/cordis.patch.yml
```

- **Presets** are full agent configs you select with `--preset`.
- **Bundles + patches** are overlays merged onto the base config — useful for
  composing multiple concerns (e.g. "add the visualizer" + "add the remote
  API"). Apply them with `--patch config/bundles/...`.
- Template expressions like `{{cwd}}` and `{{install_dir}}` are resolved by
  [`packages/config_expressions/`](packages/config_expressions/) before mounting.
- Disable any entry with `disabled: true` — it is filtered out before plugins
  are mounted.

Inspect the resolved config for debugging:

```bash
python main.py --dump-config
```

---

## Writing a Plugin

Every cordis component follows the same contract — see
[`CLAUDE.md`](CLAUDE.md) for the deep-dive. The minimum is:

```python
# packages/my_pkg/my_component.py
class MyComponent:
    inject = ["dep1", "dep2"]  # coeffect spec

    def apply(self, ctx, config):
        # 1. resolve deps from ctx
        # 2. build the service / tool
        # 3. register it
        ctx.register("my_service", impl)

        # 4. (optional) hook into lifecycle events
        # ctx.on(hooks, "event.name", handler)

        # 5. (optional) register cleanup
        # ctx.effect(cleanup_fn)

        # 6. return disposer
        return dispose_fn
```

Then wire it into YAML:

```yaml
# config/host.cordis.yml (or your preset / patch)
- id: my-component
  module: knot_harness.packages.my_pkg.my_component
  config:
    foo: bar
```

Reload the host at runtime with `Loader.hot_reload(...)` — registrations are
applied transactionally and disposed LIFO on teardown.

---

## Project Layout

```
knot-harness/
├── main.py                         # tiny launcher — only parses bootstrap flags
├── pyproject.toml                  # package metadata (MIT, py ≥ 3.10)
├── config/                         # declarative YAML
│   ├── host.cordis.yml             # host plane
│   ├── agent.cordis.yml            # agent plane defaults
│   ├── presets/                    # full presets (default, code, minimal, cordis)
│   └── bundles/                    # patch overlays (base + per-preset)
├── packages/                       # one folder per subsystem
│   ├── boot/                       # cmdline parsing + runner orchestration
│   ├── sandbox/                    # process sandbox service
│   ├── llm/                        # llm + providers (deepseek, anthropic, openai, …)
│   ├── hooks/                      # hook registry + lifecycle specs
│   ├── approval/                   # user approval service
│   ├── tools/                      # tool registry (cordis pipeline)
│   ├── session/                    # session manager
│   ├── persistence/                # JSONL persistence
│   ├── agent_loop/                 # agent loop factory
│   ├── subagent/                   # subagent registry + tools (subagent / fork)
│   ├── identity/                   # persona + agent instructions
│   ├── permissions/                # permission middleware
│   ├── plan/                       # plan mode enforcement
│   ├── compaction/                 # context compaction pipeline
│   ├── fs/                         # filesystem tools
│   ├── shell/                      # bash shell tool
│   ├── web/                        # web search/fetch tool
│   ├── skill/                      # skill registry + tool
│   ├── goal/                       # goal-oriented tool
│   ├── jobs/                       # background jobs tool
│   ├── todo/                       # task tracking tool
│   ├── interaction/                # ask_user tool
│   ├── commands/                   # slash command system
│   ├── workflow/                   # workflow tool
│   ├── tui/                        # Textual TUI (screens / widgets / state)
│   ├── visualizer/                 # session/agent visualizer
│   ├── remote_api/                 # HTTP / SSE server
│   └── auth/                       # codex OAuth flow
└── CLAUDE.md                       # contributor / architecture deep-dive
```

---

## Dependencies

Runtime (declared in [`pyproject.toml`](pyproject.toml)):

- [`python-cordis`](https://github.com/) `>= 0.1.4` — the framework kernel
- [`rich`](https://github.com/Textualize/rich) `>= 13.0` — REPL rendering

Optional provider SDKs (mounted via their own plugin modules):

- `anthropic` — for the Anthropic LLM provider
- `openai` — for the OpenAI LLM provider

`pluggy` and `omegaconf` are used by the broader cordis ecosystem; pull them in
via your provider plugin if needed.

Python **≥ 3.10** is required.

---

## Development

```bash
# Run a specific preset in isolation
python main.py --preset minimal -p "say hello"

# Trace plugin mounting
python main.py --dump-config | less

# Test individual components with the mock LLM provider
python -c "
from python_cordis import Context, HookRegistry
from python_cordis.seams.llm import MockProvider
ctx = Context()
hooks = HookRegistry()
# ... mount a single plugin under test
"
```

A few conventions worth knowing:

- Plugins live under `packages/<subsystem>/` with one folder per plugin.
- Disable a plugin in YAML with `disabled: true` rather than deleting the file —
  this keeps history and patch overlays well-behaved.
- All registrations must return a disposer; the framework relies on LIFO cleanup
  to keep state consistent across reloads.

See [`CLAUDE.md`](CLAUDE.md) for the full contributor guide.

---

## License

Released under the **MIT License** — see the [`LICENSE`](LICENSE) file.