"""Tests for `claudeteam task` subcommand dispatcher."""
from __future__ import annotations

import io

from helpers import isolated_env, run_cli, attr_patch
from claudeteam.commands import task as task_cmd
from claudeteam.runtime import tmux as tmux_mod, wake as wake_mod
from claudeteam.runtime import pane_probe as pp_mod
from claudeteam.store import local_facts, tasks


# ── create ────────────────────────────────────────────────────────


def test_task_create_minimal():
    with isolated_env():
        rc, out, _ = run_cli(["task", "create", "worker", "do task X"])
        assert rc == 0
        assert "created T-1" in out
        rows = tasks.list_tasks()
        assert rows[0]["title"] == "do task X"
        assert rows[0]["assignee"] == "worker"


def test_task_create_with_by_and_desc():
    with isolated_env():
        run_cli(["task", "create", "worker", "task name",
              "--by", "manager", "--desc", "root cause Y"])
        t = tasks.list_tasks()[0]
        assert t["creator"] == "manager"
        assert t["description"] == "root cause Y"


def test_task_create_missing_args_returns_one():
    with isolated_env():
        rc, _, err = run_cli(["task", "create", "worker"])
        assert rc == 1
        assert "usage:" in err


# ── update ────────────────────────────────────────────────────────


def test_task_update_status():
    with isolated_env():
        tasks.create("w", "x")
        rc, out, _ = run_cli(["task", "update", "T-1", "--status", "进行中"])
        assert rc == 0
        assert tasks.get("T-1")["status"] == "进行中"


def test_task_update_invalid_status_returns_one():
    with isolated_env():
        tasks.create("w", "x")
        rc, _, err = run_cli(["task", "update", "T-1", "--status", "bogus"])
        assert rc == 1
        assert "invalid status" in err


def test_task_update_unknown_id_returns_one():
    with isolated_env():
        rc, _, err = run_cli(["task", "update", "T-99", "--status", "已完成"])
        assert rc == 1
        assert "no such task" in err


def test_task_update_can_reassign_and_retitle():
    with isolated_env():
        tasks.create("w1", "old")
        run_cli(["task", "update", "T-1", "--assignee", "w2", "--title", "new"])
        t = tasks.get("T-1")
        assert t["assignee"] == "w2"
        assert t["title"] == "new"


# ── done shortcut ────────────────────────────────────────────────


def test_task_done_marks_completed():
    with isolated_env():
        tasks.create("w", "x")
        rc, out, _ = run_cli(["task", "done", "T-1"])
        assert rc == 0
        t = tasks.get("T-1")
        assert t["status"] == "已完成"
        assert t["completed_at"] is not None


# ── list / get ────────────────────────────────────────────────────


def test_task_list_shows_count_and_each_row():
    with isolated_env():
        tasks.create("w", "first task")
        tasks.create("w", "second task")
        rc, out, _ = run_cli(["task", "list"])
        assert rc == 0
        assert "2 tasks" in out
        assert "first task" in out and "second task" in out


def test_task_list_filter_by_status_and_assignee():
    with isolated_env():
        tasks.create("alice", "a-task")
        tasks.create("bob", "b-task")
        tasks.create("alice", "a-done")
        tasks.update("T-3", status="已完成")

        rc, out, _ = run_cli(["task", "list", "--assignee", "alice"])
        assert rc == 0
        assert "a-task" in out and "a-done" in out
        assert "b-task" not in out

        rc, out, _ = run_cli(["task", "list", "--status", "已完成"])
        assert rc == 0
        assert "a-done" in out
        assert "a-task" not in out


def test_task_get_existing_renders_full_card():
    with isolated_env():
        tasks.create("w", "task one", description="d")
        rc, out, _ = run_cli(["task", "get", "T-1"])
        assert rc == 0
        assert "T-1" in out and "task one" in out
        assert "desc: d" in out


# ── dispatcher ───────────────────────────────────────────────────


def test_task_unknown_subcommand_returns_one():
    rc, _, err = run_cli(["task", "invent"])
    assert rc == 1
    assert "unknown task subcommand" in err


# ── intent ────────────────────────────────────────────────────────


def test_task_intent_create_and_get():
    with isolated_env():
        rc, out, _ = run_cli(["task", "intent", "create", "把首页改深色",
                              "--src", "msg_9"])
        assert rc == 0 and "I-1" in out
        rc, out, _ = run_cli(["task", "intent", "get", "I-1"])
        assert rc == 0
        assert "把首页改深色" in out


