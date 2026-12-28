"""CliAdapter — abstract base for agent CLI integrations.

Each concrete adapter knows how to:
  - build the shell command that spawns the CLI in a tmux pane,
  - declare which strings indicate the CLI is ready vs. busy,
  - declare its process name (for /proc walkers),
  - declare which keys submit a queued line of input.

Stripped of the old-tree extras (env_overrides, thinking_init_hint,
CliCapabilities dataclass, proxy prefix wiring).  Those return when a
concrete capability needs them, not before.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


# Braille-pattern spinner glyphs that every Ink/Rich/Bubbletea-style CLI
# uses for "I'm busy" indication. Concrete adapters splice this into their
# own busy_markers() return.
SPINNER_CHARS = ("⣾", "⣽", "⣻", "⢿", "⡿", "⣟", "⣯", "⣷")


# Submit-key sequence for multi-line CLIs (Codex / Kimi use Ink + prompt_toolkit
# style multi-line input where Enter inserts a newline, M-Enter commits the
# buffer). Plain `Enter` is kept as a fallback for single-line edge cases.
MULTILINE_SUBMIT_KEYS = ("M-Enter", "Enter", "C-m", "C-j")


class CliAdapter(ABC):
    @abstractmethod
    def spawn_cmd(self, agent: str, model: str) -> str:
        """Full shell command (will be sent to a tmux pane via send-keys)."""

    @abstractmethod
    def ready_markers(self) -> list[str]:
        """If any string here appears in the pane, CLI UI is ready."""

    @abstractmethod
    def busy_markers(self) -> list[str]:
        """If any string here appears at the pane tail, the agent is busy."""

    @abstractmethod
    def process_name(self) -> str:
        """/proc/<pid>/comm value; used to find the CLI process under a pane."""

    def submit_keys(self) -> list[str]:
        """Tmux keys to try in order to commit a line of input.

        Default: plain Enter / C-m / C-j.  Multi-line CLIs (Codex, Kimi)
        override to lead with M-Enter.
        """
        return ["Enter", "C-m", "C-j"]

    def display_model(self, model: str) -> str:
        """Human-facing model label for the agent's identity file.

        Default: the resolved team/argv `model` verbatim — correct for
        CLIs that actually run it (claude-code). CLIs that ignore that
        value and pick their own model from env/config (gemini / qwen /
        kimi) or only honour it conditionally (codex) override this, so a
        worker isn't told it's running 'opus' when it's really on its
        CLI's own configured model.
        """
        return model or "默认"

    def native_memory_reloads(self) -> bool:
        """True if the CLI re-reads its native memory file from disk on its
        own, mid-session, after a context compaction — so rewriting the
        on-disk anchor (`identity.refresh_native_memory`) actually reaches
        the running agent.

        Default False: most CLIs only load the file once at session start
        and never re-read it, so a mid-session anchor rewrite is invisible
        to the live context. ClaudeTeam sends changed anchors to idle panes
        for those CLIs (see `commands.task._refresh_anchor`). claude-code
        (re-reads CLAUDE.md after /compact) and gemini (every-prompt +
        /memory reload) override to True.
        """
        return False

    def native_memory_path(self, agent: str) -> str | None:
        """Absolute path to this CLI's own always-loaded memory file
        (e.g. claude-code's ~/.claude/CLAUDE.md), or None if the CLI has
        no such file. When set, `agents.identity.write` renders the
        agent's identity + standing remember policy + memory digest there
        so it's loaded natively on every session and survives the CLI's
        /compact (unlike the one-shot init prompt).

        Default None — an adapter opts in by overriding once it has a
        per-agent HOME to anchor the file into (otherwise AGENTS.md /
        GEMINI.md in the shared working dir would collide across panes).
        Adapters that don't override keep relying on the init-prompt
        memory injection instead.
        """
        return None
