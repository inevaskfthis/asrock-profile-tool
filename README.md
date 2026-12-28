# asrock-profile-tool

修改 ASRock BIOS 导出到 U 盘的用户配置档案，改档案里内嵌的 `Setup` 变量字节。
用来开启菜单里没有、但固件仍会读取的隐藏设置，例如在 X370 Killer SLI 上开启 CPU 防掉压（Load-Line Calibration，`Setup+0x190`）。

不刷 BIOS，不用编程器，不改 IFR，不碰签名区。
菜单里不会多出选项；改的是值，不是界面。

原理推导与实验记录见 [HOW-IT-WORKS.md](HOW-IT-WORKS.md)。
**中文** ｜ [English](#english-documentation)

---

# 中文

## 使用前要知道的事

- **实测有效范围**：ASRock X370 Killer SLI 10.50。把 `Setup+0x190` 改为 `03` 并载入档案后，CPU LLC Level 3 重启后依然有效。
- **载入档案会覆盖整套 BIOS 设置**，不只覆盖你改的那一项。正确顺序：先在 BIOS 里调好其它设置，导出一份档案，再拿这份档案来改。
- **回滚方便**：本工具只改 U 盘文件，不写闪存芯片。在 BIOS 里载入改动前的原始档案即可恢复；如果参数太激进导致不开机，清 CMOS（断电扣电池或用跳线）就能回默认。不会把 BIOS 刷成砖。
- **电压风险是真的**：不会变砖不等于乱改电压安全。`--vcore-fixed` 最高能写到 IFR 上限 2500 mV（超过 1550 mV 只警告不拦），`--byte` 也能写任意偏移。错误电压可能不开机，极端情况下伤硬件。

运行期直接写变量在 Killer 10.50 上走不通：UEFI Shell 下 `setvar`、`dmpstore -l` 一律返回 `Security Violation`（SMM 全局写锁），刷改过的 ROM 会被 Secure Flash 拦下。BIOS 自带的 U 盘档案载入由固件自己写 NVRAM，绕开了这两个入口。

## 依赖

Python 3.8+，只用标准库，无 GUI 依赖。Windows / Linux / macOS 都能跑 `python asrock_profile.py`；Windows 也可以直接用打包好的 `asrock_profile.exe`（仓库 `dist/` 或自行打包）。

## 快速开始

### 双击 exe 或拖入档案

| 运行方式 | 行为 |
|---|---|
| 双击 exe（真实控制台窗口） | 自动扫描档案，选一个编号进菜单改值 |
| 把档案文件拖到 exe 上 | 直接打开这个档案进菜单 |
| 在脚本或管道里无参数调用（非 TTY） | 只打印用法速查并退出，不会挂住脚本 |
| 带子命令（如 `asrock_profile.exe info x`） | 执行命令行模式 |

自动扫描的位置：用户家目录、`H:\`、`E:\`、`D:\`、`F:\` 和当前目录（只查一层子目录，不全盘扫）。

菜单界面：

```text
── 操作 ──
  1) CPU Load-Line Calibration（防掉压，0=Auto 1..5=Level）
  2) VDDCR_SOC Load-Line Calibration（0=Auto 1..5=Level）
  3) 改任意字节（偏移 + 新值）
  4) 取消所有待写入的改动
  5) 写出到新文件（不覆盖原档案）
  6) 覆盖原档案（危险）
  0) 退出
```

选 `1` 或 `2` 输入档位后，改动先进入"待写入"列表；再选 `5` 写出到新文件，程序会打印字节级 diff 和自检结果，并自动切到新文件，方便接着做下一档。

### 命令行

```bash
# 查看档案信息、当前字段值和板型自检
asrock_profile info pbo2-test

# 设 CPU LLC 为 Level 3（0=Auto，1..5=Level 1..5；数字越小防掉压越强）
# 默认输出到 pbo2-test.mod，不动原文件
asrock_profile set pbo2-test --llc 3

# 同时改 SOC LLC 和某个原始字节（--byte 可写多次）
asrock_profile set pbo2-test --soc-llc 5 --byte 0x1B1=1

# 电压调节（会自动把对应的模式字节切到 Offset 或 Fixed）
asrock_profile set pbo2-test --vcore-offset 25 -o voff25      # Vcore +25 mV
asrock_profile set pbo2-test --vcore-offset -50 -o vneg50     # Vcore -50 mV
asrock_profile set pbo2-test --vcore-fixed 1.35V -o vfix      # 固定 1.35 V，写 1350 也行
asrock_profile set pbo2-test --soc-offset 60                  # SOC +60 mV
asrock_profile set pbo2-test --vcore-mode auto                # 只切回 Auto 模式，不改数值

# 只预览改动，不写文件
asrock_profile set pbo2-test --llc 3 --dry-run

# 读取单个字段
asrock_profile get pbo2-test cpu-llc

# 导出 / 回写整块 Setup 数据（大小必须与档案内一致）
asrock_profile dump pbo2-test setup.bin
asrock_profile inject pbo2-test setup.bin -o newprofile

