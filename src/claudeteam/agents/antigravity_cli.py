"""Google Antigravity CLI (`agy`) adapter.

Install: `curl -fsSL https://antigravity.google/cli/install.sh | bash`
         (a single Go binary at ~/.local/bin/agy — not an npm package)
Auth: Google sign-in. Over SSH the CLI prints an OAuth URL and takes the
      code back, and keeps the token in a file under HOME instead of the
      system keyring. GEMINI_API_KEY / AGY_ADC_AUTH also work.

`--dangerously-skip-permissions` auto-approves every tool call (agy has no
`--yolo`), matching claude-code's flag of the same name so the pane runs
unattended.

`model` is honoured only when it is an agy slug (`gemini-…`): agy exits
non-zero on an unknown `--model` instead of falling back, so a team
default like `opus` must not reach it. Anything else falls through to
agy's own configured model.
"""
from __future__ import annotations

import shlex

from .base import CliAdapter, MULTILINE_SUBMIT_KEYS, SPINNER_CHARS
from .claude_code import agent_home


# agy slugs look like `gemini-3.8-flash-high`; `agy models` lists them.
_AGY_MODEL_PREFIXES = ("gemini-",)


def _agy_model(model: str) -> str | None:
    if model and model.startswith(_AGY_MODEL_PREFIXES):
        return model
    return None


class AntigravityCliAdapter(CliAdapter):
    def spawn_cmd(self, agent: str, model: str) -> str:
        # HOME=<agent_home> isolates each pane's ~/.gemini (conversations,
        # settings, GEMINI.md) and its file-based token store, so siblings
        # don't share one conversation history or clobber one auth cache.
        # AGY_CLI_DISABLE_AUTO_UPDATE stops every pane from racing to
        # replace the same ~/.local/bin/agy in the background.
        # agy has no --name flag; tag agent identity via env so /proc and
        # log scrapers can correlate output with which pane.
        args = ["agy", "--dangerously-skip-permissions"]
        m = _agy_model(model)
        if m:
            args += ["--model", m]
        return (
            f"HOME={shlex.quote(agent_home(agent))} "
            f"AGY_CLI_DISABLE_AUTO_UPDATE=1 AGY_AGENT={shlex.quote(agent)} "
            + " ".join(shlex.quote(a) for a in args)
        )

    def display_model(self, model: str) -> str:
        # Only gemini-* slugs reach agy via --model; anything else runs on
        # agy's own configured model, so don't label the agent with a
        # model it isn't running.
        return _agy_model(model) or "agy 自身配置 (/model)"

    def native_memory_path(self, agent: str) -> str:
        # agy loads ~/.gemini/GEMINI.md as an always-on global rule (same
        # file as gemini-cli; per-agent HOME keeps them apart). Global
        # rules are read when a conversation starts, not after agy's own
        # context summarization, so a mid-session anchor change still
        # needs a reidentify inject — native_memory_reloads stays False.
        return f"{agent_home(agent)}/.gemini/GEMINI.md"

    def ready_markers(self) -> list[str]:
        return ["Antigravity CLI"]

    def busy_markers(self) -> list[str]:
        return [*SPINNER_CHARS, "Thinking", "Running", "esc to interrupt"]

    def process_name(self) -> str:
        return "agy"

    def submit_keys(self) -> list[str]:
        return list(MULTILINE_SUBMIT_KEYS)