def test_task_create_with_intent_backlink():
    with isolated_env():
        tasks.create_intent("原话")            # I-1
        run_cli(["task", "create", "w", "子任务", "--intent", "I-1"])
        assert tasks.get("T-1")["intent_id"] == "I-1"


def test_task_intent_get_unknown_returns_one():
    with isolated_env():
        rc, _, err = run_cli(["task", "intent", "get", "I-99"])
        assert rc == 1
        assert "no such intent" in err


# ── pause / approve / reject ──────────────────────────────────────


def _make_in_progress(assignee="w"):
    tasks.create(assignee, "t")
    tasks.update("T-1", status="进行中")


def test_task_pause_suspends_and_routes_to_approver():
    with isolated_env():
        _make_in_progress()
        rc, out, _ = run_cli(["task", "pause", "T-1", "--note", "要拍板",
                              "--by", "w"])
        assert rc == 0 and "需审批" in out
        assert tasks.get("T-1")["status"] == "需审批"
        # an approval-request message lands in the boss inbox, tagged task_id
        msgs = local_facts.list_messages("user")
        assert any(m["task_id"] == "T-1" for m in msgs)


def test_task_pause_non_in_progress_returns_one():
    with isolated_env():
        tasks.create("w", "t")                # 待处理
        rc, _, err = run_cli(["task", "pause", "T-1"])
        assert rc == 1
        assert "cannot pause" in err


def test_task_approve_continue():
    with isolated_env():
        _make_in_progress()
        run_cli(["task", "pause", "T-1"])
        rc, out, _ = run_cli(["task", "approve", "T-1"])
        assert rc == 0
        assert tasks.get("T-1")["status"] == "进行中"
        # decision echoed back to the assignee inbox
        assert any(m["task_id"] == "T-1" for m in local_facts.list_messages("w"))


def test_task_approve_done():
    with isolated_env():
        _make_in_progress()
        run_cli(["task", "pause", "T-1"])
        rc, _, _ = run_cli(["task", "approve", "T-1", "--done"])
        assert rc == 0
        assert tasks.get("T-1")["status"] == "已完成"


def test_task_approve_note_reaches_receipt_and_audit():
    """The verdict must ride the gated channel — assignee receipt and
    audit row both carry `--note`, and the task's approval_note holds it
    for the anchor to surface."""
    with isolated_env():
        _make_in_progress()
        run_cli(["task", "pause", "T-1", "--note", "第三行写什么？"])
        rc, _, _ = run_cli(["task", "approve", "T-1",
                            "--note", "写鱼香肉丝"])
        assert rc == 0
        assert tasks.get("T-1")["approval_note"] == "写鱼香肉丝"
        receipts = [m for m in local_facts.list_messages("w")
                    if m["task_id"] == "T-1"]
        assert any("写鱼香肉丝" in m["content"] for m in receipts)
        logs = local_facts.list_logs("w")
        assert any("写鱼香肉丝" in r["content"] for r in logs)


def test_task_approve_non_suspended_returns_one():
    with isolated_env():
        _make_in_progress()
        rc, _, err = run_cli(["task", "approve", "T-1"])
        assert rc == 1
        assert "cannot approve" in err


def test_task_reject_rework_with_feedback():
    with isolated_env():
        _make_in_progress()
        run_cli(["task", "pause", "T-1"])
        rc, _, _ = run_cli(["task", "reject", "T-1", "方向", "错了"])
        assert rc == 0
        t = tasks.get("T-1")
        assert t["status"] == "进行中"
        assert t["approval_note"] == "方向 错了"


def test_task_reject_cancel():
    with isolated_env():
        _make_in_progress()
        run_cli(["task", "pause", "T-1"])
        rc, _, _ = run_cli(["task", "reject", "T-1", "不做了", "--cancel"])
        assert rc == 0
        assert tasks.get("T-1")["status"] == "已取消"


def test_task_update_cannot_bypass_gate_via_cli():
    with isolated_env():
        _make_in_progress()
        run_cli(["task", "pause", "T-1"])
        rc, _, err = run_cli(["task", "update", "T-1", "--status", "已完成"])
        assert rc == 1
        assert "需审批" in err
        assert tasks.get("T-1")["status"] == "需审批"


def test_task_transition_writes_audit_log():
    with isolated_env():
        _make_in_progress()
        run_cli(["task", "pause", "T-1"])
        run_cli(["task", "approve", "T-1", "--done"])
        logs = local_facts.list_logs("w")
        kinds = [(l["type"], l["ref"]) for l in logs]
        assert ("task_transition", "T-1") in kinds