# 列出工具已收录的板型和 BIOS 版本
asrock_profile boards
```

常用参数：

- `-o FILE`：指定输出文件名（默认 `<输入>.mod`）。`--inplace` 直接覆盖原档案。
- `--dry-run`：`set` 和 `inject` 可用，只打印改动不写盘。
- `info` 加 `--dump-setup OUT`：顺带导出档案里的原始 Setup 数据。
- `--setup-offset N` / `--setup-size N`：手工指定 Setup 数据起点的文件偏移和字节大小（`info`/`get`/`set`/`dump`/`inject` 都支持）。自动探测失败时才需要给。

## 字段表与别名

下表偏移相对于 `Setup` 变量起点。默认档案里 Setup 起点在文件 `0x59`，所以 `Setup+0x190` 对应文件偏移 `0x1E9`（工具会自动探测起点，不写死 `0x59`）。

| VarOffset | 字节数 | 字段 |
|---|---|---|
| `0x18B` | 1 | CPU Vcore 模式（0=Auto，1=Offset，2=Fixed） |
| `0x18C` | 4 | CPU Vcore 固定电压（0.01 mV 为单位） |
| `0x190` | 1 | **CPU LLC**（0=Auto，1..5 为 Level 1..5；Killer 菜单隐藏） |
| `0x191` | 1 | VDDCR_SOC LLC（0..5，菜单可见性受门控，见下文） |
| `0x194` | 2 | CPU Vcore 偏移电压（有符号，0.01 mV 为单位） |
| `0x196` | 1 | VDDCR_SOC 模式（同 `0x18B`） |
| `0x197` | 4 | VDDCR_SOC 固定电压（0.01 mV 为单位） |
| `0x19B` | 2 | VDDCR_SOC 偏移电压（无符号，只支持正值） |
| `0x1A4` | 2 | VDDP (mV) |
| `0x1A6` | 2 | VTT_DDR (mV) |
| `0x1A8` | 2 | DRAM Voltage (mV) |
| `0x1AA` | 2 | 1.05V_PROM (mV) |
| `0x1AC` | 2 | CPU VDD 1.8 (mV) |
| `0x1AE` | 2 | 2.50V_PROM (mV) |
| `0x1B0` | 1 | VPPM（原始值） |
| `0x1B1` | 1 | VDDCR SOC Voltage（Killer 枚举，11 档） |
| `0x1B2` | 1 | Vcore Offset Voltage（Killer 枚举，9 档） |
| `0x233` | 1 | CPU Frequency and Voltage(VID) Change |
| `0x262` | 1 | SoC/Uncore OC Mode |

`get` 和 `--byte` 可以写字段别名，也可以直接写十六进制偏移（如 `0x190`）。别名与偏移对照：

```text
cpu-llc / cpullc / cpu-loadline  = 0x190
soc-llc / socllc / vddcr-soc-llc = 0x191
vcore-offset   = 0x194   数值偏移（不是枚举）
vcore-fixed    = 0x18C
vcore-mode     = 0x18B
soc-offset     = 0x19B
soc-fixed      = 0x197
soc-mode       = 0x196
vcore-offset-enum / vcore-offset-preset = 0x1B2
vddcr-soc-voltage / soc-voltage-preset  = 0x1B1
vddp = 0x1A4   vtt-ddr = 0x1A6   dram-voltage = 0x1A8
vpmm = 0x1B0   （代码里别名拼写就是 vpmm，对应 VPPM 字段）
soc-uncore-oc-mode = 0x262
```

## 电压：两套字段和 Killer 菜单门控

`Setup` 里有两套电压字段。Killer 的 IFR 只放出了枚举那套的一部分，数值那套基本没给菜单入口。

| | 数值字段组 | Killer 枚举组 |
|---|---|---|
| Vcore | `0x18B` 模式 + `0x18C` 固定 + `0x194` 偏移 | `0x1B2`（9 档） |
| SOC | `0x196` 模式 + `0x197` 固定 + `0x19B` 偏移 | `0x1B1`（11 档） |
| 枚举档位值 | — | 见下面列表 |

枚举预设值：

- `0x1B2`（Vcore）：`0`=Auto、`1`=+65、`2`=+130、`3`=+200、`4`=+250、`5`=+325、`6`=+400、`7`=−50、`8`=−100 mV。
- `0x1B1`（SOC）：`0`=Auto、`1`=+60、`2`=+120、`3`=+180、`4`=+240、`5`=+300、`6`=+360、`7`=+420、`8`=−35、`9`=−70、`10`=−105 mV。
- 数值字段单位是 `0.01 mV`（1 LSB）。以 `0x194` 为例，IFR 定义 `Min -10000`、`Max 30000`、`Step 625`，即 `-100 … +300 mV`、步进 6.25 mV。工具接受能换算成整数 LSB 的输入（如 `25`、`25.5`），不强制按 6.25 mV 对齐；硬件实际量化步进以 IFR 为准。

Killer 10.50 IFR 引用情况（已对 Killer 10.50 IFR 文本逐项核对）：

- `0x18B`（QId `0x25A`）和 `0x196`（QId `0x259`）各有一条空 Prompt 的隐藏 Numeric 声明（Min 0、Max 0xFF），用户界面正常看不到。
- `0x18C`、`0x194`、`0x197`、`0x19B` 在 Killer IFR 里 0 次引用；在 K4 上有菜单声明。
- `0x1B1`、`0x1B2` 和 SOC LLC（`0x191`）都在表单 `Form 0x29EC`（`External Voltage Settings and Load-Line Calibration`）里，从 `OC Tweaker` 经 `Ref` QId `0xF6` 进入。它们的可见性由两个门控字节决定：

| 门控条件（在外层 `SuppressIf QId 0x255 == 1` 不成立时） | 显示结果 |
|---|---|
| `QId 0x254 == 0` | 显示 `0x1B2`（Vcore 枚举）和 `0x1B1`（SOC 枚举），隐藏 `0x191` |
| `QId 0x254 == 1` | 显示 `0x191`（SOC LLC），隐藏 `0x1B1` 和 `0x1B2` |
| `QId 0x254` 是其它值（字段 8 位） | 两组全部显示 |
| `QId 0x255 == 1` | 以上三项全部隐藏 |

这三项外面还各有一层 `GrayOutIf (QId 0x204 == 1)`，为 1 时变灰不可编辑。

注意：`QId 0x254` 和 `0x255` 不在 `Setup` 变量（VarStoreId `0x1`）里。它们属于 VarStoreId `0x2E`（名字也叫 `DRAM`，GUID 与 Setup 相同，声明大小 `0x59`），偏移分别是 `+0x56` 和 `+0x57`。所以改档案里的 `Setup` 字节改不到这两个门控。SPI 的 NVAR 里找不到持久化的 `DRAM` 变量，它的运行时来源还没完全查清。实测这台机器页面上共 7 项且 SOC 防掉压可改，对应的是 `0x254 == 1` 的分支——所以 `0x191` 并不是所有配置下都无条件显示。

### 电压写入规则与后端证据

写入规则：

- `--vcore-offset` 和 `--vcore-fixed` 不能同时给（共用 `0x18B`），SOC 的两个同理。同时给会报错。
- 给了电压数值就不要再配 `--vcore-mode` / `--soc-mode`，模式会自动切（Offset → 1，Fixed → 2）。
- 取值范围按 IFR 卡死，越界报错：Vcore 偏移 `-100…+300 mV`，SOC 偏移 `0…+300 mV`，固定电压 `0…2500 mV`。
- 超过实用上限只打 `[电压警告]`，不会拦写：Vcore 固定值 > `1550 mV`，SOC 固定值 > `1300 mV`。

后端消费证据（静态证据和上机实测分开看）：

- `0x190`（CPU LLC）：上机实测改值有效并跨重启保持。后端侧也有静态佐证——AOD 链模块 `AodSetupDxe` 引用 PCD `PcdVfrOneof_AodLLCKCtrl`，且 Killer 与 K4 的 `AodSetupDxe`、`AodSmm*`、`AodDxe` 逐字节相同。
- 其它电压字段：静态指令对比能看到它们在代码里被读取。比如 `CbsBasePeiZP` 中这 7 个偏移的 load 指令在 Killer 与 K4 上 7/7 字节完全相同、文件偏移一致；`DramTweakerDxe` 两版 SHA256 相同且含 `0x18B/0x194/0x196/0x197/0x19B` 访问。但字节模式扫描只是弱证据（可能有巧合，也漏掉 PCD/SMM 间接访问），不能证明电压真的加到了 VRM 输出上。
- 所以 `0x18C/0x194/0x19B/0x197` 和枚举档位改完是否真改变输出电压，需要用 SVI2 读数（HWiNFO 的 SVI2 TFN）或万用表实测确认。

## 检测当前 CPU LLC（`detect`）

Killer 菜单里看不到 CPU LLC 当前档位，只能把 SPI 读出来分析。

```bash
# 先读整片 SPI（Windows，管理员权限，在 AFUWINx64.EXE 所在目录执行）
AFUWINX64.EXE E:\spi\r5.bin /O

