"""交互模式测试驱动（由 selftest 第 16 节调用）。

用假的 tty 包住 asrock_profile 的 stdin/stdout，让交互模式以为有人在操作。
路径从环境变量 IA_HOME 取，避免把绝对路径写死在这个文件里。

环境变量：
    IA_HOME         asrock_profile.py 所在目录
    IA_SCRIPT       用 | 分隔的输入脚本，例如 "1|3|5|0"
    IA_FORCE_COLOR  置 1 则强制走「真终端着色」分支（模拟双击时 stdout.isatty() 为真）
"""
import io
import os
import sys

sys.path.insert(0, os.environ["IA_HOME"])
import asrock_profile as M

ARGV = list(sys.argv[1:])
sys.argv = ["asrock_profile"] + ARGV
SCRIPT = os.environ["IA_SCRIPT"].split("|")


class FakeTTY(io.StringIO):
    """看起来像 tty 的 stdin：isatty() 为真，按脚本逐行吐，脚本用尽则返回 EOF。"""

    def __init__(self):
        self.lines = list(SCRIPT)
        super().__init__()

    def isatty(self):
        return True

    def fileno(self):
        raise OSError("fake tty has no fileno")

    def readline(self, *a):
        return (self.lines.pop(0) + "\n") if self.lines else ""

    def read(self, *a):
        return self.readline()


# 模拟"真终端"：stdout.isatty() 为真 ⇒ 若工具还有着色逻辑，这一支会吐 ANSI。
# ⚠ 关键：_TTY 这类开关是在 **import 时**求值的，所以必须在这里**显式再置一次**，
#   否则这个分支永远测不到 —— 这正是历史上那个"控制台里满屏 □[36m"漏网的原因
#   （所有测试都跑在管道下，isatty() 恒为 False）。
#   工具已去掉着色后，set_color 不存在，这里自然变成空操作（hasattr 兼容）。
if os.environ.get("IA_FORCE_COLOR") and hasattr(M, "set_color"):
    M.set_color(True)

fake = FakeTTY()
M._interactive = lambda: True
M.sys.stdin = fake
M.sys.stdout = fake
try:
    rc = M.main(ARGV)
finally:
    M.sys.stdout = sys.__stdout__
    sys.__stdout__.write(fake.getvalue())
    sys.__stdout__.write("\n[exit=%s]\n" % rc)