def test_task_reject_non_suspended_returns_one():
    with isolated_env():
        _make_in_progress()                       # 进行中, not 需审批
        rc, _, err = run_cli(["task", "reject", "T-1", "无效打回"])
        assert rc == 1
        assert "cannot reject" in err
        assert tasks.get("T-1")["status"] == "进行中"


def test_task_reject_rework_echoes_to_assignee_and_logs():
    with isolated_env():
        _make_in_progress()
        run_cli(["task", "pause", "T-1"])
        run_cli(["task", "reject", "T-1", "方向错了"])
        # decision echoes back to the assignee inbox, tagged with task_id
        assert any(m["task_id"] == "T-1"
                   for m in local_facts.list_messages("w"))
        # and the transition is audited
        kinds = [(l["type"], l["ref"]) for l in local_facts.list_logs("w")]
        assert ("task_transition", "T-1") in kinds


def test_task_pause_routes_to_explicit_approver_via_to():
    """`--to manager` sends the approval request to that inbox (not boss),
    and records awaiting=manager on the task."""
    with isolated_env():
        _make_in_progress()
        run_cli(["task", "pause", "T-1", "--note", "拍板", "--to", "manager"])
        assert tasks.get("T-1")["awaiting"] == "manager"
        assert any(m["task_id"] == "T-1"
                   for m in local_facts.list_messages("manager"))
        # boss inbox should NOT receive it when routed elsewhere
        assert not any(m["task_id"] == "T-1"
                       for m in local_facts.list_messages("user"))


def test_task_intent_create_empty_returns_one():
    with isolated_env():
        rc, _, err = run_cli(["task", "intent", "create", "   "])
        assert rc == 1
        assert "empty" in err


# ── gate: no CLI path may bypass the 需审批 suspend ────────────────


def test_task_done_shortcut_cannot_bypass_gate():
    """`task done` is sugar for `update --status 已完成`; on a suspended task
    it must hit the same gate and refuse."""
    with isolated_env():
        _make_in_progress()
        run_cli(["task", "pause", "T-1"])
        rc, _, err = run_cli(["task", "done", "T-1"])
        assert rc == 1
        assert "需审批" in err
        assert tasks.get("T-1")["status"] == "需审批"


def test_task_update_cannot_force_into_suspend_via_cli():
    with isolated_env():
        _make_in_progress()                       # 进行中
        rc, _, err = run_cli(["task", "update", "T-1", "--status", "需审批"])
        assert rc == 1
        assert "需审批" in err
        assert tasks.get("T-1")["status"] == "进行中"


# ── live task updates ─────────────────────────────────────────────


def _capture_injects():
    """Return (sink, fake_inject) recording every wake.inject_and_confirm call."""
    sink: list[dict] = []

    def fake_inject(target, adapter, text):
        sink.append({"target": target, "text": text, "submit_keys": adapter.submit_keys()})

    return sink, fake_inject


def test_notify_idle_agent_skips_reloading_cli():
    """claude-code re-reads its native file after /compact, so the disk
    rewrite already reaches it — no pane inject."""
    with isolated_env(team={"agents": {"worker_cc": {"cli": "claude-code"}}}):
        sink, fake_inject = _capture_injects()
        with attr_patch(wake_mod, inject_and_confirm=fake_inject), \
             attr_patch(tmux_mod, has_session=lambda s: True,
                        has_window=lambda t: True), \
             attr_patch(pp_mod, probe=lambda t: pp_mod.IDLE):
            task_cmd._notify_idle_agent("worker_cc", "task update")
        assert sink == []