# 单张镜像分析（推断）
asrock_profile detect r5.bin

# 带上一次读的镜像做对照（更可靠，前提见下）
asrock_profile detect r5.bin --baseline r4.bin

# 顺便核对当前值是否等于某份档案里写的值
asrock_profile detect r5.bin --expect cpullc-L3
```

`detect` 不挑平台，Linux 下 flashrom 读出的镜像也能分析。输入文件小于 1 MB 时按配置档案处理，只显示档案里写明的值，并提示这不是主板当前生效值。

### 判定逻辑简版

镜像里有上百个 `Setup` 历史副本，值并不一样。实测 r5 里 `+0x190` 有 168 个副本是 `00`、9 个是 `03`，真正生效的是 `03`，所以不能取多数值。全片文件偏移最大的副本也不可靠：本例最大偏移的 `0x0620B7` 是几周前 flashrom 探针留下的孤立旧副本，不在当前活跃链里。

工具的做法：

1. 用 Setup 前 16 字节特征串找出全部候选副本，再剔除与典型副本差异过大的巧合命中。
2. 按 NVAR 头里 `NVAR+6` 处的 u24 距离指针把副本串成单向链，`next_ptr == 0xFFFFFF` 的记录是链尾。链尾就是这条链最新写入的状态。
3. 单张镜像时，优先选链尾内容没出现在其它链里的那条；并列则比链内不同取值的种类数，再比链长。这只是启发式推断。

`--baseline` 取两次镜像副本偏移集合的差集 `new = set(当前) - set(基线)`，用 `new` 里偏移最大的一条作为最新写入。前提是两次读取之间没有发生 NVRAM compaction（压缩清理旧记录会让旧偏移消失或搬家）。

- 工具会打印"新增 N 处、消失 M 处"。如果消失数明显不为 0，说明布局动过，结论要人工复核。
- 如果没有任何新增偏移，代码会自动退回单镜像推断。
- 想 100% 放心，就用 `--baseline` 的结果再对照 BIOS 里能看到的关联现象，或分两次短间隔读盘验证。

已知显示小瑕疵（不影响解析，但看报告时留意）：

- 单镜像报告的"判定依据"那行目前是固定模板文字，即使表格里"尾是否在别处出现"列是"是"，它也可能写着"链尾在其它链找不到"。复核以表格数据为准。
- 部分提示行会把 Markdown 星号原样打印出来（如 `**推断**`）。
- 表格里的"低区 [11] / 高区 [10]"是按偏移 `0x057000` 划分的标签，不是解析出来的 bank 编号。

NVAR 字节布局、链指针计算和 179/177 统计口径的详细说明见 HOW-IT-WORKS.md 第四节。

## 板型检查与警告

偏移表只针对 `A1818` 板型 ID、BIOS `10.50` 验证过（代码 `KNOWN_BOARDS` 只有 `"A1818"`，对应 Killer SLI / Gaming K4 档案头，`KNOWN_VERSIONS` 只有 `" 10.50"`，注意前导空格）。

| 情况 | 程序反应 |
|---|---|
| 板型 ID 未收录 | 打 `[版型警告]`，说明偏移可能不匹配（代码标签字面就是"版型"二字） |
| 板型对但 BIOS 版本未收录 | 打 `[版型警告]` |
| 文件头 32 字节为空或不可打印 | 报 `[错误]`，拒绝按档案解析 |
| `DRAM Voltage (+0x1A8)` 读出 0 mV | 打 `[版型警告]`，提示 Setup 起点可能找错 |
| DRAM 在 800–2000 mV 内，但 `\|2×VTT − DRAM\| > 60 mV` | 打 `[版型警告]`，提示偏移表不匹配 |

警告只提示、不强制拦写，看到 `[版型警告]` 请停手核对。手工核对看两行就够：`DRAM Voltage` 是否像正常内存电压（一般 1200–1500 mV），`VTT_DDR` 是否约为它的一半（如 1300 / 650 mV）。

其它板型想用：先用只读的 `info` / `get` 检查这些值是否合理，确认字段偏移一致后再改。欢迎把 `info` 输出和该版本 Setup 模块 IFR 片段贴到 issue。

## 档案文件格式

实测于 X370 Killer SLI 10.50，文件固定 61,525 字节：

| 文件偏移 | 内容 |
|---|---|
| `0x00` | 板型 ID，ASCII 32 字节（`"A1818"`） |
| `0x20` | BIOS 版本，ASCII 32 字节（`" 10.50"`） |
| `0x38` | `02 00` |
| `0x3A` | u32 档案体长度（`0xD62` = 3426） |
| `0x55` | u32 Setup 长度前缀（`0x280` = 640） |
| `0x59`–`0x2D8` | 640 字节 Setup 变量副本 |
| `0x2D9`–`0xDB3` | 其它变量数据 |
| 之后 | 全零填充到文件末尾 |

格式没有 CRC 或校验和，但 `0x00`/`0x20` 的板型和版本字段不要动，BIOS 载入时会核对。

Setup 起点自动探测靠两条约束：长度前缀前有 3 个 `0x00` 填充字节；满足条件的候选取偏移最小的（Setup 是档案体里第一个长度前缀数据块）。仅靠"u32 数值合理"会找出十几个落在 Setup 数据内部的假候选。

`--setup-offset` 和 `--setup-size` 的用法：

- `--setup-offset` 指 Setup 数据起点（本例 `0x59`）。如果传的是长度前缀位置（如 `0x55`），工具识别后会自动加 4 并打印说明；对不上长度前缀时打 `[参数警告]`。
- `--setup-size` 显式指定字节大小，会覆盖自动探测的尺寸。

## 语言与界面编码

- `--lang en` 或 `--lang zh`：指定输出语言，写在子命令前后都可以。也可以设环境变量 `ASR_LANG=en` / `zh`。
- 默认自动判断：先看 `$ASR_LANG`，再看终端编码能否显示中文，最后看系统 locale。中文 Windows（cp936）默认中文；英文控制台（cp1252 等）或 `PYTHONIOENCODING=ascii` 自动切英文，并打一行纯英文提示告诉你怎么开 UTF-8。
- Windows 下故意忽略 `LC_ALL` / `LANG`，避免 Git Bash 默认的 `en_US.UTF-8` 误导判断；POSIX 下会参考它们。
- Windows GBK 控制台里，`⚠ ✔ ✘ ⇒ ↔` 会自动替换成 `[!] [OK] [X] => <->`，中文照常显示，不会因为 `UnicodeEncodeError` 崩溃。
- 译文以中文原文为 key 查表，漏译只会显示中文，不会报错。文件权限、占用等 `OSError` 会显示为干净的单行错误，不抛 traceback。

## 打包与测试

```bash
pip install pyinstaller
python build.py
```

也可以手动 `pyinstaller --onefile --name asrock_profile --console asrock_profile.py`，产物在 `dist/`。`build.py` 会先删掉 `build/` 和 `dist/` 再打包，完成后运行产物的 `--version` 核对源码版本号，防止旧文件被占用没删干净。打包前请先关掉正在运行的 exe。

用 `--console` 是因为命令行模式和交互菜单都要输出到 stdout。确实不想要黑框可以改用 `--noconsole`，代码对 `sys.stdout` 为空做了保护不会崩，但代价是命令行模式完全没输出。

运行测试：

```bash
python selftest.py
```

没有真实档案时测试会自动合成一份合法档案。测试覆盖 CLI、交互菜单、板型与电压警告、`detect`、中英翻译完整性和 GBK 编码回归。Linux / macOS 上逻辑层一样可用，但没在真机控制台逐一测过编码和交互边界。

## 目录结构

```text
asrock_profile.py    主程序（命令行 + 交互式控制台菜单）
selftest.py          测试脚本
_ia_driver.py        交互菜单测试用的假 TTY 驱动
build.py             PyInstaller 打包与版本自检
HOW-IT-WORKS.md      原理、Secure Flash 边界与 Killer/K4 对比
analysis/            逆向用的分析脚本（需自备 BIOS 镜像和解包目录）
dist/                预编译 Windows exe
LICENSE              MIT
```

## 贡献与许可证

补充其它板型的字段偏移表欢迎提 PR 或 issue。提 issue 请附 `asrock_profile info <你的档案>` 的输出，以及对应 BIOS 版本 Setup 模块的 IFR 片段。

MIT © inevaskfthis —— 见 [LICENSE](LICENSE)。

---

# English documentation

[How it works (technical background)](HOW-IT-WORKS.md)

Edits bytes inside the `Setup` variable embedded in ASRock BIOS USB user-profile files. Use it to change settings that are hidden from the BIOS menu but still read by firmware — such as CPU Load-Line Calibration (`Setup+0x190`) on X370 Killer SLI.

It does not flash BIOS, modify IFR, or add menu entries. It changes values only.

## Important notes before use

- **Verified platform**: ASRock X370 Killer SLI 10.50. Setting `Setup+0x190 = 03` and loading the profile kept CPU LLC at Level 3 after a reboot.
- **Loading a profile replaces all your settings**, not just the edited byte. Configure everything else in BIOS first, export a profile, then edit that file.
- **Rollback is simple**: nothing in the flash chip is written by this tool. Load your original exported profile in BIOS to revert, or Clear CMOS if a bad setting prevents booting.
- **Voltage risk is real**: fixed Vcore can be written up to the IFR maximum of 2500 mV (warns above 1550 mV without blocking), and `--byte` can write arbitrary offsets. Wrong voltages can cause no-boot or, in extreme cases, hardware damage.

Direct runtime `SetVariable` writes fail on Killer 10.50 (`Security Violation` from the SMM variable lock), and AFU/Instant Flash reject modified ROMs via Secure Flash. The BIOS's own USB profile loader writes NVRAM internally and bypasses both restrictions.

## Requirements

Python 3.8+, standard library only, no GUI dependencies. Run `python asrock_profile.py` on Windows/Linux/macOS, or use a packaged `asrock_profile.exe` on Windows (`dist/` or build your own).

## Quick start

### Double-click or drag-and-drop

| How you run it | Behavior |
|---|---|
| Double-click exe in a real console | Scans for profiles, pick a number to enter the menu |
| Drag a profile file onto exe | Opens that profile directly in the menu |
| No args in a pipe / script (non-TTY) | Prints a short cheat-sheet and exits; never hangs automation |
| Subcommand (e.g. `asrock_profile.exe info x`) | Runs the CLI subcommand |

Scan locations: home directory, `H:\`, `E:\`, `D:\`, `F:\`, and the current directory (root plus one subdirectory level only).

Menu items 1/2 queue a change in a pending list; item `5` writes to a new file, prints a byte-level diff and self-check results, then switches to the new file. Item `6` overwrites the source, `0` exits (asks for confirmation if pending changes exist).

### CLI

```bash
asrock_profile info pbo2-test
asrock_profile info pbo2-test --dump-setup setup.bin

