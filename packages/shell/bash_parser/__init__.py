"""Bash command parser and safety classifier — consolidated from
``clawcodex_ext/permissions/bash_parser/`` (ast_nodes + parser + commands).

Parses shell commands into AST nodes and classifies them by safety level
(safe / read_only / write / destructive / dangerous / unknown).

Registered as ``ctx.bash_parser`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal, Union


# ═══════════════════════════════════════════════════════════════════════════════
# AST Nodes
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class Redirect:
    op: Literal[">", ">>", "<", "<<", ">&", ">|", "<&", "&>", "&>>", "<<<"]
    target: str
    fd: int | None = None


@dataclass(frozen=True)
class SimpleCommand:
    argv: list[str] = field(default_factory=list)
    env_vars: dict[str, str] = field(default_factory=dict)
    redirects: list[Redirect] = field(default_factory=list)
    text: str = ""

    @property
    def name(self) -> str | None:
        return self.argv[0] if self.argv else None


@dataclass(frozen=True)
class Pipeline:
    commands: list[SimpleCommand] = field(default_factory=list)


@dataclass(frozen=True)
class CommandList:
    entries: list[CommandListEntry] = field(default_factory=list)


@dataclass(frozen=True)
class CommandListEntry:
    node: ASTNode
    operator: Literal["&&", "||", ";", "&", ""] = ""


@dataclass(frozen=True)
class Subshell:
    body: CommandList = field(default_factory=CommandList)


ASTNode = Union[SimpleCommand, Pipeline, CommandList, Subshell]


# ═══════════════════════════════════════════════════════════════════════════════
# Parser
# ═══════════════════════════════════════════════════════════════════════════════

REDIRECT_OPS = frozenset({">", ">>", "<", "<<", ">&", ">|", "<&", "&>", "&>>", "<<<"})

OPERATORS = ("&&", "||", ";;", ";", "&", "|&", "|")

_OPERATOR_RE = re.compile(r"(&&|\|\||;;|;|&|\|&|\|)")


@dataclass
class ParseResult:
    kind: Literal["simple", "too-complex"]
    commands: list[SimpleCommand] = field(default_factory=list)
    reason: str = ""


def parse_command(command: str) -> ParseResult:
    command = command.strip()
    if not command:
        return ParseResult(kind="simple", commands=[])

    command = _join_continuations(command)

    try:
        tokens = _tokenize(command)
    except ValueError:
        return ParseResult(kind="too-complex", reason="tokenization failed")

    if not tokens:
        return ParseResult(kind="simple", commands=[])

    try:
        groups = _split_by_operators(tokens)
    except ValueError as e:
        return ParseResult(kind="too-complex", reason=str(e))

    commands: list[SimpleCommand] = []
    for group in groups:
        cmd = _parse_simple_command(group)
        if cmd is None:
            return ParseResult(kind="too-complex", reason="complex command structure")
        commands.append(cmd)

    return ParseResult(kind="simple", commands=commands)


def _join_continuations(command: str) -> str:
    def _replacer(m: re.Match) -> str:
        backslash_count = len(m.group(0)) - 1
        if backslash_count % 2 == 1:
            return "\\" * (backslash_count - 1)
        return m.group(0)

    return re.sub(r"\\+\n", _replacer, command)


def _tokenize(command: str) -> list[str]:
    result: list[str] = []
    i = 0
    n = len(command)
    current = ""

    while i < n:
        c = command[i]

        if c == "\\" and i + 1 < n:
            current += command[i + 1]
            i += 2
            continue

        if c == "'":
            end = command.find("'", i + 1)
            if end == -1:
                raise ValueError("unterminated single quote")
            current += command[i + 1 : end]
            i = end + 1
            continue

        if c == '"':
            j = i + 1
            while j < n and command[j] != '"':
                if command[j] == "\\" and j + 1 < n and command[j + 1] in ('"', "\\", "$", "`"):
                    current += command[j + 1]
                    j += 2
                else:
                    current += command[j]
                    j += 1
            if j >= n:
                raise ValueError("unterminated double quote")
            i = j + 1
            continue

        if c == "$" and i + 1 < n and command[i + 1] == "(":
            depth = 1
            j = i + 2
            while j < n and depth > 0:
                if command[j] == "(":
                    depth += 1
                elif command[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            current += "__CMDSUB__"
            i = j + 1
            continue

        if c == "`":
            j = i + 1
            while j < n and command[j] != "`":
                j += 1
            current += "__CMDSUB__"
            i = j + 1
            continue

        for op in OPERATORS:
            if command[i : i + len(op)] == op:
                if current:
                    result.append(current)
                    current = ""
                result.append(op)
                i += len(op)
                break
        else:
            if c == "(":
                if current:
                    result.append(current)
                    current = ""
                result.append("(")
                i += 1
            elif c == ")":
                if current:
                    result.append(current)
                    current = ""
                result.append(")")
                i += 1
            elif c in (" ", "\t"):
                if current:
                    result.append(current)
                    current = ""
                i += 1
            elif c == "\n":
                if current:
                    result.append(current)
                    current = ""
                result.append(";")
                i += 1
            elif c in (">", "<"):
                if current:
                    result.append(current)
                    current = ""
                if i + 1 < n:
                    two = command[i : i + 2]
                    if two in (">>", "<<", ">&", "<&", ">|"):
                        result.append(two)
                        i += 2
                        continue
                    three = command[i : i + 3]
                    if three in ("&>>", "&>", "<<<"):
                        result.append(three)
                        i += 3
                        continue
                result.append(c)
                i += 1
            elif c == "#":
                break
            else:
                current += c
                i += 1

    if current:
        result.append(current)

    return result


def _split_by_operators(tokens: list[str]) -> list[list[str]]:
    groups: list[list[str]] = []
    current: list[str] = []

    for tok in tokens:
        if tok in ("&&", "||", ";", "&", "|", "|&"):
            if current:
                groups.append(current)
            current = []
        elif tok in ("(", ")"):
            if current:
                groups.append(current)
            current = []
        else:
            current.append(tok)

    if current:
        groups.append(current)

    return groups


def _parse_simple_command(tokens: list[str]) -> SimpleCommand | None:
    if not tokens:
        return SimpleCommand()

    argv: list[str] = []
    env_vars: dict[str, str] = {}
    redirects: list[Redirect] = []
    i = 0
    parsing_env = True

    while i < len(tokens):
        tok = tokens[i]

        if tok in REDIRECT_OPS or (len(tok) > 1 and tok[-1] in (">", "<") and tok[:-1].isdigit()):
            if tok[-1] in (">", "<") and tok[:-1].isdigit():
                fd = int(tok[:-1])
                op = tok[-1]
            else:
                fd = None
                op = tok
            if i + 1 < len(tokens):
                target = tokens[i + 1]
                redirects.append(Redirect(op=op, target=target, fd=fd))  # type: ignore[arg-type]
                i += 2
            else:
                i += 1
            continue

        if parsing_env and "=" in tok and not tok.startswith("="):
            eq_pos = tok.index("=")
            name = tok[:eq_pos]
            if name.isidentifier():
                env_vars[name] = tok[eq_pos + 1 :]
                i += 1
                continue

        parsing_env = False
        argv.append(tok)
        i += 1

    return SimpleCommand(
        argv=argv,
        env_vars=env_vars,
        redirects=redirects,
        text=" ".join(tokens),
    )


def extract_all_commands(command: str) -> list[SimpleCommand]:
    result = parse_command(command)
    if result.kind == "simple":
        return result.commands
    return [SimpleCommand(argv=[command], text=command)]


# ═══════════════════════════════════════════════════════════════════════════════
# Command Safety Classification
# ═══════════════════════════════════════════════════════════════════════════════

class CommandSafety(Enum):
    SAFE = "safe"
    READ_ONLY = "read_only"
    WRITE = "write"
    DESTRUCTIVE = "destructive"
    DANGEROUS = "dangerous"
    UNKNOWN = "unknown"


CommandSafetyLevel = Literal["safe", "read_only", "write", "destructive", "dangerous", "unknown"]

# NB (loosen-permissions round): the eval-like builtins the original refuses
# to reason about (TS utils/bash/ast.ts:2086 EVAL_LIKE_BUILTINS — source, ".",
# command, builtin, trap, hash, bind, enable, alias, let, fc, compgen,
# complete, …) were previously listed SAFE here, which made auto mode
# auto-allow e.g. ``trap 'rm -rf /' EXIT``. They now classify DANGEROUS,
# matching eval/exec.
SAFE_COMMANDS: frozenset[str] = frozenset({
    "echo", "printf", "true", "false", "test", "[", "[[",
    "pwd", "whoami", "date", "uname", "basename", "dirname",
    "seq", "yes", "sleep", "wait", "exit", "return",
    "export", "unset", "set", "unalias",
    "cd", "pushd", "popd", "dirs",
    "read", "local", "declare", "typeset", "readonly",
    "shift", "getopts", "expr",
    "times",
    "type", "help",
    "bg", "fg", "jobs", "disown", "suspend",
    "ulimit", "umask", "history",
    "shopt",
    "nproc", "arch", "lsb_release",
    "tput", "clear", "reset",
    "realpath", "readlink",
})

READ_ONLY_COMMANDS: frozenset[str] = frozenset({
    "cat", "head", "tail", "less", "more",
    "wc", "sort", "uniq", "diff", "comm", "cmp",
    "find", "locate", "which", "whereis", "whence",
    "ls", "tree", "file", "stat", "du", "df",
    "env", "printenv", "id", "groups", "hostname",
    "ps", "top", "htop", "uptime", "free", "vmstat",
    "lsof", "fuser", "pgrep",
    "grep", "egrep", "fgrep", "rg", "ag",
    "strings", "xxd", "od", "hexdump",
    "md5sum", "sha1sum", "sha256sum", "shasum",
    "tar", "gzip", "gunzip", "zcat", "bzip2", "bunzip2", "xz", "unxz",
    "zip", "unzip",
    "jq", "yq", "xmllint",
    "column", "cut", "paste", "join", "fmt", "fold", "nl", "expand", "unexpand",
    "tr", "rev", "tac",
    "git",
    "pip", "pip3", "npm", "yarn", "pnpm", "bun", "cargo", "go", "make",
    "docker", "kubectl",
    "man", "info", "apropos",
    "xargs",
})

WRITE_COMMANDS: frozenset[str] = frozenset({
    "cp", "mv", "mkdir", "touch", "tee",
    "sed", "awk", "gawk", "mawk", "nawk",
    "patch", "install",
    "ln", "mktemp", "mkfifo",
    "git-add", "git-commit", "git-checkout", "git-merge",
    "git-rebase", "git-stash", "git-branch", "git-tag",
    "git-reset", "git-revert", "git-cherry-pick",
    "git-init", "git-clone", "git-pull", "git-fetch",
    "pip-install", "npm-install", "yarn-add",
})

DESTRUCTIVE_COMMANDS: frozenset[str] = frozenset({
    "rm", "rmdir", "shred", "truncate",
    "git-clean",
})

DANGEROUS_COMMANDS: frozenset[str] = frozenset({
    "chmod", "chown", "chgrp",
    "sudo", "su", "doas",
    "dd", "mkfs", "fdisk", "parted",
    "mount", "umount",
    "kill", "killall", "pkill",
    "reboot", "shutdown", "halt", "poweroff",
    "iptables", "ip6tables", "nft",
    "systemctl", "service",
    "crontab", "at",
    "useradd", "userdel", "usermod", "groupadd", "groupdel",
    "passwd",
    "curl", "wget",
    "ssh", "scp", "rsync", "sftp",
    "nc", "ncat", "netcat", "socat",
    "git-push", "git-force-push",
    "eval", "exec",
    # eval-like builtins — arguments are shell code (TS EVAL_LIKE_BUILTINS)
    "source", ".", "command", "builtin", "trap", "hash", "bind", "enable",
    "alias", "let", "fc", "compgen", "complete", "coproc",
    "mapfile", "readarray", "noglob", "nocorrect",
    "python", "python3", "python2",
    "node", "deno", "tsx",
    "ruby", "perl", "php", "lua",
    "npx", "bunx",
    "bash", "sh", "zsh", "fish",
})

GIT_WRITE_SUBCOMMANDS: frozenset[str] = frozenset({
    "add", "commit", "checkout", "merge", "rebase",
    "stash", "branch", "tag", "reset", "revert",
    "cherry-pick", "init", "clone", "pull", "fetch",
    "switch", "restore", "bisect", "worktree",
    "submodule", "am", "apply", "format-patch",
    "mv", "rm",
})

GIT_DESTRUCTIVE_SUBCOMMANDS: frozenset[str] = frozenset({
    "clean",
})

GIT_DANGEROUS_SUBCOMMANDS: frozenset[str] = frozenset({
    "push", "force-push",
})

GIT_READ_SUBCOMMANDS: frozenset[str] = frozenset({
    "status", "log", "diff", "show", "blame",
    "shortlog", "describe", "rev-parse", "rev-list",
    "ls-files", "ls-tree", "ls-remote",
    "remote", "config", "help", "version",
    "grep", "reflog", "stash-list", "tag-list",
    "branch-list", "whatchanged", "name-rev",
    "cherry", "count-objects", "fsck",
    "verify-commit", "verify-tag",
})

NPM_SAFE_SUBCOMMANDS: frozenset[str] = frozenset({
    "list", "ls", "info", "view", "search", "help",
    "version", "outdated", "audit", "doctor", "explain",
    "why", "fund", "pack", "config", "get", "whoami",
    "bin", "prefix", "root",
})


def _classify_git(argv: list[str]) -> CommandSafety:
    if len(argv) < 2:
        return CommandSafety.READ_ONLY
    subcmd = argv[1].lstrip("-")
    if subcmd in GIT_READ_SUBCOMMANDS:
        return CommandSafety.READ_ONLY
    if subcmd in GIT_DANGEROUS_SUBCOMMANDS:
        return CommandSafety.DANGEROUS
    if subcmd in GIT_DESTRUCTIVE_SUBCOMMANDS:
        return CommandSafety.DESTRUCTIVE
    if subcmd in GIT_WRITE_SUBCOMMANDS:
        return CommandSafety.WRITE
    return CommandSafety.READ_ONLY


def _classify_npm_like(argv: list[str]) -> CommandSafety:
    if len(argv) < 2:
        return CommandSafety.READ_ONLY
    subcmd = argv[1].lstrip("-")
    if subcmd in NPM_SAFE_SUBCOMMANDS:
        return CommandSafety.READ_ONLY
    if subcmd in ("install", "ci", "add", "remove", "uninstall", "update", "upgrade"):
        return CommandSafety.WRITE
    if subcmd in ("run", "exec", "start", "test"):
        return CommandSafety.DANGEROUS
    if subcmd in ("publish", "unpublish", "deprecate"):
        return CommandSafety.DANGEROUS
    return CommandSafety.WRITE


def classify_command(argv: list[str]) -> CommandSafety:
    if not argv:
        return CommandSafety.SAFE
    cmd = argv[0]
    base = cmd.rsplit("/", 1)[-1]

    if base == "git":
        return _classify_git(argv)
    if base in ("npm", "yarn", "pnpm", "bun"):
        return _classify_npm_like(argv)
    if base == "sed" and any(a in ("-i", "--in-place") for a in argv[1:]):
        return CommandSafety.WRITE
    if base == "sed":
        return CommandSafety.READ_ONLY

    if base in SAFE_COMMANDS:
        return CommandSafety.SAFE
    if base in READ_ONLY_COMMANDS:
        return CommandSafety.READ_ONLY
    if base in WRITE_COMMANDS:
        return CommandSafety.WRITE
    if base in DESTRUCTIVE_COMMANDS:
        return CommandSafety.DESTRUCTIVE
    if base in DANGEROUS_COMMANDS:
        return CommandSafety.DANGEROUS
    return CommandSafety.UNKNOWN


def get_command_safety(command_name: str) -> CommandSafety:
    return classify_command([command_name])


def is_read_only_command(argv: list[str]) -> bool:
    safety = classify_command(argv)
    return safety in (CommandSafety.SAFE, CommandSafety.READ_ONLY)


def is_safe_command(argv: list[str]) -> bool:
    return classify_command(argv) == CommandSafety.SAFE


# ═══════════════════════════════════════════════════════════════════════════════
# Cordis Component
# ═══════════════════════════════════════════════════════════════════════════════

class BashParserComponent:
    """Agent-plane bash parser and command safety service.

    Provides AST node types, ``parse_command``, ``extract_all_commands``,
    ``classify_command``, ``get_command_safety``, ``is_read_only_command``,
    and ``is_safe_command`` for shell command analysis and permission checks.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            # AST nodes
            "Redirect": Redirect,
            "SimpleCommand": SimpleCommand,
            "Pipeline": Pipeline,
            "CommandList": CommandList,
            "CommandListEntry": CommandListEntry,
            "Subshell": Subshell,
            "ASTNode": ASTNode,
            # Parser
            "ParseResult": ParseResult,
            "parse_command": parse_command,
            "extract_all_commands": extract_all_commands,
            # Safety
            "CommandSafety": CommandSafety,
            "SAFE_COMMANDS": SAFE_COMMANDS,
            "READ_ONLY_COMMANDS": READ_ONLY_COMMANDS,
            "WRITE_COMMANDS": WRITE_COMMANDS,
            "DESTRUCTIVE_COMMANDS": DESTRUCTIVE_COMMANDS,
            "DANGEROUS_COMMANDS": DANGEROUS_COMMANDS,
            "classify_command": classify_command,
            "get_command_safety": get_command_safety,
            "is_read_only_command": is_read_only_command,
            "is_safe_command": is_safe_command,
        }
        dispose = ctx.parent.register("bash_parser", service)
        return dispose


component = BashParserComponent()