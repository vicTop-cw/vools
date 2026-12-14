"""
vools.bridge.probe - 跨语言编译环境探测工具

提供一键检测本机/WSL/远程主机上已安装的编程语言编译器/运行时，
返回结构化的可用性报告。

主要功能：
1. probe_environment() - 检测本机环境
2. probe_wsl() - 检测 WSL Linux 子系统
3. print_report() - 友好的报告输出
4. get_available_languages() - 仅返回可用的语言列表

支持的语言（按桥接子包顺序）：
  c / cpp / rust / go / nim / cangjie / csharp / java / scala / 
  ruby / julia / r / freebasic / mojo /
  typescript / kotlin / zig / lua / dart / swift / php
"""

import os
import sys
import time
import copy
import threading
import concurrent.futures
import platform
import subprocess
import shutil
import json
from typing import Dict, List, Optional, Tuple, Any
from .core.compat.dataclass_compat import dataclass, field, asdict

_IS_WINDOWS = platform.system() == 'Windows'
_IS_LINUX = platform.system() == 'Linux'
_IS_MACOS = platform.system() == 'Darwin'

# WSL 探测总预算（秒）。WSL 探测要对每个语言 × 每个 command 各起一个
# wsl.exe 子进程，累计上百次；某些机器上 wsl.exe 到期后不退出，会把
# 调用方（如 bridges 全量测试）拖到分钟级甚至挂住。超预算后剩余语言
# 标记为「未探测」并立即返回，保证调用方总能拿到结果。
WSL_PROBE_BUDGET_SECONDS = 90

# `probe_all_wsl` 结果 TTL 缓存（键 = (语言元组,) 或 None；值 = (ts, reports)）。
_ALL_WSL_REPORT_CACHE: Dict[Any, Any] = {}
_ALL_WSL_REPORT_CACHE_TTL = 300.0

# 本机探测结果的进程级缓存：key=(lang, host) -> LanguageStatus。
# 单语言探测含 PATH 查询 + 版本命令 + WSL 回退（后者最贵），同一进程内
# 结果稳定；而 discover_all / configure_from_discovery / manager.get_status
# 等入口会反复触发全量探测，不缓存时 bridges 集成测试累计数百秒。
_LOCAL_PROBE_CACHE: Dict[Tuple[str, str, str], Any] = {}
# `_which_in_env` 临时改写 os.environ['PATH']，并行探测下必须串行化。
_WHICH_IN_ENV_LOCK = threading.Lock()
# WSL 发行版基本信息缓存（os-release / arch）。`probe_wsl` 每次调用都要
# 起 3 次 wsl 子进程（echo wsl-ready / cat /etc/os-release / uname -m），
# 单次 ~0.5s 起，`probe_with_extra_paths` 反复 WSL 回退时累计 10s+。
_WSL_DISTRO_INFO_CACHE: Dict[str, Dict[str, str]] = {}

# `probe_environment` 整体结果的进程级缓存：key=(languages, extra_env_sig) -> ProbeReport。
# 单语言探测含 PATH 查询 + 版本命令 + WSL 回退（后者最贵），`probe_with_extra_paths`
# 传入 extra_env 时逐语言缓存（_LOCAL_PROBE_CACHE）不生效，`discover_all` / 
# `configure_from_discovery` 反复全量扫描时累计数百秒。这里按 extra_env 签名
# 缓存整体报告，同一 (languages, PATH 快照) 重复调用命中。
_REPORT_CACHE: Dict[Tuple[Any, str], Any] = {}

# WSL 单语言探测结果的进程级缓存：key=(lang, dist) -> LanguageStatus。
# `wsl -d <dist> -- which <cmd>` 冷启动后单次 1-5s，`probe_all_wsl` 全量
# 27 门语言 × 多命令可拖到 90s 预算上限（WSL_PROBE_BUDGET_SECONDS）。
# WSL 发行版装了命令不会消失，同一进程内缓存稳定。
# 注意：LanguageStatus 是可变 dataclass，缓存前用 copy.deepcopy 拷贝，
# 避免调用方修改缓存的报告时污染缓存。
_WSL_PROBE_CACHE: Dict[Tuple[str, str], Any] = {}


def reset_probe_cache() -> None:
    """清空本机探测缓存（测试或环境变化后调用）。"""
    _LOCAL_PROBE_CACHE.clear()
    _REPORT_CACHE.clear()
    _WSL_PROBE_CACHE.clear()
    _WSL_DISTRO_INFO_CACHE.clear()

# ============================================================================
# 语言探测配置
# ============================================================================
# 每种语言的探测命令列表（按优先级），找到任一即视为可用
# version_cmd 用于获取版本号
# install_hint 提供安装建议
# ============================================================================