asrock_profile set pbo2-test --llc 3                    # CPU LLC Level 3 (0=Auto, 1..5); writes pbo2-test.mod
asrock_profile set pbo2-test --soc-llc 5 --byte 0x1B1=1

# Numeric voltages (mode byte switched automatically)
asrock_profile set pbo2-test --vcore-offset 25 -o voff25
asrock_profile set pbo2-test --vcore-fixed 1.35V        # also accepts plain mV, e.g. 1350
asrock_profile set pbo2-test --soc-offset 60
asrock_profile set pbo2-test --vcore-mode auto          # change mode only, values untouched

asrock_profile set pbo2-test --llc 3 --dry-run          # preview only
asrock_profile get pbo2-test cpu-llc
asrock_profile dump pbo2-test setup.bin
asrock_profile inject pbo2-test setup.bin -o newprofile
asrock_profile boards                                   # list known board IDs and BIOS versions
```

Common flags:

- `-o FILE` sets output path (default `<input>.mod`); `--inplace` overwrites the source.
- `--dry-run` (`set`, `inject`) previews without writing.
- `--setup-offset N` and `--setup-size N` override auto-detected Setup start and size (supported on `info`, `get`, `set`, `dump`, `inject`).

## Fields and aliases

Offsets are relative to the Setup variable start (by default file `0x59`, auto-detected by the tool):

| VarOffset | Bytes | Field |
|---|---|---|
| `0x18B` | 1 | CPU Vcore mode (0=Auto, 1=Offset, 2=Fixed) |
| `0x18C` | 4 | CPU Vcore fixed voltage (0.01 mV units) |
| `0x190` | 1 | **CPU LLC** (0=Auto, 1..5; hidden in Killer menu) |
| `0x191` | 1 | VDDCR_SOC LLC (0..5; menu visibility is gated, see below) |
| `0x194` | 2 | CPU Vcore offset voltage (signed i16, 0.01 mV units) |
| `0x196` | 1 | VDDCR_SOC mode (same as `0x18B`) |
| `0x197` | 4 | VDDCR_SOC fixed voltage (0.01 mV units) |
| `0x19B` | 2 | VDDCR_SOC offset voltage (unsigned, positive only) |
| `0x1A4` | 2 | VDDP (mV) |
| `0x1A6` | 2 | VTT_DDR (mV) |
| `0x1A8` | 2 | DRAM Voltage (mV) |
| `0x1AA` | 2 | 1.05V_PROM (mV) |
| `0x1AC` | 2 | CPU VDD 1.8 (mV) |
| `0x1AE` | 2 | 2.50V_PROM (mV) |
| `0x1B0` | 1 | VPPM (raw) |
| `0x1B1` | 1 | VDDCR SOC Voltage (Killer enum, 11 presets) |
| `0x1B2` | 1 | Vcore Offset Voltage (Killer enum, 9 presets) |
| `0x233` | 1 | CPU Frequency and Voltage(VID) Change |
| `0x262` | 1 | SoC/Uncore OC Mode |

`get` and `--byte` accept hex offsets or these aliases:

```text
cpu-llc / cpullc / cpu-loadline  = 0x190
soc-llc / socllc / vddcr-soc-llc = 0x191
vcore-offset = 0x194 (numeric mV, not enum)   vcore-fixed = 0x18C   vcore-mode = 0x18B
soc-offset   = 0x19B                          soc-fixed   = 0x197   soc-mode   = 0x196
vcore-offset-enum / vcore-offset-preset = 0x1B2
vddcr-soc-voltage / soc-voltage-preset  = 0x1B1
vddp = 0x1A4   vtt-ddr = 0x1A6   dram-voltage = 0x1A8
vpmm = 0x1B0   (alias key is literally spelled "vpmm" in code for the VPPM field)
soc-uncore-oc-mode = 0x262
```

## Voltage sets and Killer menu gating

Numeric set vs Killer enum set:

- Vcore: numeric `0x18B` + `0x18C` + `0x194`, enum `0x1B2`.
- SOC: numeric `0x196` + `0x197` + `0x19B`, enum `0x1B1`.

Enum presets:

- `0x1B2` (Vcore): `0`=Auto, `1`=+65, `2`=+130, `3`=+200, `4`=+250, `5`=+325, `6`=+400, `7`=−50, `8`=−100 mV.
- `0x1B1` (SOC): `0`=Auto, `1`=+60, `2`=+120, `3`=+180, `4`=+240, `5`=+300, `6`=+360, `7`=+420, `8`=−35, `9`=−70, `10`=−105 mV.
- Numeric unit is 0.01 mV per LSB. IFR for `0x194` defines `Min -10000`, `Max 30000`, `Step 625` (`-100 … +300 mV` in 6.25 mV steps). The tool requires inputs to resolve to an integer number of 0.01 mV LSBs (does not force 6.25 mV alignment); hardware quantization follows the IFR step.

Killer 10.50 IFR references:

- `0x18B` (QId `0x25A`) and `0x196` (QId `0x259`) each have a prompt-less hidden Numeric declaration (min 0, max 0xFF).
- `0x18C`, `0x194`, `0x197`, `0x19B` have zero IFR references on Killer (they have menu entries on K4).
- `0x1B1`, `0x1B2`, and `0x191` sit in Form `0x29EC` (`External Voltage Settings and Load-Line Calibration`), reached from `OC Tweaker` via `Ref` QId `0xF6`:

| Gate (when outer `SuppressIf QId 0x255 == 1` is false) | Shown |
|---|---|
| `QId 0x254 == 0` | `0x1B2` and `0x1B1` enums; `0x191` hidden |
| `QId 0x254 == 1` | `0x191` (SOC LLC); `0x1B1` and `0x1B2` hidden |
| `QId 0x254` any other value (8-bit field) | Both groups shown |
| `QId 0x255 == 1` | All three hidden |

Each of the three also has `GrayOutIf (QId 0x204 == 1)` (greyed out, still visible).

`QId 0x254` and `0x255` are not in `Setup` (`VarStoreId 0x1`). They live in `VarStoreId 0x2E` named `DRAM` (same GUID as Setup, declared size `0x59`) at `+0x56` and `+0x57`, so editing `Setup` profile bytes cannot change them. No persisted `DRAM` variable exists in SPI NVAR and its runtime origin is not fully resolved. On the test machine the page showed 7 items including SOC LLC, matching `0x254 == 1` — so `0x191` is not unconditionally visible.

### Voltage rules and backend evidence

Rules:

- `--vcore-offset` and `--vcore-fixed` are mutually exclusive (both set `0x18B`), same for the SOC pair. Combining them errors out.
- Do not combine a voltage value with `--vcore-mode` / `--soc-mode`; mode is implied (offset → 1, fixed → 2).
- Hard ranges: Vcore offset `-100…+300 mV`, SOC offset `0…+300 mV`, fixed `0…2500 mV`. Out-of-range values error out.
- Above practical limits the tool only warns (`[电压警告]`) and still writes: Vcore fixed > `1550 mV`, SOC fixed > `1300 mV`.

Backend consumption evidence:

- `0x190` (CPU LLC): verified on hardware and persists across reboot. Static chain also exists: `PcdVfrOneof_AodLLCKCtrl` is referenced in `AodSetupDxe`, and `AodSetupDxe` / `AodSmm*` / `AodDxe` are byte-identical between Killer and K4.
- Other voltage fields: static instruction matches exist — `CbsBasePeiZP` load instructions for all 7 offsets (`0x18B/0x18C/0x190/0x194/0x196/0x197/0x19B`) are byte-identical at the same file offsets between Killer and K4, and `DramTweakerDxe` is SHA256-identical on both and references `0x18B/0x194/0x196/0x197/0x19B`. Byte-pattern scans are weak evidence (coincidence hits, and misses PCD/SMM indirection) and do not prove voltage reaches the VRM.
- Confirm `0x18C/0x194/0x19B/0x197` and enum edits with SVI2 telemetry (e.g. HWiNFO SVI2 TFN) or a multimeter before relying on them.

## Detecting active CPU LLC (`detect`)

CPU LLC has no menu entry on Killer, so read SPI to see its current value:

```bash
# Dump SPI first (Windows, admin, in AFUWINx64.EXE folder)
AFUWINX64.EXE E:\spi\r5.bin /O

