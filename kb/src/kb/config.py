"""vault 的发现与配置。

- 配置放在 vault 里的 `.kb/config.toml`：随 vault 走、进 git、多设备一致。
- 运行期产物（索引、缓存）不放进 vault。
- 找 vault 的顺序：--vault > 环境变量 KB_VAULT > 从当前目录逐级向上找 .kb/ > 用户级配置 ~/.kb/config.toml

配置文件只认下面这些键；写了别的键只提示、不报错，方便手改。
"""
from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

KB_DIRNAME = ".kb"
CONFIG_FILENAME = "config.toml"
INBOX_DIRNAME = "inbox"

VAULT_ENV = "KB_VAULT"
USER_CONFIG_ENV = "KB_CONFIG"

STATES = ("提议", "候选", "生效中", "存疑", "历史")
CARD_STATES = ("候选", "生效中", "存疑", "历史")
DEFAULT_KINDS = ("事实", "做法", "案例", "参考")
DEFAULT_CARDS_DIR = "09_知识卡"
# 旧卡的存放处。程序不往这里写新卡；但位于这里不决定卡的状态（见 DEFAULT_LEGACY_STATUS）。
DEFAULT_HISTORY_DIRS = ("08_快捕",)
# 旧卡的状态值 → 新状态。只读映射，不改旧文件。
# 「沉淀 / 成熟 / 已反哺」是人工整理过的长文，按生效中对待。
# 「快捕 / 待确认」按候选对待：S23-C 评测发现这些卡里很多是还在用的答案，一刀切成历史会把它们埋掉，
# 让检索拿别的卡答非所问。按候选对待则默认能搜到，并标明「尚未转正」，被验证有效后再转正。
# 只有明确归档过的才算历史。
DEFAULT_LEGACY_STATUS = {
    "沉淀": "生效中",
    "成熟": "生效中",
    "已反哺": "生效中",
    "在学": "候选",
    "快捕": "候选",
    "待确认": "候选",
    "已归档": "历史",
}
TITLE_MAX_CJK = 25

_KNOWN_KEYS = {"cards_dir", "history_dirs", "index_dirs", "kinds", "legacy_status", "title_max_cjk", "sensitive", "semantic"}


class ConfigError(Exception):
    """配置有误：文件语法错、目录不合法、状态值不认识。"""


def user_config_path() -> Path:
    return Path(os.environ.get(USER_CONFIG_ENV) or (Path.home() / ".kb" / "config.toml"))


def _norm_dir(value: object, where: str) -> str:
    text = str(value).strip().replace("\\", "/").strip("/")
    parts = PurePosixPath(text).parts
    if not text or ".." in parts or PurePosixPath(text).is_absolute() or text.startswith("."):
        raise ConfigError(f"配置里 {where} 的目录不合法: {value!r}（须是 vault 内的相对目录，且不以点开头）")
    return text


def _norm_dirs(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise ConfigError(f"配置里 {where} 应是目录名的列表")
    return tuple(_norm_dir(v, where) for v in value)


@dataclass
class Config:
    vault: Path
    cards_dir: str = DEFAULT_CARDS_DIR
    history_dirs: tuple[str, ...] = DEFAULT_HISTORY_DIRS
    index_dirs: tuple[str, ...] = ()
    kinds: tuple[str, ...] = DEFAULT_KINDS
    legacy_status: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_LEGACY_STATUS))
    title_max_cjk: int = TITLE_MAX_CJK
    sensitive_extra: tuple[str, ...] = ()
    # 语义检索（本地中文嵌入模型做第二路召回）。默认关闭：S23-A 实测它在现有的卡上没有带来提升，
    # 还要多一个一百多兆的模型。接口留着，等库大了或确实搜不准时再接上。
    semantic: bool = False
    initialized: bool = False
    warnings: tuple[str, ...] = ()

    @property
    def kb_dir(self) -> Path:
        return self.vault / KB_DIRNAME

    @property
    def config_path(self) -> Path:
        return self.kb_dir / CONFIG_FILENAME

    @property
    def inbox_dir(self) -> Path:
        return self.kb_dir / INBOX_DIRNAME

    @property
    def counter_file(self) -> Path:
        """每天提了几条，用来给提议编连续的序号。要进 git，换机器后序号才不会撞。"""
        return self.kb_dir / "counter"

    @property
    def cards_path(self) -> Path:
        return self.vault / self.cards_dir

    def is_history(self, rel: str) -> bool:
        """这张卡是否位于冻结区。"""
        posix = rel.replace("\\", "/")
        return any(posix == h or posix.startswith(h + "/") for h in self.history_dirs)

    def search_dirs(self) -> tuple[str, ...]:
        """参与查重与检索的目录。没配 index_dirs 时只看卡片目录和冻结区，其余目录要显式加进来。"""
        return self.index_dirs or (self.cards_dir, *self.history_dirs)