LANGUAGE_PROBES: Dict[str, Dict[str, Any]] = {
    # ---------- 系统级编译语言 ----------
    'c': {
        'commands': ['gcc', 'clang', 'cl', 'cc'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '系统级',
        'install_hint': {
            'Windows': '安装 MinGW-w64 或 Visual Studio Build Tools',
            'Linux': 'sudo apt install gcc  # Debian/Ubuntu',
            'Darwin': 'xcode-select --install',
        },
    },
    'cpp': {
        'commands': ['g++', 'clang++', 'cl', 'c++'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '系统级',
        'install_hint': {
            'Windows': '安装 MinGW-w64 或 Visual Studio Build Tools',
            'Linux': 'sudo apt install g++',
            'Darwin': 'xcode-select --install',
        },
    },
    'rust': {
        'commands': ['rustc', 'cargo'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '系统级',
        'install_hint': {
            'Windows': '访问 https://rustup.rs/ 一键安装',
            'Linux': 'curl --proto =https --tlsv1.2 -sSf https://sh.rustup.rs | sh',
            'Darwin': 'brew install rust  # 或使用 rustup',
        },
    },
    'go': {
        'commands': ['go'],
        'version_args': ['version'],
        'version_pattern': r'go(\d+\.\d+(?:\.\d+)?)',
        'category': '系统级',
        'install_hint': {
            'Windows': 'https://go.dev/dl/ 下载 MSI',
            'Linux': 'sudo apt install golang-go  # 或从官网下载',
            'Darwin': 'brew install go',
        },
    },
    'nim': {
        'commands': ['nim'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '系统级',
        'install_hint': {
            'Windows': 'https://nim-lang.org/install_windows.html',
            'Linux': 'sudo apt install nim  # 或使用 choosenim',
            'Darwin': 'brew install nim',
        },
    },
    'cangjie': {
        'commands': ['cjc'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '系统级',
        'install_hint': {
            'Windows': '下载 仓颉 SDK: https://cangjie-lang.cn/',
            'Linux': '下载 仓颉 SDK: https://cangjie-lang.cn/',
            'Darwin': '下载 仓颉 SDK: https://cangjie-lang.cn/',
        },
    },
    'zig': {
        'commands': ['zig'],
        'version_args': ['version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '系统级',
        'install_hint': {
            'Windows': 'https://ziglang.org/download/ 下载 zip 解压即可',
            'Linux': 'snap install zig  # 或官网下载',
            'Darwin': 'brew install zig',
        },
    },

    # ---------- JVM 生态 ----------
    'java': {
        'commands': ['java', 'javac'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+(?:\.\d+)?(?:\.\d+)?)',
        'category': 'JVM',
        'install_hint': {
            'Windows': 'https://adoptium.net/ 下载 JDK',
            'Linux': 'sudo apt install default-jdk',
            'Darwin': 'brew install openjdk',
        },
    },
    'kotlin': {
        'commands': ['kotlinc', 'kotlin'],
        'version_args': ['-version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': 'JVM',
        'wsl_shell_env': 'source ~/.sdkman/bin/sdkman-init.sh 2>/dev/null',
        'install_hint': {
            'Windows': 'https://kotlinlang.org/docs/command-line.html',
            'Linux': 'sudo snap install kotlin --classic',
            'Darwin': 'brew install kotlin',
        },
    },
    'scala': {
        'commands': ['scala', 'scalac'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': 'JVM',
        'install_hint': {
            'Windows': 'https://www.scala-lang.org/download/',
            'Linux': 'sudo apt install scala',
            'Darwin': 'brew install scala',
        },
    },

    # ---------- .NET 生态 ----------
    'csharp': {
        'commands': ['dotnet', 'csc', 'mcs'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '.NET',
        'install_hint': {
            'Windows': 'https://dotnet.microsoft.com/download',
            'Linux': 'sudo apt install dotnet-sdk-8.0',
            'Darwin': 'brew install --cask dotnet-sdk',
        },
    },

    # ---------- 脚本语言 ----------
    'ruby': {
        'commands': ['ruby'],
        'version_args': ['--version'],
        'version_pattern': r'ruby (\d+\.\d+(?:\.\d+)?)',
        'category': '脚本',
        'install_hint': {
            'Windows': 'https://rubyinstaller.org/',
            'Linux': 'sudo apt install ruby-full',
            'Darwin': '系统自带，或 brew install ruby',
        },
    },
    'php': {
        'commands': ['php'],
        'version_args': ['--version'],
        'version_pattern': r'PHP (\d+\.\d+(?:\.\d+)?)',
        'category': '脚本',
        'install_hint': {
            'Windows': 'https://windows.php.net/download/',
            'Linux': 'sudo apt install php',
            'Darwin': 'brew install php',
        },
    },
    'lua': {
        'commands': ['luajit', 'lua'],
        'version_args': ['--version', '-v'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '脚本',
        'install_hint': {
            'Windows': 'https://luajit.org/download.html',
            'Linux': 'sudo apt install luajit',
            'Darwin': 'brew install luajit',
        },
    },
    'freebasic': {
        'commands': ['fbc64', 'fbc32', 'fbc'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '脚本',
        'install_hint': {
            'Windows': 'https://www.freebasic.net/',
            'Linux': 'sudo apt install freebasic',
            'Darwin': 'brew install freebasic',
        },
    },

    # ---------- 科学计算 ----------
    'julia': {
        'commands': ['julia'],
        'version_args': ['--version'],
        'version_pattern': r'julia version (\d+\.\d+(?:\.\d+)?)',
        'category': '科学计算',
        'install_hint': {
            'Windows': 'https://julialang.org/downloads/',
            'Linux': 'sudo apt install julia  # 或官网安装脚本',
            'Darwin': 'brew install --cask julia',
        },
    },
    'r': {
        'commands': ['R', 'Rscript'],
        'version_args': ['--version'],
        'version_pattern': r'R version (\d+\.\d+(?:\.\d+)?)',
        'category': '科学计算',
        'install_hint': {
            'Windows': 'https://cran.r-project.org/bin/windows/base/',
            'Linux': 'sudo apt install r-base',
            'Darwin': 'brew install r',
        },
    },

    # ---------- AI/ML 专用 ----------
    'mojo': {
        'commands': ['mojo'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': 'AI/ML',
        'install_hint': {
            'Windows': 'https://modular.com/mojo  # 当前仅支持 Linux/macOS',
            'Linux': 'curl -s https://get.modular.com | sh -',
            'Darwin': 'https://modular.com/mojo',
        },
    },

    # ---------- 建议新增 ----------
    'typescript': {
        'commands': ['tsc', 'node', 'npm'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '脚本',
        'install_hint': {
            'Windows': 'https://nodejs.org/ 下载安装 Node.js',
            'Linux': 'sudo apt install nodejs npm',
            'Darwin': 'brew install node',
        },
    },
    'dart': {
        'commands': ['dart', 'flutter'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '脚本',
        'install_hint': {
            'Windows': 'https://dart.dev/get-dart',
            'Linux': 'sudo apt install dart',
            'Darwin': 'brew install dart',
        },
    },
    'swift': {
        'commands': ['swift'],
        'version_args': ['--version'],
        'version_pattern': r'Swift version (\d+\.\d+(?:\.\d+)?)',
        'category': '系统级',
        'install_hint': {
            'Windows': 'https://www.swift.org/download/  # Windows 支持有限',
            'Linux': 'https://www.swift.org/download/',
            'Darwin': 'xcode-select --install  # 或 brew install swift',
        },
    },

    # ---------- 更多桥接子包语言 ----------
    'moonbit': {
        'commands': ['moon'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '系统级',
        'install_hint': {
            'Windows': 'https://www.moonbitlang.cn/ 下载安装',
            'Linux': 'https://www.moonbitlang.cn/ 下载安装',
            'Darwin': 'https://www.moonbitlang.cn/ 下载安装',
        },
    },
    'perl': {
        'commands': ['perl'],
        'version_args': ['--version'],
        'version_pattern': r'v(\d+\.\d+(?:\.\d+)?)',
        'category': '脚本',
        'install_hint': {
            'Windows': 'https://strawberryperl.com/ 或 ActivePerl',
            'Linux': 'sudo apt install perl',
            'Darwin': '系统自带，或 brew install perl',
        },
    },
    'vbnet': {
        'commands': ['vbc', 'dotnet'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '.NET',
        'install_hint': {
            'Windows': '安装 .NET SDK: https://dotnet.microsoft.com/download',
            'Linux': 'sudo apt install dotnet-sdk-8.0',
            'Darwin': 'brew install --cask dotnet-sdk',
        },
    },
    'vbscript': {
        'commands': ['cscript', 'wscript'],
        'version_args': ['//B'],
        'version_pattern': r'version (\d+\.\d+)',
        'category': '脚本',
        'install_hint': {
            'Windows': 'Windows 系统自带',
            'Linux': '不支持',
            'Darwin': '不支持',
        },
    },
    'zig': {
        'commands': ['zig'],
        'version_args': ['version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '系统级',
        'install_hint': {
            'Windows': 'https://ziglang.org/download/ 下载 zip 解压即可',
            'Linux': 'snap install zig  # 或官网下载',
            'Darwin': 'brew install zig',
        },
    },
    'lua': {
        'commands': ['luajit', 'lua'],
        'version_args': ['-v'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '脚本',
        'install_hint': {
            'Windows': 'https://luajit.org/download.html',
            'Linux': 'sudo apt install luajit',
            'Darwin': 'brew install luajit',
        },
    },
    'php': {
        'commands': ['php'],
        'version_args': ['--version'],
        'version_pattern': r'PHP (\d+\.\d+(?:\.\d+)?)',
        'category': '脚本',
        'install_hint': {
            'Windows': 'https://windows.php.net/download/',
            'Linux': 'sudo apt install php',
            'Darwin': 'brew install php',
        },
    },
    'powershell': {
        'commands': ['pwsh', 'powershell'],
        'version_args': ['-NoProfile', '-Command', '$PSVersionTable.PSVersion.ToString()'],
        'version_pattern': r'(\d+\.\d+\.\d+)',
        'category': '脚本',
        'install_hint': {
            'Windows': 'Windows 系统自带 PowerShell 5.1，PowerShell 7+: https://github.com/PowerShell/PowerShell/releases',
            'Linux': 'https://learn.microsoft.com/en-us/powershell/scripting/install/installing-powershell-on-linux',
            'Darwin': 'brew install powershell',
        },
    },
    'shell': {
        'commands': ['bash', 'sh', 'zsh'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '脚本',
        'install_hint': {
            'Windows': '使用 WSL 或 Git Bash',
            'Linux': '系统自带',
            'Darwin': '系统自带',
        },
    },

    # ---------- 自定义工具链（路径由 vools.bridge.configs 统一解析） ----------
    'tnr': {
        'commands': ['tnr'],
        'version_args': ['version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '张量语言',
        'install_hint': {
            'Windows': '设置 VOOLS_TNR_ROOT 指向 Tnr 工程根',
            'Linux': '把 tnr 加入 PATH',
            'Darwin': '把 tnr 加入 PATH',
        },
    },
    'lz': {
        'commands': ['lang-zone', 'lz', 'lzc'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '转译语言',
        'install_hint': {
            'Windows': '设置 VOOLS_LZ_ROOT 指向 lang-zone 工程根',
            'Linux': '把 lang-zone 加入 PATH',
            'Darwin': '把 lang-zone 加入 PATH',
        },
    },
    'zi': {
        'commands': ['zhi', 'elixir'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '中文编程语言',
        'install_hint': {
            'Windows': '设置 VOOLS_ZI_ROOT 指向兹工程根（含 zhi/src）',
            'Linux': '设置 VOOLS_ZI_ROOT 指向兹工程根',
            'Darwin': '设置 VOOLS_ZI_ROOT 指向兹工程根',
        },
    },
    'pentad': {
        'commands': ['p5c'],
        'version_args': ['--version'],
        'version_pattern': r'(\d+\.\d+(?:\.\d+)?)',
        'category': '多范式语言',
        'install_hint': {
            'Windows': '设置 VOOLS_PENTAD_ROOT 指向 Pentad 工程根',
            'Linux': '设置 VOOLS_PENTAD_ROOT 指向 Pentad 工程根',
            'Darwin': '设置 VOOLS_PENTAD_ROOT 指向 Pentad 工程根',
        },
    },
}

# 已被 vools.bridge 子包实现覆盖的语言
BRIDGE_SUPPORTED = {
    'c', 'cpp', 'rust', 'go', 'nim', 'cangjie', 'csharp',
    'java', 'scala', 'ruby', 'julia', 'r', 'freebasic', 'mojo',
    'typescript', 'kotlin', 'zig', 'lua', 'dart', 'swift', 'php',
    'moonbit', 'perl', 'vbnet', 'vbscript', 'powershell', 'shell',
    'tnr', 'lz', 'zi', 'pentad',
}


# ============================================================================
# 探测结果数据类
# ============================================================================

@dataclass
class LanguageStatus:
    """单个语言的探测结果"""
    name: str
    available: bool = False
    path: Optional[str] = None       # 可执行文件路径
    version: Optional[str] = None    # 版本号
    command: Optional[str] = None    # 实际使用的命令
    category: str = ''
    install_hint: str = ''
    error: Optional[str] = None      # 探测失败时的错误信息

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ProbeReport:
    """完整的探测报告"""
    platform: str
    arch: str
    python_version: str
    languages: Dict[str, LanguageStatus] = field(default_factory=dict)
    host: str = 'local'              # 'local' / 'wsl' / 'ssh://...'

    def is_available(self, lang: str) -> bool:
        return self.languages.get(lang, LanguageStatus(name=lang)).available

    def available_languages(self) -> List[str]:
        """返回已安装的语言列表"""
        return [name for name, st in self.languages.items() if st.available]

    def missing_languages(self) -> List[str]:
        """返回未安装的语言列表"""
        return [name for name, st in self.languages.items() if not st.available]

    def to_dict(self) -> Dict[str, Any]:
        return {
            'platform': self.platform,
            'arch': self.arch,
            'python_version': self.python_version,
            'host': self.host,
            'languages': {k: v.to_dict() for k, v in self.languages.items()},
        }


# ============================================================================
# 核心探测函数
# ============================================================================

def _fill_version(status: 'LanguageStatus', lang: str, path: str,
                  config: Dict[str, Any],
                  env: Optional[Dict[str, str]] = None) -> None:
    """为已解析的工具链路径填充版本号（目录型工具链尽力而为）。"""
    # 目录/包形态：不执行，尝试读 __version__ 或标记文件
    if os.path.isdir(path):
        try:
            sys_path_backup = list(sys.path)
            sys.path.insert(0, path)
            try:
                pkg_name = os.path.basename(os.path.dirname(path)) or lang
                mod = __import__(pkg_name)
                ver = getattr(mod, '__version__', None)
                if ver:
                    status.version = str(ver)
                    return
            finally:
                sys.path = sys_path_backup
        except Exception:
            pass
        status.version = '<dir>'
        return

    try:
        version_args = config.get('version_args', ['--version'])
        result = _run_cmd_timeout([path] + version_args, timeout=5, env=env)
        raw_output = (result.stdout or b'') + (result.stderr or b'')
        output = ''
        for enc in ('utf-8', 'gbk', 'cp936', 'latin-1'):
            try:
                output = raw_output.decode(enc)
                break
            except (UnicodeDecodeError, LookupError):
                continue
        if not output:
            output = raw_output.decode('utf-8', errors='ignore')
        if output:
            import re
            pat = config.get('version_pattern', r'(\d+\.\d+(?:\.\d+)?)')
            m = re.search(pat, output)
            if m:
                status.version = m.group(1)
            else:
                first_line = output.strip().split('\n')[0]
                status.version = first_line[:80]
    except Exception:
        status.version = 'unknown'


def _run_cmd_timeout(cmd: List[str], timeout: float = 5,
                     env: Optional[Dict[str, str]] = None,
                     cwd: Optional[str] = None,
                     input_data: Optional[str] = None) -> subprocess.CompletedProcess:
    """执行子进程并保证超时后杀掉整棵进程树。

    `subprocess.run(timeout=N)` 在 Windows 上只杀直接子进程：如果命令是
    `.BAT`/`.CMD`（如 elixir.BAT / scala.BAT），批处理会再 spawn 一个
    慢启动的孙进程（BEAM / JVM），超时后孙进程继续跑，调用方却被阻塞
    到孙进程退出为止——`_fill_version` 里 `elixir --version` 实测卡 16s
    远超 timeout=5。这里改用 `Popen` + `communicate(timeout=N)`，
    超时后 kill 进程组（Unix setsid / Windows CREATE_NEW_PROCESS_GROUP）
    并 `taskkill /F /T` 兜底，保证按时返回。

    `cwd` 传入时作为子进程工作目录（兼容各语言编译模块原本传 cwd= 的调用方）。
    `input_data` 传入时作为 stdin 内容（UTF-8 编码），
    兼容 `subprocess.run(..., input=...)` 的调用方（如 java `call_func`）。
    """
    kwargs: Dict[str, Any] = {}
    if _IS_WINDOWS:
        kwargs['creationflags'] = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    else:
        kwargs['preexec_fn'] = os.setsid
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        stdin=subprocess.PIPE if input_data is not None else None,
        env=env, cwd=cwd, **kwargs,
    )
    try:
        stdout, stderr = proc.communicate(
            input=input_data.encode('utf-8') if input_data is not None else None,
            timeout=timeout,
        )
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc)
        try:
            stdout, stderr = proc.communicate(timeout=2)
        except Exception:
            stdout, stderr = b'', b''
        return subprocess.CompletedProcess(cmd, -9, stdout, stderr)


def _kill_process_tree(proc: subprocess.Popen) -> None:
    """杀掉 proc 及其整棵子进程树。"""
    try:
        if _IS_WINDOWS:
            _run_cmd_timeout(
                ['taskkill', '/F', '/T', '/PID', str(proc.pid)],
                timeout=5,
            )
        else:
            os.killpg(os.getpgid(proc.pid), 9)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _probe_one(lang: str, config: Dict[str, Any], env: Optional[Dict[str, str]] = None) -> LanguageStatus:
    """
    探测单个语言

    Args:
        lang: 语言名
        config: LANGUAGE_PROBES 中的配置
        env: 可选的环境变量（用于远程主机/WSL）
    """
    status = LanguageStatus(
        name=lang,
        category=config.get('category', ''),
    )

    # 优先使用 vools.bridge.configs 解析（覆盖 PATH 之外的项目根/用户 JSON/覆盖项）
    try:
        from . import configs as _configs
        resolved = _configs.resolve_compiler(lang)
    except Exception:
        resolved = None
    if resolved and os.path.exists(resolved):
        status.path = resolved
        status.command = os.path.basename(resolved) if not os.path.isdir(resolved) \
            else resolved
        _fill_version(status, lang, resolved, config, env)
        status.available = True
        try:
            _configs.set_discovered(lang, resolved, status.version or '')
        except Exception:
            pass
        return status

    for cmd in config['commands']:
        # 优先使用 which 查找路径
        if env is None:
            path = shutil.which(cmd)
        else:
            # 在指定环境中查找
            path = _which_in_env(cmd, env)

        if path:
            status.path = path
            status.command = cmd
            # 获取版本
            try:
                version_args = config.get('version_args', ['--version'])
                result = _run_cmd_timeout(
                    [path] + version_args,
                    timeout=5, env=env,
                )
                # 尝试多种编码解码输出
                raw_output = (result.stdout or b'') + (result.stderr or b'')
                output = ''
                for enc in ('utf-8', 'gbk', 'cp936', 'latin-1'):
                    try:
                        output = raw_output.decode(enc)
                        break
                    except (UnicodeDecodeError, LookupError):
                        continue
                if not output:
                    output = raw_output.decode('utf-8', errors='ignore')

                if output:
                    import re
                    pat = config.get('version_pattern', r'(\d+\.\d+(?:\.\d+)?)')
                    m = re.search(pat, output)
                    if m:
                        status.version = m.group(1)
                    else:
                        # 取第一行作为版本描述
                        first_line = output.strip().split('\n')[0]
                        status.version = first_line[:80]
                status.available = True
            except Exception as e:
                status.available = True  # 找到命令就算可用
                status.version = 'unknown'
                status.error = f'版本检测失败: {e}'
            break
        else:
            status.error = f'未找到命令 {cmd}'

    if not status.available:
        platform_key = platform.system()
        hints = config.get('install_hint', {})
        status.install_hint = hints.get(platform_key, hints.get('Linux', '请参考官方文档'))

    return status


def _which_in_env(cmd: str, env: Dict[str, str]) -> Optional[str]:
    """在指定环境变量中查找命令（跨平台）"""
    import shutil as _shutil

    # 临时修改环境变量，使用 shutil.which 查找。并行探测下多个线程会
    # 同时进这里，不加锁会互相覆盖 os.environ['PATH']，导致查错目录
    # 甚至查挂（PATH 指向不存在的盘符）。用全局锁串行化这个段。
    with _WHICH_IN_ENV_LOCK:
        old_path = os.environ.get('PATH', '')
        try:
            path_env = env.get('PATH', '')
            if path_env:
                os.environ['PATH'] = path_env
            return _shutil.which(cmd)
        finally:
            os.environ['PATH'] = old_path


def _probe_one_parallel(lang: str, host: str,
                        env: Optional[Dict[str, str]],
                        env_sig: str = 'None') -> LanguageStatus:
    """线程安全的单语言探测（供 ThreadPoolExecutor 调用）。

    与 `probe_environment` 内联逻辑等价：处理未知语言、进程级缓存读写、
    实际探测。缓存键含 env 签名，不同 `extra_env`（如 PATH）互不污染。
    Python dict 的 get/set 在 GIL 下线程安全，无锁即可。
    """
    config = LANGUAGE_PROBES.get(lang)
    if not config:
        return LanguageStatus(
            name=lang,
            available=False,
            error='未在 LANGUAGE_PROBES 中注册',
            install_hint='请在 vools.bridge.probe.LANGUAGE_PROBES 中添加该语言',
        )
    key = (lang, host, env_sig)
    cached = _LOCAL_PROBE_CACHE.get(key)
    if cached is not None:
        # 返回副本：LanguageStatus 是可变 dataclass，调用方（如
        # probe_with_extra_paths 的 WSL 回退）会原地改 available/path，
        # 直接返回缓存对象会污染缓存、下轮探测拿到脏结果。
        return copy.deepcopy(cached)
    st = _probe_one(lang, config, env=env)
    _LOCAL_PROBE_CACHE[key] = copy.deepcopy(st)
    return st


def probe_environment(
    languages: Optional[List[str]] = None,
    host: str = 'local',
    extra_env: Optional[Dict[str, str]] = None,
) -> ProbeReport:
    """
    探测指定环境的编程语言编译器/运行时可用性

    Args:
        languages: 要探测的语言列表，None 表示探测所有
        host: 主机标识（'local' / 'wsl' / 'ssh://...'）
        extra_env: 额外的环境变量

    Returns:
        ProbeReport: 完整的探测报告
    """
    # 整体报告缓存：同一 (languages, extra_env 签名) 重复探测直接返回。
    # `probe_with_extra_paths` 传入 extra_env 时逐语言缓存不生效，重复调用
    # `discover_all` / `configure_from_discovery` 会全量重探（累计数百秒）。
    # 只对「本机环境」（host='local'）启用，远程/WSL 探测不受影响。
    _cache_sig = None
    if not extra_env and host == 'local':
        _cache_sig = 'None'
    elif extra_env and host == 'local':
        _cache_sig = ';'.join(f'{k}={v}' for k, v in sorted(extra_env.items()))
    _report_key = (tuple(languages) if languages else None, _cache_sig)
    _cached_report = _REPORT_CACHE.get(_report_key) if _cache_sig is not None else None
    if _cached_report is not None:
        return copy.deepcopy(_cached_report)

    # 准备环境变量
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)

    # 若用户设置了 VOOLS_PROJECTS_ROOT，先自动发现各工程根（不硬编码路径）
    try:
        from . import configs as _configs
        if os.environ.get('VOOLS_PROJECTS_ROOT'):
            _configs.discover_project_roots()
        if not _configs.all_project_roots() and not _configs.all_overrides():
            # 未加载用户 JSON 时先加载一次（幂等）
            _configs.load_user_config()
    except Exception:
        pass

    # 准备探测目标
    if languages is None:
        languages = list(LANGUAGE_PROBES.keys())

    # 基础信息
    report = ProbeReport(
        platform=f"{platform.system()} {platform.release()}",
        arch=platform.machine(),
        python_version=sys.version.split()[0],
        host=host,
    )

    # 所有探测结果都可缓存：用 env 签名区分不同环境（extra_env 为空 → 'None'，
    # 传了 PATH 等 → 按 key=value 排序拼接）。旧实现只在 extra_env 为空时缓存，
    # `probe_with_extra_paths` 每次全量重探 31 门语言（累计 28s+）。
    # 并行探测所有语言：_probe_one 主要开销在 subprocess（WSL 探测 /
    # 版本检测），子进程执行期间释放 GIL，线程并行可把 31 门语言
    # 从 ~12s 串行降到「最慢单语言 + 调度开销」。Python dict 的
    # get/set 在 GIL 下线程安全，缓存读写无需加锁。
    _cache_sig_all = _cache_sig if _cache_sig is not None else 'None'
    _parallel_workers = min(8, max(1, len(languages)))
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=_parallel_workers) as _ex:
        _futures = {
            _ex.submit(_probe_one_parallel, lang, host, env, _cache_sig_all): lang
            for lang in languages
        }
        for _fut in concurrent.futures.as_completed(_futures):
            _lang = _futures[_fut]
            try:
                report.languages[_lang] = _fut.result()
            except Exception as _e:  # 单语言失败不阻塞整批
                report.languages[_lang] = LanguageStatus(
                    name=_lang,
                    available=False,
                    error=f'probe error: {_e}',
                )

    if _cache_sig is not None:
        _REPORT_CACHE[_report_key] = copy.deepcopy(report)

    return report


def probe_wsl(
    dist: Optional[str] = None,
    languages: Optional[List[str]] = None,
) -> ProbeReport:
    """
    探测 WSL（Windows Subsystem for Linux）中的环境

    Args:
        dist: WSL 发行版名称（默认自动选择第一个可用发行版）
        languages: 要探测的语言列表
    """
    if not _IS_WINDOWS:
        # 非 Windows 平台直接探测本地
        return probe_environment(languages=languages, host='wsl(unsupported-on-platform)')

    # 自动选择默认 WSL 发行版
    if dist is None:
        distros = list_wsl_distributions()
        dist = distros[0] if distros else 'Ubuntu'

    # 检查 wsl 是否可用
    if shutil.which('wsl') is None:
        report = ProbeReport(
            platform='WSL (unavailable)',
            arch=platform.machine(),
            python_version=sys.version.split()[0],
            host=f'wsl:{dist}',
        )
        for lang in (languages or list(LANGUAGE_PROBES.keys())):
            st = LanguageStatus(
                name=lang,
                available=False,
                error='wsl 命令不可用，请先安装 WSL',
                install_hint='wsl --install  # PowerShell 管理员模式',
            )
            report.languages[lang] = st
        return report

    # 在 WSL 中探测每个语言
    if languages is None:
        languages = list(LANGUAGE_PROBES.keys())

    # WSL 探测总预算：见下方循环里的说明。超时后剩余语言标记为未探测，
    # 避免上百次 wsl 子进程把调用方拖死。
    _wsl_budget_deadline = time.time() + WSL_PROBE_BUDGET_SECONDS

    # 探测 WSL 发行版：基本信息（os-release / arch）进程级缓存，避免每次
    # 调用都起 3 次 wsl 子进程。`probe_with_extra_paths` 反复 WSL 回退时
    # 能省下 ~10s。
    _dist_info = _WSL_DISTRO_INFO_CACHE.get(dist)
    if _dist_info is None:
        try:
            check = _run_cmd_timeout(
                ['wsl', '-d', dist, '--', 'echo', 'wsl-ready'],
                timeout=10,
            )
            stdout_text = check.stdout.decode('utf-8', errors='ignore')
            if check.returncode != 0 or 'wsl-ready' not in stdout_text:
                stderr_text = check.stderr.decode('utf-8', errors='ignore')
                raise RuntimeError(f'WSL 发行版 {dist} 不可用: {stderr_text}')
            # 获取 WSL 的发行版信息
            try:
                info = _run_cmd_timeout(
                    ['wsl', '-d', dist, '--', 'cat', '/etc/os-release'],
                    timeout=5,
                )
                os_info = info.stdout.decode('utf-8', errors='ignore').strip().split('\n')[0] if info.returncode == 0 else 'WSL Linux'
            except Exception:
                os_info = 'WSL Linux'
            _arch = platform.machine()
            try:
                arch_info = _run_cmd_timeout(
                    ['wsl', '-d', dist, '--', 'uname', '-m'],
                    timeout=5,
                )
                _arch = arch_info.stdout.decode('utf-8', errors='ignore').strip() or platform.machine()
            except Exception:
                _arch = platform.machine()
            _dist_info = {'os': os_info, 'arch': _arch}
            _WSL_DISTRO_INFO_CACHE[dist] = _dist_info
        except Exception as e:
            report = ProbeReport(
                platform='WSL (error)',
                arch=platform.machine(),
                python_version=sys.version.split()[0],
                host=f'wsl:{dist}',
            )
            st = LanguageStatus(
                name='<wsl>',
                available=False,
                error=str(e),
            )
            report.languages['<wsl>'] = st
            return report
    os_info = _dist_info['os']
    arch = _dist_info['arch']

    report = ProbeReport(
        platform=os_info,
        arch=arch,
        python_version=sys.version.split()[0],  # 本机 Python 版本（WSL 中的 Python 需要单独探测）
        host=f'wsl:{dist}',
    )

    # WSL 探测要对「每个语言 × 每个 command」各起一次 wsl 进程，
    # 累计可达上百次。某些机器上 wsl.exe 到期后不退出，整个探测会
    # 拖到分钟级甚至挂住（bridges 全量跑不完即此因）。
    # 这里加总预算：超时就把剩余语言标记为未探测，保证调用方
    # 一定能拿到返回值而不是无限等下去。
    _remaining = []
    # 2026-12-14：先做一次批量 `command -v` 预检——未安装的语言直接短路，
    # 不再逐语言起 wsl 子进程（冷启动 31.8s → 预计 <5s）。
    _which_map = _wsl_which_map(dist, languages) if _IS_WINDOWS else {}
    for _lang in languages:
        if time.time() > _wsl_budget_deadline:
            report.languages[_lang] = LanguageStatus(
                name=_lang,
                category=LANGUAGE_PROBES.get(_lang, {}).get('category', ''),
                available=False,
                error='WSL 探测超预算（{}s 内未完成），未探测'.format(
                    WSL_PROBE_BUDGET_SECONDS),
            )
        elif _which_map and _lang not in _which_map and not (
                LANGUAGE_PROBES.get(_lang, {}).get('wsl_shell_env')):
            st = LanguageStatus(
                name=_lang,
                category=LANGUAGE_PROBES.get(_lang, {}).get('category', ''),
                available=False,
                error='WSL 未安装（批量预检未命中）',
            )
            _WSL_PROBE_CACHE[(_lang, dist)] = copy.deepcopy(st)
            report.languages[_lang] = st
        else:
            _remaining.append(_lang)
    # 并行探测剩余语言：实测 wsl 子进程并行 6 路 ~3x 加速
    # （6 次 `wsl which python3` 串行 1.37s → 并行 0.46s）。
    _wsl_workers = min(8, max(1, len(_remaining)))
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=_wsl_workers) as _ex:
        _futures = {
            _ex.submit(_probe_one_wsl_parallel, _lang, dist): _lang
            for _lang in _remaining
        }
        for _fut in concurrent.futures.as_completed(_futures):
            _lang = _futures[_fut]
            try:
                report.languages[_lang] = _fut.result()
            except Exception as _e:  # 单语言失败不阻塞整批
                report.languages[_lang] = LanguageStatus(
                    name=_lang,
                    category=LANGUAGE_PROBES.get(_lang, {}).get('category', ''),
                    available=False,
                    error=f'WSL probe error: {_e}',
                )

    return report


def _wsl_which_map(dist: str, languages: List[str]) -> Dict[str, str]:
    """一次 `wsl` 调用批量 `command -v`，返回 {lang: path}。

    2026-12-14：旧实现每门语言各起一次 `wsl -- which X`（27 门 × 1-5s，
    冷启动实测 `probe_all_wsl` 31.8s）。把「有没有」预检压成单次 bash，
    未安装的语言直接短路，不再为它们付逐语言子进程代价。

    返回空 dict 表示**批量预检本身失败**（调用方应回退到逐语言探测）。
    """
    pairs = []
    for lang in languages:
        cfg = LANGUAGE_PROBES.get(lang) or {}
        if cfg.get('wsl_shell_env'):
            # 走 shell 环境注入的语言（PATH 需 source 后才可见）不能靠裸
            # command -v 预检，由调用方按老路探测。
            continue
        for c in cfg.get('commands', []):
            safe = ''.join(ch for ch in str(c) if ch.isalnum() or ch in '._+-')
            if safe:
                pairs.append((lang, safe))
    if not pairs:
        return {}
    lines = [
        "p=$(command -v %s 2>/dev/null); [ -n \"$p\" ] && echo 'V|%s|%s|'\"$p\"" % (c, lang, c)
        for lang, c in pairs
    ]
    try:
        r = _run_cmd_timeout(['wsl', '-d', dist, '--', 'bash', '-c', '; '.join(lines)],
                             timeout=10)
    except Exception:
        return {}
    out = (r.stdout or b'').decode('utf-8', errors='ignore')
    mapping: Dict[str, str] = {}
    for ln in out.splitlines():
        parts = ln.split('|')
        if len(parts) >= 4 and parts[0] == 'V':
            mapping.setdefault(parts[1], parts[3].strip())
    return mapping


def _probe_one_wsl_parallel(lang: str, dist: str) -> LanguageStatus:
    """线程安全的单语言 WSL 探测（供 ThreadPoolExecutor 调用）。"""
    config = LANGUAGE_PROBES.get(lang)
    if not config:
        return LanguageStatus(
            name=lang,
            available=False,
            error='未在 LANGUAGE_PROBES 中注册',
        )
    return _probe_one_wsl(lang, config, dist)


def _probe_one_wsl(lang: str, config: Dict[str, Any], dist: str) -> LanguageStatus:
    """在 WSL 中探测单个语言"""
    # 进程级缓存：同一 (lang, dist) 重复探测是浪费（每次 wsl 子进程
    # 1-5s），`discover_all` / `probe_all_wsl` 反复全量扫描时会累计数百秒。
    _key = (lang, dist)
    _cached = _WSL_PROBE_CACHE.get(_key)
    if _cached is not None:
        return copy.deepcopy(_cached)
    status = LanguageStatus(
        name=lang,
        category=config.get('category', ''),
    )

    shell_env = config.get('wsl_shell_env', '')

    for cmd in config['commands']:
        try:
            # 检查命令是否存在（优先直接 which，失败时尝试加载 shell 环境）
            path = None
            for use_shell in (False, True):
                if use_shell and not shell_env:
                    continue
                if use_shell:
                    check = _run_cmd_timeout(
                        ['wsl', '-d', dist, '--', 'bash', '-c', f'{shell_env}; which {cmd}'],
                        timeout=5,
                    )
                else:
                    check = _run_cmd_timeout(
                        ['wsl', '-d', dist, '--', 'which', cmd],
                        timeout=5,
                    )
                stdout_text = check.stdout.decode('utf-8', errors='ignore').strip()
                if check.returncode == 0 and stdout_text:
                    path = stdout_text
                    break

            if path:
                status.path = path
                status.command = cmd
                # 获取版本
                try:
                    version_args = config.get('version_args', ['--version'])
                    if shell_env:
                        result = _run_cmd_timeout(
                            ['wsl', '-d', dist, '--', 'bash', '-c',
                             f'{shell_env}; {" ".join([cmd] + version_args)}'],
                            timeout=5,
                        )
                    else:
                        result = _run_cmd_timeout(
                            ['wsl', '-d', dist, '--', cmd] + version_args,
                            timeout=5,
                        )
                    # WSL 输出可能是 GBK 编码，统一容错处理
                    # 注意：循环内 decode 必须用 strict（不传 errors）——
                    # 传 errors='ignore' 会让 decode 永不抛 UnicodeDecodeError，
                    # 于是第一个编码（utf-8）恒"成功"且产出乱码，GBK/cp936
                    # 分支全是死代码（BUG-13.24）。先 strict 试各编码，全失败
                    # 才 fallback 到 errors='ignore' 兜底。
                    for enc in ('utf-8', 'gbk', 'cp936', 'latin-1'):
                        try:
                            output = (result.stdout or b'').decode(enc) \
                                + (result.stderr or b'').decode(enc)
                            break
                        except (UnicodeDecodeError, LookupError):
                            continue
                    else:
                        output = (result.stdout or b'').decode('utf-8', errors='ignore') \
                            + (result.stderr or b'').decode('utf-8', errors='ignore')
                    if output:
                        import re
                        pat = config.get('version_pattern', r'(\d+\.\d+(?:\.\d+)?)')
                        m = re.search(pat, output)
                        if m:
                            status.version = m.group(1)
                        else:
                            first_line = output.strip().split('\n')[0]
                            status.version = first_line[:80]
                    status.available = True
                except Exception as e:
                    status.available = True
                    status.version = 'unknown'
                    status.error = f'版本检测失败: {e}'
                break
        except Exception as e:
            status.error = f'wsl 探测失败: {e}'

    if not status.available:
        hints = config.get('install_hint', {})
        # WSL 中使用 Linux 的安装建议
        status.install_hint = hints.get('Linux', hints.get('Windows', '请参考官方文档'))

    _WSL_PROBE_CACHE[_key] = copy.deepcopy(status)
    return status


# ============================================================================
# 便捷函数
# ============================================================================

def get_available_languages(
    languages: Optional[List[str]] = None,
    host: str = 'local',
) -> List[str]:
    """快速获取可用语言列表"""
    report = probe_environment(languages=languages, host=host)
    return report.available_languages()


def print_report(report: ProbeReport, show_install: bool = True) -> str:
    """
    生成友好的探测报告文本

    Returns:
        报告文本字符串
    """
    lines = []
    lines.append('=' * 70)
    lines.append(f'  vools.bridge 环境探测报告')
    lines.append('=' * 70)
    lines.append(f'  主机: {report.host}')
    lines.append(f'  平台: {report.platform}')
    lines.append(f'  架构: {report.arch}')
    lines.append(f'  Python: {report.python_version}')
    lines.append('=' * 70)

    # 按类别分组
    by_category: Dict[str, List[LanguageStatus]] = {}
    for st in report.languages.values():
        by_category.setdefault(st.category or '其他', []).append(st)

    available_count = 0
    total_count = len(report.languages)

    for category, sts in by_category.items():
        lines.append(f'')
        lines.append(f'【{category}】')
        for st in sorted(sts, key=lambda x: x.name):
            if st.available:
                available_count += 1
                version_info = f' v{st.version}' if st.version else ''
                path_info = f' ({st.path})' if st.path else ''
                lines.append(f'  [OK]   {st.name:12s}{version_info}{path_info}')
            else:
                lines.append(f'  [NO]   {st.name:12s} 未安装')

    lines.append('')
    lines.append('=' * 70)
    lines.append(f'  统计: {available_count}/{total_count} 种语言可用')
    lines.append('=' * 70)

    if show_install:
        missing = report.missing_languages()
        if missing:
            lines.append('')
            lines.append('【安装建议】')
            for lang in missing:
                st = report.languages[lang]
                if st.install_hint:
                    lines.append(f'  - {lang}: {st.install_hint}')

    return '\n'.join(lines)


def save_report(report: ProbeReport, filepath: str) -> None:
    """保存报告为 JSON 文件"""
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(report.to_dict(), f, ensure_ascii=False, indent=2)


# ============================================================================
# 增强功能：通配符路径展开、注册表搜索、WSL 自动发现
# ============================================================================

def expand_wildcard_paths(patterns: List[str]) -> List[str]:
    """
    展开包含通配符的路径列表

    支持 * 和 ? 通配符，例如：
    - C:\\Program Files\\Java\\jdk*\\bin
    - /usr/lib/jvm/java*/bin

    Args:
        patterns: 路径模式列表

    Returns:
        展开后的实际路径列表
    """
    import glob
    result = []
    for pat in patterns:
        if not pat:
            continue
        if '*' in pat or '?' in pat:
            matched = glob.glob(pat)
            result.extend([p for p in matched if os.path.isdir(p)])
        else:
            if os.path.isdir(pat):
                result.append(pat)
    return result


# 常见安装路径（按语言分类）
# 这些路径会在 probe_with_extra_paths 中自动搜索
COMMON_INSTALL_PATHS: Dict[str, List[str]] = {
    'c': [
        r'C:\MinGW\bin',
        r'C:\msys64\mingw64\bin',
        r'C:\Program Files\LLVM\bin',
        os.path.expanduser(r'~\.codearts-cpp\tools\mingw\bin'),
        '/usr/bin',
        '/usr/local/bin',
    ],
    'cpp': [
        r'C:\MinGW\bin',
        r'C:\msys64\mingw64\bin',
        r'C:\Program Files\LLVM\bin',
        os.path.expanduser(r'~\.codearts-cpp\tools\mingw\bin'),
        '/usr/bin',
        '/usr/local/bin',
    ],
    'rust': [
        os.path.expanduser(r'~\.cargo\bin'),
        r'C:\Program Files\Rust\.cargo\bin',
        os.path.expanduser(r'~\.rustup\toolchains\stable-x86_64-pc-windows-msvc\bin'),
        os.path.expanduser('~/.cargo/bin'),
        '/usr/local/cargo/bin',
        '/usr/bin',
    ],
    'go': [
        r'C:\Go\bin',
        r'C:\Program Files\Go\bin',
        os.path.expanduser(r'~\go\bin'),
        '/usr/local/go/bin',
        '/usr/lib/go/bin',
        os.path.expanduser('~/go/bin'),
    ],
    'nim': [
        os.environ.get('NIM_PATH', ''),
        r'C:\Program Files\Nim\bin',
        r'C:\nim\bin',
        os.path.expanduser(r'~\.choosenim\toolchains\stable\bin'),
        os.path.expanduser(r'~\.codearts-cpp\tools\mingw\bin'),
        os.path.join(os.path.dirname(os.path.dirname(__file__)), '..', '..', 'nim', 'bin'),
        os.path.expanduser('~/nim-2.2.10/bin'),
        '/opt/nim/bin',
        '/usr/local/bin',
        '/usr/bin',
    ],
    'cangjie': [
        r'C:\cangjie\bin',
        r'C:\CangJie_Sdk\bin',
        r'C:\Program Files\Huawei\cangjie\bin',
        os.path.expanduser(r'~\cangjie\bin'),
        '/opt/cangjie/bin',
        '/usr/local/bin',
        '/usr/bin',
    ],
    'java': [
        r'C:\Program Files\Java\jdk*\bin',
        r'C:\Program Files\Eclipse Adoptium\jdk*\bin',
        r'C:\Program Files\Microsoft\jdk*\bin',
        r'C:\Program Files\Zulu\zulu*\bin',
        '/usr/lib/jvm/java*/bin',
        '/usr/java/bin',
        '/usr/local/java/bin',
        '/opt/java/bin',
    ],
    'kotlin': [
        r'C:\Program Files\Kotlin\bin',
        r'C:\kotlinc\bin',
        '/usr/bin',
        '/usr/local/bin',
        '/opt/kotlin/bin',
    ],
    'scala': [
        r'C:\Program Files\scala\bin',
        r'C:\Program Files (x86)\scala\bin',
        '/usr/local/bin',
        '/usr/bin',
        '/opt/scala/bin',
    ],
    'csharp': [
        r'C:\Program Files\dotnet',
        r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319',
        r'C:\Program Files (x86)\Microsoft SDKs\Windows\v10.0A\bin\NETFX 4.8 Tools',
        '/usr/share/dotnet',
        '/usr/local/share/dotnet',
    ],
    'vbnet': [
        r'C:\Program Files\dotnet',
        r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319',
        '/usr/share/dotnet',
    ],
    'julia': [
        os.path.expanduser(r'~\AppData\Local\Programs\Julia-*\bin'),
        r'C:\Program Files\Julia-*\bin',
        os.path.expanduser(r'~\AppData\Local\Microsoft\WindowsApps'),
        '/home/julia/bin',
        '/usr/local/julia/bin',
        '/opt/julia/bin',
        os.path.expanduser('~/julia/bin'),
        '/usr/bin',
    ],
    'freebasic': [
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bridge', 'freebasic', 'compiler'),
        r'C:\FreeBASIC',
        r'C:\Program Files\FreeBASIC',
        os.path.expanduser(r'~\FreeBASIC'),
        '/usr/local/bin',
        '/usr/bin',
        '/opt/freebasic/bin',
    ],
    'r': [
        r'C:\Program Files\R\R-*\bin\x64',
        r'C:\Program Files\R\R-*\bin',
        '/usr/bin',
        '/usr/local/bin',
        '/opt/R/bin',
    ],
    'mojo': [
        os.path.expanduser(r'~\.modular\mojo\bin'),
        os.path.expanduser('~/.modular/mojo/bin'),
        '/opt/mojo/bin',
        '/usr/local/bin',
    ],
    'python': [
        r'C:\Python*\python.exe',
        os.path.expanduser(r'~\AppData\Local\Programs\Python\Python*\python.exe'),
        '/usr/bin',
        '/usr/local/bin',
    ],
    'typescript': [
        r'C:\Program Files\nodejs',
        r'C:\Program Files (x86)\nodejs',
        os.path.expanduser(r'~\AppData\Roaming\npm'),
        '/usr/bin',
        '/usr/local/bin',
    ],
    'dart': [
        r'C:\Program Files\Dart\dart-sdk\bin',
        r'C:\src\flutter\bin\cache\dart-sdk\bin',
        '/usr/bin',
        '/usr/lib/dart/bin',
    ],
    'swift': [
        r'C:\Program Files\Swift\bin',
        '/usr/bin',
        '/usr/local/bin',
        '/opt/swift/bin',
    ],
    'zig': [
        r'C:\zig',
        r'C:\Program Files\zig',
        '/usr/bin',
        '/usr/local/bin',
        '/opt/zig/bin',
    ],
    'lua': [
        r'C:\Program Files\Lua\bin',
        r'C:\LuaJIT',
        '/usr/bin',
        '/usr/local/bin',
    ],
    'perl': [
        r'C:\Strawberry\perl\bin',
        r'C:\Perl64\bin',
        '/usr/bin',
        '/usr/local/bin',
    ],
    'php': [
        r'C:\Program Files\PHP',
        r'C:\php',
        '/usr/bin',
        '/usr/local/bin',
    ],
    'ruby': [
        r'C:\Ruby*\bin',
        r'C:\Program Files\Ruby*\bin',
        '/usr/bin',
        '/usr/local/bin',
    ],
    'moonbit': [
        r'C:\Program Files\MoonBit\bin',
        os.path.expanduser(r'~\.moon\bin'),
        os.path.expanduser('~/.moon/bin'),
        '/usr/local/bin',
        '/opt/moonbit/bin',
    ],
    'powershell': [
        r'C:\Windows\System32\WindowsPowerShell\v1.0',
        r'C:\Program Files\PowerShell\7',
        '/usr/bin',
        '/usr/local/bin',
        '/opt/microsoft/powershell/7',
    ],
    'vbscript': [
        r'C:\Windows\System32',
    ],
    'shell': [
        r'C:\Program Files\Git\bin',
        r'C:\Windows\System32',
        '/usr/bin',
        '/usr/local/bin',
        '/bin',
    ],
}


def search_windows_registry() -> Dict[str, List[str]]:
    """
    从 Windows 注册表搜索编译器安装路径

    搜索常见的注册表项，包括：
    - .NET SDK
    - Java SDK
    - Rust (rustup)
    - Go
    - 等等

    Returns:
        Dict[语言名, 路径列表]
    """
    results = {}
    if not _IS_WINDOWS:
        return results

    try:
        import winreg
    except ImportError:
        return results

    def _read_reg_values(key_path, hive=winreg.HKEY_LOCAL_MACHINE):
        """读取注册表项的所有值"""
        try:
            key = winreg.OpenKey(hive, key_path, 0, winreg.KEY_READ)
            values = {}
            i = 0
            while True:
                try:
                    name, value, reg_type = winreg.EnumValue(key, i)
                    values[name] = value
                    i += 1
                except OSError:
                    break
            winreg.CloseKey(key)
            return values
        except OSError:
            return {}

    def _enum_reg_subkeys(key_path, hive=winreg.HKEY_LOCAL_MACHINE):
        """枚举注册表子项"""
        try:
            key = winreg.OpenKey(hive, key_path, 0, winreg.KEY_READ)
            subkeys = []
            i = 0
            while True:
                try:
                    subkey = winreg.EnumKey(key, i)
                    subkeys.append(subkey)
                    i += 1
                except OSError:
                    break
            winreg.CloseKey(key)
            return subkeys
        except OSError:
            return []

    # 1. .NET SDK
    for reg_path in [
        r"SOFTWARE\dotnet\Setup\InstalledVersions\x64\sdk",
        r"SOFTWARE\WOW6432Node\dotnet\Setup\InstalledVersions\x64\sdk",
    ]:
        vals = _read_reg_values(reg_path)
        if vals:
            dotnet_paths = []
            for ver in vals:
                install_path = vals[ver]
                if isinstance(install_path, str) and os.path.isdir(install_path):
                    dotnet_paths.append(install_path)
            if dotnet_paths:
                results.setdefault('csharp', []).extend(dotnet_paths)
                results.setdefault('vbnet', []).extend(dotnet_paths)
                break

    # 2. Java (从各种可能的位置)
    for java_reg_path in [
        r"SOFTWARE\JavaSoft\JDK",
        r"SOFTWARE\JavaSoft\Java Development Kit",
        r"SOFTWARE\Eclipse Adoptium\JDK",
        r"SOFTWARE\Microsoft\JDK",
    ]:
        versions = _enum_reg_subkeys(java_reg_path)
        for ver in versions:
            java_home_val = _read_reg_values(fr"{java_reg_path}\{ver}")
            java_home = java_home_val.get('JavaHome') or java_home_val.get('installPath')
            if java_home and isinstance(java_home, str):
                bin_path = os.path.join(java_home, 'bin')
                if os.path.isdir(bin_path):
                    results.setdefault('java', []).append(bin_path)

    # 3. Rust (检查 .cargo 环境变量和注册表)
    cargo_home = os.environ.get('CARGO_HOME') or os.path.expanduser(r'~/.cargo/bin')
    if os.path.isdir(cargo_home):
        results.setdefault('rust', []).append(cargo_home)

    # 4. Go
    goroot = os.environ.get('GOROOT')
    if goroot:
        go_bin = os.path.join(goroot, 'bin')
        if os.path.isdir(go_bin):
            results.setdefault('go', []).append(go_bin)

    return results


def list_wsl_distributions() -> List[str]:
    """
    列出所有可用的 WSL 发行版

    Returns:
        发行版名称列表
    """
    if not _IS_WINDOWS:
        return []

    if shutil.which('wsl') is None:
        return []

    try:
        result = _run_cmd_timeout(
            ['wsl', '--list', '--quiet'],
            timeout=10,
        )
        # WSL 输出是 UTF-16 LE 编码
        try:
            output = result.stdout.decode('utf-16-le', errors='ignore')
        except Exception:
            output = result.stdout.decode('utf-8', errors='ignore')

        distros = []
        for line in output.strip().split('\n'):
            line = line.strip().replace('\r', '')
            if line and not line.startswith('Windows'):
                distros.append(line)
        return distros
    except Exception:
        return []


def probe_all_wsl(languages: Optional[List[str]] = None) -> List[ProbeReport]:
    """
    探测所有可用 WSL 发行版中的环境

    Args:
        languages: 要探测的语言列表，None 表示全部

    Returns:
        各发行版的探测报告列表
    """
    reports = []
    # 进程级 TTL 缓存（2026-12-14）：`discover_all` / `get_discovery_report` 会
    # 反复调本函数，WSL 冷探测 ~18s，重复调用应命中缓存。
    _cache_key = tuple(sorted(languages)) if languages else None
    _cached = _ALL_WSL_REPORT_CACHE.get(_cache_key)
    if _cached is not None and time.time() - _cached[0] < _ALL_WSL_REPORT_CACHE_TTL:
        return copy.deepcopy(_cached[1])
    distros = list_wsl_distributions()
    deadline = time.time() + WSL_PROBE_BUDGET_SECONDS
    for dist in distros:
        if time.time() > deadline:
            break
        try:
            report = probe_wsl(dist=dist, languages=languages)
            reports.append(report)
        except Exception as e:
            pass
    _ALL_WSL_REPORT_CACHE[_cache_key] = (time.time(), copy.deepcopy(reports))
    return reports


def probe_with_extra_paths(
    languages: Optional[List[str]] = None,
    extra_paths: Optional[Dict[str, List[str]]] = None,
    use_common_paths: bool = True,
    include_wsl: bool = True,
) -> ProbeReport:
    """
    增强版环境探测：自动展开通配符路径 + 注册表搜索 + 常见安装路径搜索

    Args:
        languages: 要探测的语言列表
        extra_paths: 额外的搜索路径 {language: [path1, path2, ...]}
        use_common_paths: 是否使用内置的常见安装路径

    Returns:
        ProbeReport
    """
    # 收集所有额外搜索路径
    all_extra_dirs = []
    merged_paths: Dict[str, List[str]] = {}

    # 1. 内置常见安装路径
    if use_common_paths:
        for lang, paths in COMMON_INSTALL_PATHS.items():
            if languages and lang not in languages:
                continue
            merged_paths[lang] = list(paths)

    # 2. 用户提供的额外路径
    if extra_paths:
        for lang, paths in extra_paths.items():
            if lang not in merged_paths:
                merged_paths[lang] = []
            merged_paths[lang].extend(paths)

    # 3. Windows 注册表搜索
    if _IS_WINDOWS:
        reg_paths = search_windows_registry()
        for lang, paths in reg_paths.items():
            if lang not in merged_paths:
                merged_paths[lang] = []
            merged_paths[lang].extend(paths)

    # 4. 展开并合并所有路径
    if merged_paths:
        for lang, paths in merged_paths.items():
            expanded = expand_wildcard_paths(paths)
            all_extra_dirs.extend(expanded)

    # 5. 去重
    seen = set()
    unique_dirs = []
    for d in all_extra_dirs:
        if d and d not in seen:
            seen.add(d)
            unique_dirs.append(d)

    # 6. 加入环境变量
    all_extra_env = None
    if unique_dirs:
        current_path = os.environ.get('PATH', '')
        new_path = os.pathsep.join(unique_dirs) + os.pathsep + current_path
        all_extra_env = {'PATH': new_path}

    report = probe_environment(languages=languages, extra_env=all_extra_env)

    # 7. Windows 上本地未探测到的语言回退到 WSL
    #    include_wsl=False 时**必须**跳过：否则 discover_local 仍要付 ~30s 的
    #    WSL 探测代价（语义 bug，2026-12-14 修）。
    if _IS_WINDOWS and include_wsl:
        missing = [lang for lang, st in report.languages.items()
                   if not st.available and (languages is None or lang in languages)]
        if missing:
            try:
                wsl_reports = probe_all_wsl(languages=missing)
                for wsl_report in wsl_reports:
                    for lang, wsl_st in wsl_report.languages.items():
                        if wsl_st.available and lang in report.languages:
                            local_st = report.languages[lang]
                            if not local_st.available:
                                local_st.available = True
                                local_st.version = wsl_st.version or local_st.version
                                local_st.path = wsl_st.path or local_st.path
                                local_st.command = wsl_st.command or local_st.command
                                local_st.error = wsl_st.error or local_st.error
            except Exception:
                pass

    return report


# ============================================================================
# 模块导出
# ============================================================================

def get_probe_result_path() -> str:
    """探针结果 JSON 路径（默认用户侧 ~/.vools/bridge_config.json）。"""
    try:
        from . import configs as _configs
        return _configs.get_user_config_path()
    except Exception:
        return os.path.join(os.path.expanduser('~'), '.vools', 'bridge_config.json')


def save_probe_result(report: 'ProbeReport', path: Optional[str] = None) -> str:
    """
    把探测报告写入用户侧 JSON（不进仓库、不发布）。

    除写入完整报告外，还会把各语言的 discovered 路径同步进
    vools.bridge.configs，使后续 bridge 编译直接使用发现结果。

    Args:
        report: ProbeReport。
        path: 目标 JSON 路径；默认 ~/.vools/bridge_config.json。

    Returns:
        写入的文件路径。
    """
    if path is None:
        path = get_probe_result_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)

    try:
        from . import configs as _configs
    except Exception:
        _configs = None

    data = {
        '_comment': 'vools 探针探测结果（本机生成，请勿提交/发布）。',
        'platform': report.platform,
        'arch': report.arch,
        'python_version': report.python_version,
        'host': report.host,
        'languages': {k: v.to_dict() for k, v in report.languages.items()},
    }

    if _configs is not None:
        for lang, st in report.languages.items():
            if st.available and st.path:
                _configs.set_discovered(lang, st.path, st.version or '')
        # 合并 configs 运行时状态，避免覆盖 overrides / project_roots / discovered
        data['overrides'] = _configs.all_overrides()
        data['project_roots'] = _configs.all_project_roots()
        data['discovered'] = _configs.all_discovered()
        _configs.save_user_config(path)

    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def load_probe_result(path: Optional[str] = None) -> int:
    """
    从用户侧 JSON 回读探针结果到 configs 运行时。

    Args:
        path: 目标 JSON 路径；默认 ~/.vools/bridge_config.json。

    Returns:
        加载的键数量。
    """
    try:
        from . import configs as _configs
    except Exception:
        return 0
    return _configs.load_user_config(path)


__all__ = [
    'LANGUAGE_PROBES',
    'BRIDGE_SUPPORTED',
    'COMMON_INSTALL_PATHS',
    'LanguageStatus',
    'ProbeReport',
    'probe_environment',
    'probe_wsl',
    'get_available_languages',
    'print_report',
    'save_report',
    # 增强功能
    'expand_wildcard_paths',
    'search_windows_registry',
    'list_wsl_distributions',
    'probe_all_wsl',
    'probe_with_extra_paths',
    'save_probe_result',
    'load_probe_result',
    'get_probe_result_path',
]