asrock_profile detect r5.bin                       # single image (heuristic)
asrock_profile detect r5.bin --baseline r4.bin     # compare with previous dump
asrock_profile detect r5.bin --expect cpullc-L3    # compare against a profile's value
```

`detect` works on raw bytes on any OS (flashrom dumps included). If the input is under 1 MB, it is treated as a profile file and only the profile's stored value is shown, with a warning that this is not the live board value.

### How detection works (short version)

An SPI dump holds over a hundred historical `Setup` copies with different values. In r5, 168 copies had `+0x190 = 00` and 9 had `03`, yet `03` was active — majority vote fails. The highest file offset (`0x0620B7` in that image) was an isolated copy left by a flashrom probe weeks earlier, outside the active chain.

The tool instead:

1. Finds Setup payload copies by a 16-byte signature and drops low-similarity false hits.
2. Links copies via the u24 distance pointer at `NVAR+6` (target data start = `p + next_ptr`). `next_ptr == 0xFFFFFF` marks the chain tail — the latest write in that chain.
3. On a single image, prefers the chain whose tail payload does not appear in other chains, then more payload variants, then longer length. This is a heuristic.

`--baseline` computes `new = set(copies_now) - set(copies_base)` and takes `new[-1]` (the highest-offset copy among newly appeared offsets) as the live value. It assumes no NVRAM compaction happened between the two reads.

- The tool prints how many offsets were added and how many disappeared (`gone`). If `gone` is non-trivial, compaction may have moved old records — audit manually instead of trusting the result.
- If `new` is empty, it falls back to single-image inference.

Known display quirks (do not affect byte values read):

- The single-image "reason" line uses a fixed template claiming the tail was not found in other chains, even when the table column above says `yes`. Trust the table.
- Some lines print literal `**` markers.
- `low [11]` / `high [10]` labels are split at a hard-coded `0x057000` threshold, not parsed bank IDs.

Full NVAR layout, pointer math, and count reconciliation: HOW-IT-WORKS.md section 4.

## Board checks and warnings

Offsets are verified only for board ID `A1818` and BIOS ` 10.50` (leading space included). `KNOWN_BOARDS` contains `"A1818"` (shared header ID for Killer SLI / Gaming K4) and `KNOWN_VERSIONS` only `" 10.50"`.

| Case | Program behavior |
|---|---|
| Unknown board ID | Prints `[版型警告]` (literal tag in code) explaining offset mismatch risk |
| Known board, unknown BIOS version | Same `[版型警告]` |
| Empty or non-printable 32-byte board header | Error; rejected as an ASRock profile |
| `DRAM Voltage (+0x1A8)` reads `0` mV | `[版型警告]` — Setup offset likely wrong |
| DRAM in 800–2000 mV and `\|2×VTT − DRAM\| > 60 mV` | `[版型警告]` — offset table likely mismatched |

Warnings never block a write. Stop and verify if you see `[版型警告]`: DRAM voltage should look plausible (1200–1500 mV) and `VTT_DDR` about half of it (e.g. 1300 / 650 mV). On unknown boards, run read-only `info` / `get` before any writes.

## Profile format

Measured on X370 Killer SLI 10.50, fixed 61,525 bytes:

| File offset | Content |
|---|---|
| `0x00` | Board ID, ASCII, 32 bytes (`"A1818"`) |
| `0x20` | BIOS version, ASCII, 32 bytes (`" 10.50"`) |
| `0x38` | `02 00` |
| `0x3A` | u32 profile body length (`0xD62` = 3426) |
| `0x55` | u32 Setup length prefix (`0x280` = 640) |
| `0x59`–`0x2D8` | 640-byte Setup variable copy |
| `0x2D9`–`0xDB3` | Other variable data |
| After | Zero padding to end of file |

No CRC/checksum, but do not edit the board/version fields at `0x00` / `0x20` (checked by BIOS on load).

Auto-detection requires 3 zero bytes before the length prefix and picks the smallest matching offset (Setup is the first length-prefixed blob in the body). Checking u32 plausibility alone produces a dozen false candidates inside Setup data.

`--setup-offset` expects the payload start (e.g. `0x59`). Passing the length-prefix position (`0x55`) is auto-detected and shifted by +4 with a note; mismatches against the length prefix print a `[参数警告]`. `--setup-size` overrides the detected size.

## Language and console encoding

- `--lang en` or `--lang zh` (before or after subcommand), or `ASR_LANG=en` / `zh`.
- Auto default: `$ASR_LANG`, then terminal encoding capability, then locale. cp936 Windows gets Chinese; terminals that cannot encode Chinese (e.g. cp1252, `PYTHONIOENCODING=ascii`) switch to English and print an ASCII-only hint (`chcp 65001` or `PYTHONIOENCODING=utf-8`).
- `LC_ALL` / `LANG` are ignored on Windows (Git Bash sets `en_US.UTF-8` regardless of user preference), used on POSIX.
- On GBK consoles `⚠ ✔ ✘ ⇒ ↔` degrade to `[!] [OK] [X] => <->` so `print` never raises `UnicodeEncodeError`.
- Missing translations fall back to Chinese rather than failing. `OSError` file failures print clean single-line errors without tracebacks.

## Building and tests

```bash
pip install pyinstaller
python build.py
```

Manual build: `pyinstaller --onefile --name asrock_profile --console asrock_profile.py`. `build.py` removes `build/` and `dist/` first, then verifies the built binary's `--version` against source `__version__`. Close any running exe before building.

`--console` is required for CLI output and the interactive menu. `--noconsole` also runs (the code handles `sys.stdout is None`), but CLI mode then prints nothing.

```bash
python selftest.py
```

Tests synthesize a valid profile when none is present and cover CLI, interactive menu, board/voltage warnings, `detect`, translation parity, and GBK console encoding. Logic is OS-independent, though interactive/encoding edge cases have not been tested exhaustively on physical Linux/macOS terminals.

## Project layout, contributing, license

```text
asrock_profile.py    Main program (CLI + interactive console menu)
selftest.py          Test suite
_ia_driver.py        Fake-TTY driver for menu tests
build.py             PyInstaller build + version check
HOW-IT-WORKS.md      Technical background and Secure Flash scope
analysis/            Reverse-engineering scripts (require extra ROM files)
dist/                Prebuilt Windows exe
LICENSE              MIT
```

For other boards, open an issue with `asrock_profile info <profile>` output and the matching IFR excerpt from that BIOS's Setup module.

MIT © inevaskfthis — see [LICENSE](LICENSE).
