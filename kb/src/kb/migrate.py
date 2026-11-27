"""存量迁移与清理（S23-G）。

四件事，都是针对旧资产的一次性迁移，`kb migrate` 一个命令带出来：

- --domains        给旧卡补上缺失的 domain（从卡所在的一级目录名推断，如「10_嵌入式」→「嵌入式」；
                   推断不出就留空并报告）。只改前言里的 domain 字段，正文一个字不动。
- --upgrade-em     现有项目的 .em/ 升级：复用 EM-SKILL/tools/emstate.py 的 doctor 做体检自愈
                   （补缺失的 status.json、同步索引表）；人写的决策、计划正文一律不动。
- --archive-emv2   项目里的旧 .emv2/ 先整目录复制到 .em/history/emv2-<日期>/，核对副本完整
                   （文件集合与逐文件哈希都一致）之后才删除原目录；备份写不完整就报错退出，
                   原目录一个字节都不动。
- --retire-scripts vault 里被 kb 取代的旧脚本（在隐藏目录 .scripts/ 下，只认已列名的文件）
                    和「宪法」逐个移到 vault 内 _retired/<日期>/
                   （移走，不是删），并写清单文件说明每个的去处；仍有效但没有程序去处的
                   规则单独列在清单里报告，不悄悄丢。

默认 dry-run：只报告会动什么，不写任何字节。--apply 才真做；真做之前先把要动的每一样
复制到 vault 的 .kb/migrate-backup/<时间戳>/ 下并核对哈希。每动一样报告一样。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import os
import re
import shutil
from pathlib import Path, PurePosixPath

from . import config
from . import frontmatter as fm
from .store import _today_from_env

# s23-a-report.md 第五节定下的清单：被 kb 取代的旧脚本 → 去处。
RETIRED_SCRIPTS: dict[str, str] = {
    "daily_archive.ps1": "写死了已弃用的旧路径，不再需要",
    "run_daily_archive.ps1": "写死了已弃用的旧路径，不再需要",
    "install_schtask.ps1": "写死了已弃用的旧路径，不再需要",
    "setup_task_user.ps1": "写死了已弃用的旧路径，不再需要",
    "setup_test_task.ps1": "写死了已弃用的旧路径，不再需要",
    "install-obsidian-rest-api.ps1": "写死了已弃用的旧路径，不再需要",
    "migrate_s1b.py": "一次性迁移，已完成，不再需要",
    "fix_links_s1b.py": "一次性迁移，已完成，不再需要",
    "lifecycle_scan.py": "「被搜到两次就算转正」的规则已废弃，由 kb 的三道门取代（kb propose / kb review / kb valid）",
    "audit_vault.py": "全库体检并入 kb check / kb status（断链、孤儿、前言格式）",
    "vault_audit.py": "全库体检并入 kb check / kb status（断链、孤儿、前言格式）",
    "fix_book_links.py": "假链接改真双链由 kb 写入时的附件检查接管（kb note / kb check）",
    "codex_daemon.py": "定时调度不再需要：DSH 内用原生定时任务",
    "daily_archive.sh": "定时调度不再需要：DSH 内用原生定时任务",
}

# 宪法（s23-a-report.md 第五节逐条去向）在清单里的说明。
CONSTITUTION_DISPOSITION = (
    "由 kb 取代：敏感数据不送云端（写入检查）；改动即提交（每次写入一次提交）；"
    "写前查重（kb note 查重）；轻量快捕与成文卡的体量分流（文体检查阈值）。"
    "废弃：「被搜到两次就算转正」（三道门取代）、四个定时任务（本就没有在跑）。"
    "与知识库程序无关、原样保留在历史里备查：反哺流程与外部接口（自媒体流程用）、作品中心制、入库判定等旧章。"
)

NEW_COMMIT_RULE = "提交信息用平常的话写（不带 AI 前缀、不带工具名）。"

# 「提交信息带 AI 前缀」的旧规定可能出现的写法。
_AI_PREFIX_RULE_RE = re.compile(r"提交信息[^\n]{0,20}AI|AI[^\n]{0,8}前缀")

_EMSTATE_ENV = "KB_EMSTATE"


class MigrateError(Exception):
    """迁移里遇到不能安全继续的情况。"""


def today() -> dt.date:
    return _today_from_env() or dt.date.today()


# ---------------------------------------------------------------- 备份与核对

def sha_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root: Path) -> dict[str, str]:
    """目录里每个文件的相对路径 → 内容哈希。核对完整性用。"""
    out: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            out[path.relative_to(root).as_posix()] = sha_of(path)
    return out


def backup_tree(src: Path, backup_root: Path, name: str) -> Path:
    """整目录复制到备份区并核对；核对不过就报错，不动原目录。"""
    dest = backup_root / name
    if dest.exists():
        raise MigrateError(f"备份目标已存在，拒绝覆盖: {dest}")
    shutil.copytree(src, dest)
    if snapshot(src) != snapshot(dest):
        raise MigrateError(f"备份核对不一致，拒绝继续: {src} → {dest}")
    return dest


def backup_files(files: list[Path], backup_root: Path, vault: Path) -> int:
    """逐个文件复制到备份区并核对，返回备了几份。"""
    backed = 0
    for path in files:
        rel = path.relative_to(vault)
        dest = backup_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
        if sha_of(path) != sha_of(dest):
            raise MigrateError(f"备份核对不一致，拒绝继续: {path}")
        backed += 1
    return backed


# ---------------------------------------------------------------- (a) 补 domain

# 领域白名单：一级目录名（去掉开头的数字和分隔符后）恰好等于其中之一，才算推得出领域。
# 之所以是白名单而不是「去掉数字后还剩字就算」，是因为 vault 的一级目录大多表示卡的来源或体裁
# （08_快捕 是快捕区、01_日记 是日记、07_模板 是模板），不是知识领域。用错的值填满 domain
# 比留空更有害：「--domain 快捕」会筛出一堆互不相关的卡，而真想按「嵌入式」筛反而一张都没有。
# 所以只认这几个明确的知识领域，其余一律留空并报告，由人决定。
# 「方法论」也拿掉了：它是体裁（讲方法的文章），不是知识领域——30_方法论/ 下有
# 「阿里云服务器初始化」「Obsidian Git 同步指南」这类运维知识，给 34 张卡全贴上
# 「方法论」和给 87 张卡贴「快捕」是同一类错。
DOMAIN_WHITELIST = frozenset({"嵌入式", "自媒体", "项目", "运维"})

# 去掉开头数字和分隔符：「10_嵌入式」→「嵌入式」。
_TOP_DIR_STRIP_RE = re.compile(r"^\d+\s*[_\-、.．]?\s*")


def infer_domain(rel: str) -> str:
    """从卡片在 vault 内的相对路径推断领域：「10_嵌入式/a.md」→「嵌入式」。

    rel 必须是卡片的相对路径（含文件名，与调用处 path.relative_to(vault) 一致），
    不能只给目录路径。看一级目录名：去掉开头的数字和分隔符后必须恰好等于白名单
    之一才算推得出；卡片在一级目录下还是在子目录下，结果一样（只看一级）。
    其余返回空串。
    """
    parts = PurePosixPath(rel.replace("\\", "/")).parts
    if not parts:
        return ""
    top = _TOP_DIR_STRIP_RE.sub("", parts[0], count=1).strip(" -_.、")
    return top if top in DOMAIN_WHITELIST else ""


_FRONT_SPLIT = re.compile(r"\A(\ufeff?---[ \t]*\r?\n)(.*?)(\r?\n---[ \t]*(?:\r?\n|\Z))", re.S)
_EMPTY_DOMAIN_RE = re.compile(r"(?m)^domain[ \t]*:[ \t]*(\"\"|'')?[ \t]*$")


def inject_domain(text: str, domain: str) -> str:
    """在原始文本的前言里只塞一行 domain，其余字节保持原样。"""
    m = _FRONT_SPLIT.match(text)
    head, block, tail = m.group(1), m.group(2), m.group(3)
    rest = text[m.end():]
    newline = "\r\n" if "\r\n" in text[:400] else "\n"
    if _EMPTY_DOMAIN_RE.search(block):
        block = _EMPTY_DOMAIN_RE.sub("domain: " + domain, block, count=1)
        return head + block + tail + rest
    return head + f"domain: {domain}" + newline + block + tail + rest


def fill_domains(vault: Path, cfg: config.Config, backup_root: Path | None, apply: bool) -> dict:
    """给缺 domain 的卡补领域。返回 {"filled": [...], "blank": [...], "skipped": [...]}。"""
    filled, blank, skipped = [], [], []
    seen: set[Path] = set()
    for name in cfg.search_dirs():
        base = vault / name
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.md")):
            if any(part.startswith(".") for part in path.relative_to(base).parts):
                continue
            if path in seen:
                continue
            seen.add(path)
            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                skipped.append({"path": path.relative_to(vault).as_posix(), "reason": "不是 UTF-8，不敢动"})
                continue
            doc = fm.parse(text)
            if not doc.meta:
                skipped.append({"path": path.relative_to(vault).as_posix(), "reason": "没有前言块，不敢动"})
                continue
            if doc.meta.get("domain"):
                continue
            domain = infer_domain(str(path.relative_to(vault)))
            rel = path.relative_to(vault).as_posix()
            if not domain:
                blank.append({"path": rel, "reason": "目录名不是知识领域"})
                continue
            if apply:
                if backup_root is not None:
                    backup_files([path], backup_root, vault)
                path.write_bytes(inject_domain(text, domain).encode("utf-8"))
            filled.append({"path": rel, "domain": domain})
    return {"filled": filled, "blank": blank, "skipped": skipped}


# ---------------------------------------------------------------- (b) 升级 .em/

def load_emstate() -> object | None:
    """按路径加载 EM-SKILL 的 emstate.py，直接复用它的 doctor；找不到返回 None。"""
    env = os.environ.get(_EMSTATE_ENV, "").strip()
    candidates = [Path(env)] if env else \
        [Path(__file__).resolve().parents[3] / "EM-SKILL" / "tools" / "emstate.py"]
    for candidate in candidates:
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("kb_emstate", candidate)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)  # type: ignore[union-attr]
            return module
    return None


def upgrade_em(project: Path, backup_root: Path | None, apply: bool) -> dict:
    """复用 emstate.doctor 给项目的 .em/ 做体检自愈。"""
    emstate = load_emstate()
    if emstate is None:
        return {"skipped": ["找不到 EM-SKILL/tools/emstate.py（可用环境变量 KB_EMSTATE 指定路径），跳过升级"]}
    state_dir = Path(project) / ".em"
    if not state_dir.is_dir():
        return {"skipped": [f"{project} 没有 .em/ 目录，跳过升级"]}
    if apply and backup_root is not None:
        backup_tree(state_dir, backup_root, "em")
    return {"doctor": emstate.doctor(state_dir, dry_run=not apply)}


# ---------------------------------------------------------------- (c) 归档 .emv2/

def archive_emv2(project: Path, backup_root: Path | None, apply: bool) -> dict:
    """把项目的 .emv2/ 复制到 .em/history/emv2-<日期>/，核对完整后才删原目录。"""
    project = Path(project)
    src = project / ".emv2"
    if not src.is_dir():
        return {"skipped": [f"{project} 没有 .emv2/ 目录，无事可做"]}
    dest = project / ".em" / "history" / f"emv2-{today().isoformat()}"
    if dest.exists():
        raise MigrateError(f"归档目标已存在，拒绝覆盖: {dest}")
    files = sorted(p.relative_to(src).as_posix() for p in src.rglob("*") if p.is_file())
    if not apply:
        return {"plan": [f"把 .emv2/（{len(files)} 个文件）复制到 {dest.relative_to(project).as_posix()}，核对后删除原目录"],
                "files": files}
    if backup_root is not None:
        backup_tree(src, backup_root, "emv2")
    shutil.copytree(src, dest)
    if snapshot(src) != snapshot(dest):
        # 副本不完整：删掉半成品，原目录保持原样。
        shutil.rmtree(dest)
        raise MigrateError("副本核对不一致，已放弃删除，原 .emv2/ 保持原样")
    shutil.rmtree(src)
    return {"archived_to": str(dest), "files": files}


# ---------------------------------------------------------------- (d) 旧脚本与宪法

# 旧脚本现在都在 vault 的隐藏目录 .scripts/ 下；只在这个目录里找已列名的旧脚本，
# 其余隐藏目录（.obsidian/、.git/ 等）绝不碰。
SCRIPTS_DIR = ".scripts"


def plan_retire(vault: Path) -> tuple[list[Path], list[Path]]:
    """找出该退位的脚本和宪法文件：(脚本, 宪法)。

    旧脚本只在 vault/.scripts/ 下按 RETIRED_SCRIPTS 已列名的文件找（真实 vault 里
    旧脚本都挪进了这个隐藏目录）；散落在可见目录里的同名旧脚本也仍算数。
    已在 _retired 或其他隐藏目录里的不算。宪法找法不变。
    """
    scripts: list[Path] = []
    constitutions: list[Path] = []
    scripts_dir = vault / SCRIPTS_DIR
    if scripts_dir.is_dir():
        for name in sorted(RETIRED_SCRIPTS):
            path = scripts_dir / name
            if path.is_file():
                scripts.append(path)
    for path in sorted(vault.rglob("*")):
        if not path.is_file():
            continue
        parts = path.relative_to(vault).parts
        if any(part.startswith(".") or part == "_retired" for part in parts[:-1]):
            continue
        name = path.name
        stem = path.stem
        if name in RETIRED_SCRIPTS:
            scripts.append(path)
        elif "宪法" in stem and path.is_relative_to(vault) and path.suffix.lower() in (".md", ".markdown", ".txt"):
            constitutions.append(path)
    return scripts, constitutions


def _unique_dest(dest_dir: Path, name: str) -> Path:
    path = dest_dir / name
    number = 2
    while path.exists():
        path = dest_dir / f"{Path(name).stem}-{number}{Path(name).suffix}"
        number += 1
    return path


def _md_files_for_rule_scan(vault: Path) -> list[Path]:
    out = []
    for path in sorted(vault.rglob("*.md")):
        parts = path.relative_to(vault).parts
        if any(part.startswith(".") or part == "_retired" for part in parts[:-1]):
            continue
        out.append(path)
    return out


def retire_scripts(vault: Path, backup_root: Path | None, apply: bool) -> dict:
    """把被取代的旧脚本和宪法移到 _retired/<日期>/，写清单说明每个的去处。"""
    scripts, constitutions = plan_retire(vault)
    dated = vault / "_retired" / today().isoformat()
    manifest_rel = dated / "清单.md"
    scripts_dir = vault / SCRIPTS_DIR
    found_in_scripts_dir = [p for p in scripts if p.parent.name == SCRIPTS_DIR]
    note: str | None = None
    if scripts_dir.is_dir() and not found_in_scripts_dir:
        note = f"{SCRIPTS_DIR}/ 目录存在，但里面没有要退位的旧脚本"
    if not apply:
        plan = [f"移到 {dated.relative_to(vault).as_posix()}/：{p.relative_to(vault).as_posix()}"
                for p in (*scripts, *constitutions)]
        if note:
            plan.append(note)
        return {"plan": plan, "manifest": manifest_rel.as_posix() if (scripts or constitutions) else None}
    moved: list[dict] = []
    still_valid: list[str] = []
    if scripts or constitutions:
        dated.mkdir(parents=True, exist_ok=True)
        if backup_root is not None:
            backup_files([*scripts, *constitutions], backup_root, vault)
        for path in [*scripts, *constitutions]:
            dest = _unique_dest(dated, path.name)
            shutil.move(str(path), str(dest))
            where = RETIRED_SCRIPTS.get(path.name, CONSTITUTION_DISPOSITION)
            moved.append({"name": path.name, "from": path.relative_to(vault).as_posix(),
                          "to": dest.relative_to(vault).as_posix(), "disposition": where})
            if path.name not in RETIRED_SCRIPTS:
                # 宪法里与知识库程序无关但仍然有效的规则：列出来，不悄悄丢。
                still_valid += [
                    "反哺流程与外部接口（宪法 §四、§五）：保留给自媒体流程，不属于知识库程序",
                    "作品中心制（宪法 §9.4）：仍然有效，与知识库程序无关",
                    "入库判定、目录、成熟度、双链、前言格式（宪法 §3.1–3.5）：与知识库程序无关或已被新前言格式取代，如有引用请人工核对",
                ]
    # 「提交信息带 AI 前缀」的旧规定：宪法已随 (d) 移走；其余文件里若还有，列出来报告。
    leftovers = []
    for path in _md_files_for_rule_scan(vault):
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            continue
        if _AI_PREFIX_RULE_RE.search(text):
            leftovers.append(path.relative_to(vault).as_posix())
    lines = [
        f"# 退位清单（{today().isoformat()}）",
        "",
        "这些文件被 kb（知识库核心）取代，原样移到这里备查。每个的去处如下。",
        "",
        f"新规定：{NEW_COMMIT_RULE}",
        "",
    ]
    for item in moved:
        lines.append(f"- **{item['name']}**（原 {item['from']}）→ {item['to']}。去处：{item['disposition']}")
    if leftovers:
        lines += ["", "## 仍带「AI 前缀」旧规定的文件（未动，需人工把那一句改成平常话）"]
        lines += [f"- {rel}" for rel in leftovers]
    if still_valid:
        lines += ["", "## 仍有效但没有程序去处的规则（列出来备查，没有悄悄丢）"]
        lines += [f"- {rule}" for rule in still_valid]
    if moved or leftovers or still_valid:
        manifest_rel.parent.mkdir(parents=True, exist_ok=True)
        manifest_rel.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        manifest = manifest_rel.as_posix()
    else:
        # 什么都没移、也没有要报告的旧规定：不写空清单，只在输出里如实说明。
        manifest = None
    result: dict = {"moved": moved, "manifest": manifest,
                    "ai_prefix_leftovers": leftovers, "still_valid": still_valid}
    if note:
        result["notes"] = [note]
    return result


# ---------------------------------------------------------------- 入口

_ITEMS = ("domains", "upgrade-em", "archive-emv2", "retire-scripts")


def run(vault: Path, project: Path | None, items: list[str], apply: bool) -> int:
    """执行迁移。items 为空表示全做。返回退出码。"""
    vault = Path(vault).resolve()
    if not vault.is_dir():
        raise MigrateError(f"vault 目录不存在: {vault}")
    cfg = config.load(vault)
    lines: list[str] = [f"vault：{vault}（{'真做' if apply else 'dry-run，不写任何文件'}）"]
    errors: list[str] = []
    backup_root = None
    if apply:
        ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_root = vault / ".kb" / "migrate-backup" / ts
        try:
            backup_root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise MigrateError(f"备份目录建不了，什么都不敢动: {backup_root}（{exc}）") from exc
        lines.append(f"备份目录：{backup_root}")

    def section(title: str) -> None:
        lines.append("")
        lines.append(f"== {title} ==")

    do = set(items) or set(_ITEMS)

    if "domains" in do:
        section("补 domain（旧卡按一级目录名推断）")
        try:
            result = fill_domains(vault, cfg, backup_root, apply)
        except MigrateError as exc:
            errors.append(f"补 domain：{exc}")
        else:
            for item in result["filled"]:
                lines.append(f"  补：{item['path']}  domain: {item['domain']}")
            for item in result["blank"]:
                lines.append(f"  留空（{item['reason']}）：{item['path']}")
            for item in result["skipped"]:
                lines.append(f"  没动（{item['reason']}）：{item['path']}")
            if not (result["filled"] or result["blank"] or result["skipped"]):
                lines.append("  没有缺 domain 的卡。")

    if "upgrade-em" in do:
        section("升级项目的 .em/（复用 emstate.py doctor）")
        if project is None:
            lines.append("  没动：需要 --project 指定项目根目录")
        else:
            try:
                result = upgrade_em(project, backup_root, apply)
            except MigrateError as exc:
                errors.append(f"升级 .em/：{exc}")
            else:
                for text in result.get("skipped", []):
                    lines.append(f"  没动：{text}")
                for fix in result.get("doctor", {}).get("fixes", []):
                    lines.append(f"  {'将修' if not apply else '已修'}：{fix['check']} — {fix['detail']}")
                for problem in result.get("doctor", {}).get("problems", []):
                    lines.append(f"  需人工处理：{problem['check']} — {problem['detail']}")

    if "archive-emv2" in do:
        section("归档并删除旧 .emv2/")
        if project is None:
            lines.append("  没动：需要 --project 指定项目根目录")
        else:
            try:
                result = archive_emv2(project, backup_root, apply)
            except MigrateError as exc:
                errors.append(f"归档 .emv2/：{exc}")
            else:
                for text in result.get("skipped", []) + result.get("plan", []):
                    lines.append(f"  {text}")
                for rel in result.get("files", []):
                    lines.append(f"  文件：{rel}")

    if "retire-scripts" in do:
        section("退位旧脚本与宪法（移到 _retired/，不是删）")
        try:
            result = retire_scripts(vault, backup_root, apply)
        except MigrateError as exc:
            errors.append(f"退位脚本：{exc}")
        else:
            for text in result.get("plan", []):
                lines.append(f"  {text}")
            for item in result.get("moved", []):
                lines.append(f"  移走：{item['from']} → {item['to']}")
            for rel in result.get("ai_prefix_leftovers", []):
                lines.append(f"  仍带「AI 前缀」旧规定，需人工改：{rel}")
            for text in result.get("notes", []):
                lines.append(f"  {text}")
            for rule in result.get("still_valid", []):
                lines.append(f"  仍有效无程序去处的规则：{rule}")
            if result.get("manifest"):
                lines.append(f"  清单：{result['manifest']}")

    lines.append("")
    if errors:
        lines.append("有错误，没做完：")
        lines += [f"  - {e}" for e in errors]
    else:
        lines.append("完成。" if apply else "以上是 dry-run 结果，没有改任何文件；确认后加 --apply 执行。")
    print("\n".join(lines))
    return 1 if errors else 0
