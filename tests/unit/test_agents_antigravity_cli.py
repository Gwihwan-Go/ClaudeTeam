"""Tests for agents/antigravity_cli.py — Google Antigravity CLI (`agy`) adapter shape."""
from __future__ import annotations

from claudeteam.agents.antigravity_cli import AntigravityCliAdapter
from claudeteam.agents import known_clis, get_adapter


def test_spawn_cmd_skips_permissions_and_tags_agent():
    """agy has no --yolo; --dangerously-skip-permissions is its auto-approve
    so the pane runs unattended. Agent name tagged via env for /proc."""
    cmd = AntigravityCliAdapter().spawn_cmd("worker_agy", "")
    assert "--dangerously-skip-permissions" in cmd
    assert "AGY_AGENT=worker_agy" in cmd
    assert cmd.split("AGY_AGENT=worker_agy ", 1)[1].startswith("agy ")


def test_spawn_cmd_disables_auto_update():
    """Every pane self-updating the same ~/.local/bin/agy would race."""
    cmd = AntigravityCliAdapter().spawn_cmd("worker_agy", "")
    assert "AGY_CLI_DISABLE_AUTO_UPDATE=1" in cmd


def test_spawn_cmd_passes_gemini_slug_as_model():
    cmd = AntigravityCliAdapter().spawn_cmd("worker_agy", "gemini-3.8-flash-high")
    assert "--model gemini-3.8-flash-high" in cmd


def test_spawn_cmd_drops_non_agy_model():
    """agy exits non-zero on an unknown --model rather than falling back, so
    a team default like `opus` must never reach it."""
    cmd = AntigravityCliAdapter().spawn_cmd("worker_agy", "opus")
    assert "--model" not in cmd
    assert "opus" not in cmd


def test_display_model_matches_what_agy_runs():
    a = AntigravityCliAdapter()
    assert a.display_model("gemini-3.8-flash-high") == "gemini-3.8-flash-high"
    assert a.display_model("opus") != "opus"
    assert a.display_model("") != ""


def test_spawn_cmd_quotes_agent_name_with_special_chars():
    cmd = AntigravityCliAdapter().spawn_cmd("with space", "")
    assert "'with space'" in cmd or "with\\ space" in cmd


def test_spawn_cmd_sets_per_agent_home():
    """HOME=<agent_home> isolates each pane's ~/.gemini (conversations,
    GEMINI.md) and agy's file-based token store."""
    from claudeteam.agents.claude_code import agent_home
    cmd = AntigravityCliAdapter().spawn_cmd("worker_agy", "")
    assert f"HOME={agent_home('worker_agy')}" in cmd


def test_native_memory_path_is_gemini_md_under_agent_home():
    from claudeteam.agents.claude_code import agent_home
    path = AntigravityCliAdapter().native_memory_path("worker_agy")
    assert path == f"{agent_home('worker_agy')}/.gemini/GEMINI.md"


def test_native_memory_does_not_reload_mid_session():
    assert AntigravityCliAdapter().native_memory_reloads() is False


def test_busy_markers_include_spinner():
    assert "⣾" in AntigravityCliAdapter().busy_markers()


def test_process_name_is_agy():
    """/proc/<pid>/comm of the installed binary is `agy`; health.py also
    uses it for the `shutil.which` PATH check."""
    assert AntigravityCliAdapter().process_name() == "agy"


def test_submit_keys_use_multiline_form():
    keys = AntigravityCliAdapter().submit_keys()
    assert keys[0] == "M-Enter"
    assert "Enter" in keys


def test_registered_under_both_names():
    """`antigravity-cli` and the binary name `agy` are both valid `cli` values."""
    assert "antigravity-cli" in known_clis()
    assert isinstance(get_adapter("antigravity-cli"), AntigravityCliAdapter)
    assert get_adapter("agy") is get_adapter("antigravity-cli")
