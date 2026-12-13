#!/usr/bin/env python3
"""agent-team 统一 CLI 入口（Python 3.11+，零第三方依赖）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 确保可以直接通过 `python3 scripts/agentteam.py` 运行
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from lib.board_index import RUN_STATES, cmd_board_event
from lib.context import AppContext, UsageError, resolve_repo_root
from lib.execution_gates import cmd_verify_merge, cmd_verify_release
from lib.git_utils import GitError
from lib.project_cmd import cmd_adr_index, cmd_board, cmd_doctor, cmd_init, cmd_ledger, cmd_upgrade
from lib.security_cmd import cmd_commit_msg, cmd_guard, cmd_scope, cmd_secrets
from lib.state_branch_cmd import cmd_state
from lib.state_cmd import cmd_check, cmd_transition
from lib.toml_io import FrontMatterError
from lib.validate_cmd import cmd_validate
from lib.workitem_cmd import (
    cmd_findings,
    cmd_gate,
    cmd_hash,
    cmd_new,
    cmd_next_id,
    cmd_scaffold,
)


def _add_common_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo", default=argparse.SUPPRESS, help="项目仓库根目录（默认为 git 仓库根）")
    parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="输出 JSON 格式")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentteam",
        description="agent-team 9 角色 AI 研发团队框架 CLI",
    )
    parser.add_argument("--repo", default=None, help="项目仓库根目录（默认为 git 仓库根）")
    parser.add_argument("--json", action="store_true", default=False, help="输出 JSON 格式")

    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", help="在项目中初始化 agent-team 配置与钩子")
    _add_common_flags(p_init)
    p_init.add_argument("--kind", choices=("greenfield", "brownfield"), default="greenfield")
    p_init.add_argument("--name", default=None, help="项目名称")
    p_init.add_argument("--force", action="store_true", help="覆盖已存在的配置文件")
    p_init.set_defaults(func=cmd_init)

    # upgrade
    p_upg = sub.add_parser("upgrade", help="用全局框架更新项目 .agent-team/kit/")
    _add_common_flags(p_upg)
    p_upg.add_argument("--yes", action="store_true", help="确认跨 MAJOR 版本升级")
    p_upg.set_defaults(func=cmd_upgrade)

    # next-id
    p_nid = sub.add_parser("next-id", help="分配下一个工作项 ID")
    _add_common_flags(p_nid)
    p_nid.add_argument("type", choices=("req", "bug", "debt", "inc"))
    p_nid.set_defaults(func=cmd_next_id)

    # new
    p_new = sub.add_parser("new", help="创建新工作项")
    _add_common_flags(p_new)
    p_new.add_argument("type", choices=("req", "bug", "debt", "inc"))
    p_new.add_argument("slug", help="小写英文与连字符")
    p_new.add_argument("--title", required=True, help="工作项标题")
    p_new.add_argument("--tier", choices=("S", "M", "L"), default="M")
    p_new.add_argument("--priority", choices=("P0", "P1", "P2", "P3"), default="P1")
    ui_group = p_new.add_mutually_exclusive_group()
    ui_group.add_argument("--ui", dest="ui", action="store_true", default=False)
    ui_group.add_argument("--no-ui", dest="ui", action="store_false")
    p_new.add_argument("--sensitive", action="store_true", default=False)
    p_new.add_argument("--severity", choices=("S1", "S2", "S3", "S4"), default="")
    p_new.add_argument("--parent", default="")
    p_new.add_argument("--branch", action="store_true", default=False)
    p_new.set_defaults(func=cmd_new)

    # scaffold
    p_sc = sub.add_parser("scaffold", help="从模板生成制品文件")
    _add_common_flags(p_sc)
    p_sc.add_argument("id", help="工作项 ID")
    p_sc.add_argument("artifact", help="制品 ID")
    p_sc.add_argument("--role", default=None, help="接手方角色（handoff 用）")
    p_sc.add_argument("--target", default=None, help="被验收制品（handoff 用）")
    p_sc.add_argument("--gate", default=None, help="闸门 ID")
    p_sc.add_argument("--adr-slug", default=None, help="ADR slug（adr 用）")
    p_sc.set_defaults(func=cmd_scaffold)

    # hash
    p_hash = sub.add_parser("hash", help="打印文件的 <名称>@<短hash>")
    _add_common_flags(p_hash)
    p_hash.add_argument("paths", nargs="+")
    p_hash.set_defaults(func=cmd_hash)

    # validate
    p_val = sub.add_parser("validate", help="校验工作项制品")
    _add_common_flags(p_val)
    p_val.add_argument("ids", nargs="*", help="工作项 ID 列表")
    p_val.add_argument("--all", action="store_true", help="校验所有工作项")
    p_val.add_argument("--artifact", default=None, help="仅校验指定制品")
    p_val.set_defaults(func=cmd_validate)

    # check
    p_chk = sub.add_parser("check", help="干跑检查当前状态可用的迁移")
    _add_common_flags(p_chk)
    p_chk.add_argument("id", help="工作项 ID")
    p_chk.add_argument("--to", default=None, help="只检查指定目标状态")
    p_chk.set_defaults(func=cmd_check)

    # transition
    p_tr = sub.add_parser("transition", help="执行状态迁移")
    _add_common_flags(p_tr)
    p_tr.add_argument("id", help="工作项 ID")
    p_tr.add_argument("to", help="目标状态（resume 表示从 blocked/on_hold 恢复）")
    p_tr.add_argument("--by", required=True, help="操作者（cto 或 human）")
    p_tr.add_argument("--reason", required=True, help="迁移依据")
    p_tr.add_argument("--dry-run", action="store_true", help="仅检查不写入")
    p_tr.add_argument("--blocked-reason", default="", help="阻塞原因")
    p_tr.add_argument("--unblock-by", default="", help="解除阻塞的角色或 human")
    p_tr.set_defaults(func=cmd_transition)

    # findings
    p_find = sub.add_parser("findings", help="汇总工作项发现项")
    _add_common_flags(p_find)
    p_find.add_argument("id", help="工作项 ID")
    p_find.add_argument("--open", action="store_true", help="仅显示未关闭发现项")
    p_find.add_argument("--severity", default=None, help="按严重级过滤（逗号分隔）")
    p_find.set_defaults(func=cmd_findings)

    # gate
    p_gate = sub.add_parser("gate", help="闸门审批请求与记录")
    _add_common_flags(p_gate)
    gate_sub = p_gate.add_subparsers(dest="gate_action", required=True)
    p_greq = gate_sub.add_parser("request", help="发起闸门审批请求")
    _add_common_flags(p_greq)
    p_greq.add_argument("id", help="工作项 ID")
    p_greq.add_argument("gate", help="闸门 ID")
    p_greq.set_defaults(func=cmd_gate)

    p_grec = gate_sub.add_parser("record", help="记录闸门审批结果")
    _add_common_flags(p_grec)
    p_grec.add_argument("id", help="工作项 ID")
    p_grec.add_argument("gate", help="闸门 ID")
    p_grec.add_argument("--decision", required=True, choices=("approved", "rejected"))
    p_grec.add_argument("--approver", required=True)
    p_grec.add_argument("--quote", required=True)
    p_grec.set_defaults(func=cmd_gate)

    # scope
    p_scope = sub.add_parser("scope", help="检查文件是否在角色写范围内")
    _add_common_flags(p_scope)
    p_scope.add_argument("--role", required=True)
    p_scope.add_argument("--staged", action="store_true")
    p_scope.add_argument("--range", default=None)
    p_scope.add_argument("files", nargs="*")
    p_scope.set_defaults(func=cmd_scope)

    # commit-msg
    p_cmsg = sub.add_parser("commit-msg", help="检查提交消息规范与暂存区角色写范围")
    _add_common_flags(p_cmsg)
    p_cmsg.add_argument("msg_file", help="提交消息文件路径")
    p_cmsg.set_defaults(func=cmd_commit_msg)

    # secrets
    p_sec = sub.add_parser("secrets", help="扫描疑似密钥")
    _add_common_flags(p_sec)
    p_sec.add_argument("--staged", action="store_true")
    p_sec.add_argument("--range", default=None)
    p_sec.add_argument("files", nargs="*")
    p_sec.set_defaults(func=cmd_secrets)

    # guard
    p_grd = sub.add_parser("guard", help="CI 守卫：提交规范 + 写范围 + 密钥 + 制品校验")
    _add_common_flags(p_grd)
    p_grd.add_argument("--range", required=True, help="提交范围，如 origin/main..HEAD")
    p_grd.set_defaults(func=cmd_guard)

    p_merge = sub.add_parser("verify-merge", help="校验实际拟合并候选与审查证据")
    _add_common_flags(p_merge)
    p_merge.add_argument("--policy", type=Path, required=True, help="可信项目 team.toml 的独立副本")
    for flag in ("target", "target-ref", "base", "head", "reviewed", "result"):
        p_merge.add_argument(f"--{flag}", required=True)
    p_merge.add_argument("--work-item", action="append", required=True, help="每个工作项单独传一次")
    p_merge.set_defaults(func=cmd_verify_merge)

    p_release = sub.add_parser("verify-release", help="校验实际生产部署对象与可信审批")
    _add_common_flags(p_release)
    p_release.add_argument("--policy", type=Path, required=True, help="可信项目 team.toml 的独立副本")
    for flag in ("work-item", "record-commit", "target", "version", "deployment-id"):
        p_release.add_argument(f"--{flag}", required=True)
    for flag in ("build-receipt", "approval-receipt"):
        p_release.add_argument(f"--{flag}", type=Path, required=True)
    p_actual = p_release.add_mutually_exclusive_group(required=True)
    p_actual.add_argument("--actual-artifacts", type=Path, help="可信产物解析器生成的摘要 JSON")
    p_actual.add_argument("--artifact-file", nargs=2, action="append", metavar=("NAME", "PATH"),
                          help="读取实际待部署文件并计算摘要，可重复传入")
    p_release.set_defaults(func=cmd_verify_release)

    # board
    p_brd = sub.add_parser("board", help="汇总工作项看板（支持 Markdown / 静态 HTML / 本地交互式 Web 服务）")
    _add_common_flags(p_brd)
    p_brd.add_argument("--write", action="store_true", help="写入 team.toml 指定的 Markdown 看板文件")
    p_brd.add_argument(
        "--html",
        nargs="?",
        const="",
        default=None,
        metavar="PATH",
        help="导出自包含单文件 HTML 看板（不指定路径时写入 team.toml [board].html_output 或 docs/work/BOARD.html）",
    )
    p_brd.add_argument("--projects", action="store_true", help="只读汇总已建立本地索引的项目，附上次核实时间")
    p_brd.add_argument("--serve", action="store_true", help="启动本地交互式进度看板 Web 服务（纯标准库）")
    p_brd.add_argument("--host", default="127.0.0.1", help="--serve 监听地址（默认 127.0.0.1）")
    p_brd.add_argument("--port", type=int, default=8765, help="--serve 监听端口（默认 8765，0 为随机端口）")
    p_brd.add_argument("--no-open", action="store_true", help="--serve 启动时不自动打开浏览器")
    p_brd.set_defaults(func=cmd_board)

    p_board_event = sub.add_parser("board-event", help="登记本机测试执行状态（不改变工作项状态或门禁）")
    _add_common_flags(p_board_event)
    p_board_event.add_argument("--work-item", required=True)
    p_board_event.add_argument("--run-id", required=True, help="此次测试唯一 ID；重试请使用新的 ID")
    p_board_event.add_argument("--execution-state", choices=sorted(RUN_STATES), required=True)
    p_board_event.set_defaults(func=cmd_board_event)

    # ledger
    p_led = sub.add_parser("ledger", help="生成工作项运行台账统计")
    _add_common_flags(p_led)
    p_led.add_argument("id", help="工作项 ID")
    p_led.add_argument("--write", action="store_true", help="写回 ledger.md 标记区域")
    p_led.set_defaults(func=cmd_ledger)

    # doctor
    p_doc = sub.add_parser("doctor", help="检查项目配置、钩子与契约一致性")
    _add_common_flags(p_doc)
    p_doc.set_defaults(func=cmd_doctor)

    # adr-index
    p_adr = sub.add_parser("adr-index", help="扫描 docs/memory/adr/ 并自动更新 README.md 索引表")
    _add_common_flags(p_adr)
    p_adr.set_defaults(func=cmd_adr_index)

    # state
    p_st = sub.add_parser("state", help="独立状态分支管理（init / show / set / migrate / pull / push / log）")
    _add_common_flags(p_st)
    st_sub = p_st.add_subparsers(dest="state_action", required=True)

    p_st_init = st_sub.add_parser("init", help="初始化独立状态分支（默认 agent-team/state）")
    _add_common_flags(p_st_init)
    p_st_init.set_defaults(func=cmd_state)

    p_st_show = st_sub.add_parser("show", help="读取工作项状态文件内容")
    _add_common_flags(p_st_show)
    p_st_show.add_argument("id", help="工作项 ID")
    p_st_show.add_argument("--file", default="status.md", help="文件名，如 status.md / ledger.md / gates/prd.md")
    p_st_show.set_defaults(func=cmd_state)

    p_st_set = st_sub.add_parser("set", help="安全更新状态白名单字段（禁止直接修改 state）")
    _add_common_flags(p_st_set)
    p_st_set.add_argument("id", help="工作项 ID")
    p_st_set.add_argument("key", help="点分字段名，如 verifying.review / budget.tokens_used / escaped_from / merge_scope")
    p_st_set.add_argument("value", help="新值（数组支持 JSON 或逗号分隔）")
    p_st_set.add_argument("--by", default="cto", help="操作者（cto 或 human）")
    p_st_set.add_argument("--reason", default="", help="修改说明")
    p_st_set.set_defaults(func=cmd_state)

    p_st_mig = st_sub.add_parser("migrate", help="将工作区与全部本地分支的存量状态收敛迁移到独立状态分支")
    _add_common_flags(p_st_mig)
    p_st_mig.add_argument("--delete-worktree-copies", action="store_true", help="迁移后清理当前工作树冗余的 status.md / ledger.md / gates/*.md")
    p_st_mig.add_argument("--dry-run", action="store_true", help="仅预览迁移计划不写入")
    p_st_mig.set_defaults(func=cmd_state)

    p_st_pull = st_sub.add_parser("pull", help="从远端拉取并快进更新独立状态分支")
    _add_common_flags(p_st_pull)
    p_st_pull.add_argument("--remote", default=None, help="远端名（默认读取 team.toml [state].remote）")
    p_st_pull.set_defaults(func=cmd_state)

    p_st_push = st_sub.add_parser("push", help="推送独立状态分支到远端")
    _add_common_flags(p_st_push)
    p_st_push.add_argument("--remote", default=None, help="远端名（默认读取 team.toml [state].remote）")
    p_st_push.set_defaults(func=cmd_state)

    p_st_log = st_sub.add_parser("log", help="查看独立状态分支审计提交历史")
    _add_common_flags(p_st_log)
    p_st_log.add_argument("id", nargs="?", default=None, help="可选工作项 ID 过滤")
    p_st_log.add_argument("--limit", type=int, default=20, help="返回条数上限（默认 20）")
    p_st_log.set_defaults(func=cmd_state)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    kit_root = _SCRIPT_DIR.parent
    repo_root = resolve_repo_root(getattr(args, "repo", None))
    json_out = bool(getattr(args, "json", False))
    ctx = AppContext(kit_root=kit_root, repo_root=repo_root, json_output=json_out)

    try:
        return int(args.func(ctx, args))
    except (UsageError, FrontMatterError, GitError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