def test_codex_gets_changed_anchor_and_approval_without_initialization():
    with isolated_env(team={"agents": {"worker_codex": {"cli": "codex-cli"}}}):
        intent_id = tasks.create_intent("将结账改为两步")
        task_id = tasks.create("worker_codex", "结账", intent_id=intent_id)
        sink, fake_inject = _capture_injects()
        with attr_patch(wake_mod, inject_and_confirm=fake_inject), \
             attr_patch(tmux_mod, has_session=lambda s: True,
                        has_window=lambda t: True), \
             attr_patch(pp_mod, probe=lambda t: pp_mod.IDLE):
            assert run_cli(["task", "update", task_id, "--status", "进行中"])[0] == 0
            assert run_cli(["task", "update", task_id, "--title", "更新标题"])[0] == 0
            assert len(sink) == 1
            assert tasks.pause(task_id, awaiting="user", approval_note="两步还是三步？")
            assert run_cli(["task", "approve", task_id, "--note", "两步"])[0] == 0
            assert run_cli(["task", "done", task_id])[0] == 0
        assert len(sink) == 3
        assert all(item["target"].window == "worker_codex" for item in sink)
        assert all(item["submit_keys"] for item in sink)
        assert "将结账改为两步" in sink[0]["text"]
        assert "Latest verdict：两步" in sink[1]["text"]
        receipt = local_facts.list_messages("worker_codex")[0]
        assert receipt["local_id"] in sink[1]["text"]
        assert "先前的任务锚点已失效" in sink[2]["text"]
        for item in sink:
            assert "You are worker_codex" not in item["text"]
            assert "claudeteam status" not in item["text"]
            assert "For EACH unread inbox message" not in item["text"]


def test_notify_idle_agent_skips_busy_pane():
    """A busy pane (mid-turn) must never be derailed — idle gate refuses."""
    with isolated_env(team={"agents": {"worker_codex": {"cli": "codex-cli"}}}):
        sink, fake_inject = _capture_injects()
        with attr_patch(wake_mod, inject_and_confirm=fake_inject), \
             attr_patch(tmux_mod, has_session=lambda s: True,
                        has_window=lambda t: True), \
             attr_patch(pp_mod, probe=lambda t: pp_mod.BUSY):
            task_cmd._notify_idle_agent("worker_codex", "task update")
        assert sink == []


def test_codex_receives_approval_for_task_without_intent_anchor():
    with isolated_env(team={"agents": {"worker_codex": {"cli": "codex-cli"}}}):
        task_id = tasks.create("worker_codex", "结账")
        assert tasks.update(task_id, status="进行中")
        assert tasks.pause(task_id, awaiting="user", approval_note="需要审批")
        sink, fake_inject = _capture_injects()
        with attr_patch(wake_mod, inject_and_confirm=fake_inject), \
             attr_patch(tmux_mod, has_session=lambda s: True,
                        has_window=lambda t: True), \
             attr_patch(pp_mod, probe=lambda t: pp_mod.IDLE):
            assert run_cli(["task", "approve", task_id, "--done"])[0] == 0
        assert len(sink) == 1
        receipt = local_facts.list_messages("worker_codex")[0]
        assert f'claudeteam read {receipt["local_id"]}' in sink[0]["text"]
        assert "任务锚点" not in sink[0]["text"]


def test_notify_idle_agent_skips_when_not_ready():
    """No ready marker (dormant / dead pane) → nothing to inject into."""
    with isolated_env(team={"agents": {"worker_codex": {"cli": "codex-cli"}}}):
        sink, fake_inject = _capture_injects()
        with attr_patch(wake_mod, inject_and_confirm=fake_inject), \
             attr_patch(tmux_mod, has_session=lambda s: True,
                        has_window=lambda t: True), \
             attr_patch(pp_mod, probe=lambda t: pp_mod.DEAD):
            task_cmd._notify_idle_agent("worker_codex", "task update")
        assert sink == []


def test_notify_idle_agent_best_effort_when_no_session():
    """No tmux session yet (agents not started) → silent no-op, no raise."""
    with isolated_env(team={"agents": {"worker_codex": {"cli": "codex-cli"}}}):
        sink, fake_inject = _capture_injects()
        with attr_patch(wake_mod, inject_and_confirm=fake_inject), \
             attr_patch(tmux_mod, has_session=lambda s: False,
                        has_window=lambda t: True), \
             attr_patch(pp_mod, probe=lambda t: pp_mod.IDLE):
            task_cmd._notify_idle_agent("worker_codex", "task update")
        assert sink == []


def test_notify_idle_agent_swallows_unknown_agent():
    """A ghost agent (not in team.json) makes adapter_for_agent raise
    KeyError; best-effort contract swallows it so the task command that
    triggered the refresh still succeeds."""
    with isolated_env(team={"agents": {"worker_codex": {"cli": "codex-cli"}}}):
        sink, fake_inject = _capture_injects()
        with attr_patch(wake_mod, inject_and_confirm=fake_inject):
            task_cmd._notify_idle_agent("ghost", "task update")   # must not raise
        assert sink == []


# ── intent --by attribution ───────────────────────────────────────