def load(vault: Path) -> Config:
    """读取 vault 的配置；没有配置文件时返回默认值（initialized=False）。"""
    vault = Path(vault).resolve()
    path = vault / KB_DIRNAME / CONFIG_FILENAME
    if not path.is_file():
        return Config(vault=vault)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"配置文件语法错误 {path}: {exc}") from exc

    unknown = sorted(k for k in raw if k not in _KNOWN_KEYS)
    legacy = dict(DEFAULT_LEGACY_STATUS)
    for key, value in (raw.get("legacy_status") or {}).items():
        if value not in CARD_STATES:
            raise ConfigError(f"配置里 legacy_status 的 {key!r} 指向不认识的状态 {value!r}（只能是 {' / '.join(CARD_STATES)}）")
        legacy[str(key)] = str(value)
    kinds = tuple(str(k) for k in raw.get("kinds", DEFAULT_KINDS))
    extra = tuple(str(p) for p in (raw.get("sensitive") or {}).get("extra_patterns", []))
    semantic = raw.get("semantic", False)
    if not isinstance(semantic, bool):
        raise ConfigError(f"配置里的 semantic 要写成 true 或 false，现在是 {semantic!r}")
    return Config(
        vault=vault,
        cards_dir=_norm_dir(raw.get("cards_dir", DEFAULT_CARDS_DIR), "cards_dir"),
        history_dirs=_norm_dirs(raw.get("history_dirs", DEFAULT_HISTORY_DIRS), "history_dirs"),
        index_dirs=_norm_dirs(raw.get("index_dirs", ()), "index_dirs"),
        kinds=kinds or DEFAULT_KINDS,
        legacy_status=legacy,
        title_max_cjk=int(raw.get("title_max_cjk", TITLE_MAX_CJK)),
        sensitive_extra=extra,
        semantic=semantic,
        initialized=True,
        warnings=tuple(f"配置里有不认识的键，已忽略: {k}" for k in unknown),
    )


def find_vault(explicit: str | None = None, cwd: Path | None = None) -> Path | None:
    """按优先顺序找出 vault 目录；找不到返回 None。"""
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_dir():
            raise ConfigError(f"--vault 指定的目录不存在: {explicit}")
        return path.resolve()
    env = os.environ.get(VAULT_ENV)
    if env:
        path = Path(env).expanduser()
        if not path.is_dir():
            raise ConfigError(f"环境变量 {VAULT_ENV} 指向的目录不存在: {env}")
        return path.resolve()
    here = (cwd or Path.cwd()).resolve()
    for parent in (here, *here.parents):
        if (parent / KB_DIRNAME).is_dir():
            return parent
    user_cfg = user_config_path()
    if user_cfg.is_file():
        try:
            raw = tomllib.loads(user_cfg.read_text(encoding="utf-8-sig"))
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"用户配置语法错误 {user_cfg}: {exc}") from exc
        target = raw.get("vault")
        if target:
            path = Path(str(target)).expanduser()
            if not path.is_dir():
                raise ConfigError(f"用户配置里的 vault 目录不存在: {target}")
            return path.resolve()
    return None


def _toml_str(value: object) -> str:
    # JSON 的字符串转义与 TOML 的基本字符串兼容，可直接借用。
    return json.dumps(str(value), ensure_ascii=False)


def _toml_list(values) -> str:
    return "[" + ", ".join(_toml_str(v) for v in values) + "]"


def render_toml(cards_dir: str, history_dirs, index_dirs) -> str:
    return "\n".join([
        "# 知识库核心的配置。随 vault 走、进 git；改这里比改程序默认值可靠。",
        "",
        "# 新卡片统一落在这里。分类靠卡片属性（kind / domain / status），不靠目录。",
        f"cards_dir = {_toml_str(cards_dir)}",
        "",
        "# 旧卡的存放处：程序不往这里写新卡。位于这里不决定卡的状态，状态看卡片自己写的和下面的映射。",
        f"history_dirs = {_toml_list(history_dirs)}",
        "",
        "# 参与查重与检索的目录（vault 内的相对路径）。日记、目标这类不想被检索的目录不要加进来。",
        f"index_dirs = {_toml_list(index_dirs)}",
        "",
    ])


def init(vault: Path, cards_dir: str = DEFAULT_CARDS_DIR, history_dirs=DEFAULT_HISTORY_DIRS,
         index_dirs=(), force: bool = False) -> Config:
    """在 vault 里建立 `.kb/`、卡片目录和配置文件。已有配置时不覆盖，除非 force。"""
    vault = Path(vault).resolve()
    if not vault.is_dir():
        raise ConfigError(f"vault 目录不存在: {vault}")
    cfg_path = vault / KB_DIRNAME / CONFIG_FILENAME
    if cfg_path.is_file() and not force:
        raise ConfigError(f"已经初始化过（{cfg_path}）；要重写配置请加 --force")
    cards = _norm_dir(cards_dir, "cards_dir")
    history = _norm_dirs(list(history_dirs), "history_dirs")
    (vault / KB_DIRNAME / INBOX_DIRNAME).mkdir(parents=True, exist_ok=True)
    (vault / cards).mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(render_toml(cards, history, list(index_dirs)), encoding="utf-8")
    return load(vault)