def test_task_intent_create_by_attributes_creator():
    """--by stamps the real author; without it the intent stays 'user'
    (the boss-verbatim default)."""
    with isolated_env():
        run_cli(["task", "intent", "create", "manager 代记的派生需求",
                 "--by", "manager"])
        assert tasks.get_intent("I-1")["creator"] == "manager"
        run_cli(["task", "intent", "create", "老板逐字原话"])
        assert tasks.get_intent("I-2")["creator"] == "user"


# ── void ──────────────────────────────────────────────────────────


def test_task_void_retires_completed_task():
    with isolated_env():
        run_cli(["task", "create", "w", "重复活"])
        run_cli(["task", "done", "T-1"])
        rc, out, _ = run_cli(["task", "void", "T-1", "--note", "重复，作废",
                              "--by", "manager"])
        assert rc == 0 and "voided T-1" in out
        t = tasks.get("T-1")
        assert t["status"] == "已取消"
        assert t["approval_note"] == "重复，作废"


def test_task_void_unknown_or_already_cancelled_returns_one():
    with isolated_env():
        rc, _, err = run_cli(["task", "void", "T-404"])
        assert rc == 1 and "cannot void" in err
        run_cli(["task", "create", "w", "x"])
        run_cli(["task", "void", "T-1"])
        rc, _, err = run_cli(["task", "void", "T-1"])   # already 已取消
        assert rc == 1 and "cannot void" in err


def test_task_void_writes_audit_log():
    with isolated_env():
        run_cli(["task", "create", "w", "x"])
        run_cli(["task", "done", "T-1"])
        run_cli(["task", "void", "T-1", "--note", "作废"])
        kinds = [(l["type"], l["ref"]) for l in local_facts.list_logs("w")]
        assert ("task_transition", "T-1") in kinds


# ── auto-memory on task lifecycle ──────────────────────────────────


def test_create_auto_records_task_assigned_to_assignee():
    from claudeteam.store import memory
    with isolated_env():
        run_cli(["task", "intent", "create", "老板原话"])          # I-1
        run_cli(["task", "create", "worker_cc", "做 X", "--by", "manager", "--intent", "I-1"])
        rows = memory.list_recent("worker_cc")
    assert len(rows) == 1
    assert rows[0]["kind"] == "task_assigned"
    assert "T-1" in rows[0]["content"] and "做 X" in rows[0]["content"]
    assert rows[0]["ref"] == "T-1"


def test_done_auto_records_task_completed_once():
    from claudeteam.store import memory
    with isolated_env():
        run_cli(["task", "create", "worker_cc", "活"])
        run_cli(["task", "done", "T-1"])
        run_cli(["task", "done", "T-1"])      # idempotent re-assert
        rows = memory.list_recent("worker_cc")
    completed = [r for r in rows if r["kind"] == "task_completed"]
    assert len(completed) == 1               # NOT double-recorded
    assert "已完成" in completed[0]["content"] and completed[0]["ref"] == "T-1"


def test_pause_auto_records_blocker():
    from claudeteam.store import memory
    with isolated_env():
        run_cli(["task", "create", "worker_cc", "活"])
        run_cli(["task", "update", "T-1", "--status", "进行中"])
        run_cli(["task", "pause", "T-1", "--note", "等老板拍板", "--to", "user"])
        rows = memory.list_recent("worker_cc")
    blockers = [r for r in rows if r["kind"] == "blocker"]
    assert len(blockers) == 1
    assert "需审批" in blockers[0]["content"] and "等老板拍板" in blockers[0]["content"]


def test_approve_done_auto_records_task_completed():
    from claudeteam.store import memory
    with isolated_env():
        run_cli(["task", "create", "worker_cc", "活"])
        run_cli(["task", "update", "T-1", "--status", "进行中"])
        run_cli(["task", "pause", "T-1", "--note", "q"])
        run_cli(["task", "approve", "T-1", "--done", "--note", "ok"])
        rows = memory.list_recent("worker_cc")
    assert any(r["kind"] == "task_completed" and r["ref"] == "T-1" for r in rows)


def test_auto_memory_is_best_effort_never_fails_command():
    """A memory write blowing up must not fail the task command — _auto_memory
    swallows. Force memory.append to raise and verify create still rc==0."""
    from claudeteam.store import memory as memory_mod

    def boom(*a, **k):
        raise RuntimeError("disk full")
    with isolated_env():
        with attr_patch(memory_mod, append=boom):
            rc, out, _ = run_cli(["task", "create", "worker_cc", "活"])
        assert rc == 0 and "created T-1" in out
        assert tasks.get("T-1") is not None        # task itself persisted
