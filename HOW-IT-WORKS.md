# 实现原理 / How it works

本文记录 CPU Load-Line Calibration（`Setup+0x190`）在 ASRock X370 Killer SLI 10.50 上为什么菜单里删了却还能生效、为什么免刷写改值要走 U 盘用户配置档案，以及怎样从 SPI 镜像判断当前生效值。对照母版为 X370 Gaming K4 10.50。

文中的证据分三种：真机实测、静态固件分析、机制推断。静态匹配不等于上机生效，推断也不冒充实测。

**English summary.** CPU LLC (`Setup+0x190`) is absent from the menu IFR on Killer SLI 10.50, but the consuming backend is identical to Gaming K4 10.50. ASRock's USB user-profile loader writes the embedded 640-byte Setup variable into NVRAM through an internal firmware path, bypassing the SMM runtime `SetVariable` lock and Secure Flash ROM-signature checks. Finding the active value in a SPI image requires reconstructing the NVAR chain linked by a u24 distance pointer at `NVAR+6`; majority voting and highest file offset both fail. Single-image chain selection is a heuristic, and `--baseline` offset-set diffing (`new[-1]`) is reliable only if no NVRAM compaction occurred between reads.

---

## 1. 菜单里没有，值为什么仍然有效

菜单里有没有条目，和值有没有人读，由两套不同代码决定：

| 层面 | 由什么决定 | 在哪 |
|---|---|---|
| 菜单条目 | IFR 里的 question 声明、Form `Ref` 入口、`SuppressIf` / `GrayOutIf` | `Setup` 模块（GUID `899407D7-99FE-43D8-9A21-79EC328CAC21`） |
| 值被消费 | 驱动按 VarStore GUID + 偏移读变量，或经 PCD 间接引用 | DXE / PEI / SMM 驱动模块 |

Killer 10.50 的 IFR 里，`VarOffset: 0x190` 出现次数为 0，连空 Prompt 的隐藏声明都没有。但上机把档案里 `Setup+0x190` 改成 `03`（Level 3）并通过 USB 档案载入后，重启仍保持 Level 3（真机实测）。

### 后端对比证据

Killer 10.50 与 Gaming K4 10.50 的固件模块对比：

| 检查项 | 结果（静态对比） |
|---|---|
| FFS 模块 GUID 集合 | 各 549 个，差集 0 / 0 |
| 内容逐字节相同的模块 | 19 个，含 `AodSetupDxe`、4 个 `CbsSetupDxe*`、`AmdPbsSetupDxe`、`CpuPei` |
| 有真实内容差异的模块 | 只有 4 个：`GnbPei`（内存拓扑）、`NCT3933Pei`（Super I/O）、`NvramPei`（NVRAM 布局）、`Setup`（菜单 IFR） |
| `IR35201Pei`（IR35201 PWM 控制器驱动） | 大小均为 4,288 B（TE 体），只差 8 个字节且每处都是 −1（`BD→BC`、`CE→CD` 等），属于 TE 重定位，逻辑等价 |
| AOD 控制链 | `AodSetupDxe`、`AodSmmZp/Rv/Ssp`、`AodDxe` 两版逐字节相同；`AodSetupDxe` 含 PCD 引用 `PcdVfrOneof_AodLLCKCtrl` |

电压数值字段的消费线索：

- 在 `CbsBasePeiZP` 里扫描对 `0x18B / 0x18C / 0x190 / 0x194 / 0x196 / 0x197 / 0x19B` 这 7 个偏移的 `[reg+off]` 访存指令，Killer 与 K4 命中 7/7 且指令字节、文件偏移完全一致（例如 `0x197` 都在 `@0x028D8`，指令为 `8A 86 97 01 00 00 3A C3`），周边 4 个 256 B 窗口 0 差异。全模块 12,832 B 只有 30 处字节差，全部是 +1 的重定位字节。
- `DramTweakerDxe` 中能扫到 `0x18B/0x194/0x196/0x197/0x19B` 的访问，且两版模块 SHA256 完全相同。

disp32 字节模式扫描是弱证据：既可能命中无关缓冲区的同偏移访问，也扫不到走 PCD、SMM mailbox 或 HII 回调的间接读写。`0x190` 有上机实测背书，SOC LLC（`0x191`）在菜单里本来就能改；其余电压字段是否真正改变输出电压，还需要 SVI2 读数或万用表实测。

### 电压页 Form 0x29EC 的真实门控

Killer 10.50 的电压入口是 `OC Tweaker`（Form `0x29EB`）→ `Ref` QId `0xF6` → `External Voltage Settings and Load-Line Calibration`（Form `0x29EC`）。按 IFR 行 3438–3490 的缩进作用域展开后，门控如下：

- 最外层包着 `SuppressIf (QId 0x255 == 1)`，为真时下面三项全部隐藏。
- `VDDCR_SOC Load-Line Calibration`（`0x191`）在 `SuppressIf (QId 0x254 == 0)` 内，即 `0x254 != 0` 且 `0x255 != 1` 时显示。
- `Vcore Offset Voltage`（`0x1B2`）和 `VDDCR SOC Voltage`（`0x1B1`）在 `SuppressIf (QId 0x254 == 1)` 内，即 `0x254 == 0` 且 `0x255 != 1` 时显示。
- `0x254` 若是 `0` 和 `1` 以外的值（Size 8 bit，Max `0xFF`），两支同时显示。
- 三项外面各有一层 `GrayOutIf (QId 0x204 == 1)`，只置灰不隐藏。

`QId 0x254` 和 `0x255` 属于 VarStoreId `0x2E`，不是 `Setup`（VarStoreId `0x1`）。该 VarStore 在 IFR 行 55 的定义为：

```text
VarStore Guid: EC87D643-EBA4-4BB5-A1E5-3F3E36B20DA9, VarStoreId: 0x2E, Size: 0x59, Name: "DRAM"
```

两个字节偏移分别是 `+0x56` 和 `+0x57`（`0x255` 的隐藏 Numeric 声明在 IFR 行 7179）。

这里有两个已知事实：第一，门控字节不在本工具改的 `Setup` 变量里，档案改字节动不了它们。第二，不能用"`DRAM` 变量不在 SPI NVAR 里 ⇒ `0x254` 必为 0"去推界面：实测 `DRAM` 确实不在 16 MB 的 278 条 NVAR / 123 个变量名中，也没有 `Default` 操作码，但上机页面有 7 项、SOC LLC 可改，正好对应 `0x254 == 1` 的分支。

尚未查明的是这块 `DRAM` VarStore 在运行期由谁分配和写入（推测是驱动运行期创建的未持久化缓冲区，此处无实证）。它不影响 `0x190` 改值生效，因为 `0x190` 根本没有 question，不受这条菜单门控约束。

---

## 2. 写入路径：哪些被拦，哪些能通

| 路径 | 拦截机制 | 实测结果 |
|---|---|---|
| UEFI Shell `setvar` / `dmpstore -l`，或 OS 下标准 `SetVariable` | SMM 全局变量写锁 | 全部 `Security Violation`，连新建无关变量都拒绝；BIOS 菜单内部改设置能保存 |
| AFU 刷写（`/P` `/CAPSULE` `/N` 等）、Instant Flash | `iFlashDxe` 的 Secure Flash 签名校验 | 改区域 `#3` 内字节返回 exit 24；Instant Flash 点刷入弹校验失败并断电重启 |
| Linux flashrom 直写 SPI（`-p internal:amd_imc_force=yes`） | 走 FCH SPI MMIO 直接写芯片，不经 UEFI 变量服务或 `iFlashDxe` | 可写。需 Linux（实测用 SystemRescue）、4 KB 扇区布局 `-l` 和全片 16 MB 备份；写错区域有变砖风险 |
| CH341A 等外部编程器 | 物理读写 SPI 芯片 | 必定可写可恢复，作保底 |

前两条免硬件路径在软接口层关闭；第三条 flashrom 能通是因为它在固件之外直写芯片，不是绕过了 SMM 写锁。

### Secure Flash 校验范围与盲区实验细节

签名信息（坐标基于 Killer 10.50 16 MB ROM）：

- 签名 FFS 在 `0x94F078`，GUID `414D94AD-998D-47D2-BFCD-4E882241DE32`（FREEFORM，Size `0x102C`）。内含 `WIN_CERTIFICATE_UEFI_GUID`（`wType = 0x0EF1`，RSA2048_SHA256）和两个 `EFI_CERT_BLOCK_RSA_2048_SHA256`。
- Killer SLI、Gaming K4 等型号在这块区域只差两段各 256 B 的签名（`0x94F1EC–0x94F2EB` 和 `0x94F3FC–0x94F4FB`），PublicKey 完全相同，是真实密钥签名。
- 签名区域表在 `0x94FEC4`，每项 `0x18` 字节，共 20 项（17 项有效），各段长度相加恰好等于 `0x1000000`（16 MB），首尾相接无空洞。

实测确定的边界：

1. 区域 `#3` 主 BIOS FV（`0x9700C0–0xE00000`）：改 1 字节刷 AFU `/P` 返回 exit 24，在校验范围内。Setup 模块的改动包络（`0xA56A90–0xDBEA8A`）全在 `#3` 内，改 IFR 必被拦。
2. 区域 `#4` AMI Logo 卷（`0x9500C0–0x9700C0`）：改 1 字节后 AFU `/P` 显示通过（exit 0，日志走完 Updating → Erasing → Verifying → Process completed，耗时 77 秒），但连续三次读回 SPI 都是 0 字节差异。`#4` 是固件拒绝写入的盲区，不是可写入口。
3. 结论：本板软刷写的"写入集合 == 校验集合"，找不到"能写进去又不用过签名"的窗口。`/RECOVERY` 走同一机制。
4. 不能拿区域表的 `flags` 字段猜校验范围。按 `flags & 0x200`、`flags & 0x600` 或 `a` 字段分界做过三种推断，结果互相矛盾，均被上面的盲区写入实验推翻。`flags` 的真实含义未解析出来。
5. UBU 那种把签名区 pad 填 `0xFF` 的做法在本板失败：UBU v1.80 a3 用 `uefireplace` 会擦掉 `0x94F0A4–0x9500A4` 的描述符，而 `iFlashDxe` 里的 `FUN_00002ca4` 会在全镜像倒序扫描签名描述符（特征含 `414D94AD` / `5A88641B` / `4A3CA68B`），找不到就返回 `EFI_SECURITY_VIOLATION` 中止，不存在"没描述符就放行"的分支。
6. BIOS 菜单里没有关闭 Secure Flash 的开关（`Rom Armor 2` 是 PSP 层选项，与此无关）。

---

## 3. 走通的路径：U 盘用户配置档案

### 3.1 文件格式

实测档案固定为 61,525 字节：

| 文件偏移 | 内容 |
|---|---|
| `0x00` | 板型 ID，ASCII 32 字节（`"A1818"`） |
| `0x20` | BIOS 版本，ASCII 32 字节（`" 10.50"`） |
| `0x38` | `02 00` |
| `0x3A` | u32 档案体长度（`0xD62` = 3426） |
| `0x55` | u32 Setup 长度前缀（`0x280` = 640） |
| `0x59`–`0x2D8` | 640 字节 Setup 变量原样副本 |
| `0x2D9`–`0xDB3` | 档案体其余部分（其它变量数据） |
| 之后 | 全零填充到文件末尾 |

没有 CRC 或校验和（crc32、sum32 在多个范围上试过均不匹配），可以等长原地改字节：

```text
文件偏移 = Setup 数据起点 + VarOffset      （默认 0x59 + 0x190 = 0x1E9）
```

### 3.2 为什么这条路径能写

```text
外部 SetVariable    → SMM 全局变量写锁（Security Violation）
AFU / Instant Flash → Secure Flash 签名验证（exit 24）
载入 USB 用户档案   → 固件内部恢复配置（两条外部校验都不在这条路径上）
```

机制层面（推断）：载入由固件内部的 Setup / 用户配置组件执行变量恢复，因此不经外部 `SetVariable` 锁和刷写签名验证。

结果层面（实测，不依赖上述机制推断）：载入 `0x190 = 03` 的档案后重启，Level 3 保持有效。读回 SPI 镜像里出现了 8 个此前不存在、`+0x190` 与 `+0x191` 同时为 `03` 的副本，数据起点分别为：

```text
0x04B695  0x04BD4C  0x04BFD6  0x04C2A5  0x04C52F  0x04DD0F  0x04E7CC  0x04EA56
```

每个都与已知真副本只差 5–9 字节，结构验证通过。

代价：菜单里依然不会出现 CPU LLC 选项，换档只能换档案载入；载入会用档案内容整体替换当前 Setup 配置。

### 3.3 旁证边界：2026-11-13 的 AMISCE 5.04 本地测试

这部分记录一次本机做过的 AMI AMISCE 实验（文件在 `C:\BIOS-Work\killer\amisce504\AMISCE_V5.04\`，未包含在本仓库内），说明它证明了什么、没证明什么。

AMISCE 导出的文本配置脚本是纯 ASCII（部分文件是奇数字节数，按 UTF-16 读会错位），共列出 429 个 IFR 中声明过的 question，按 `Token`（HII Token，不是 `VarOffset`）索引。`0x190` 在 IFR 里零引用，不在这 429 项里，所以 AMISCE 的这套文本脚本改不到隐藏的 `0x190`。

五个留存文件的逐行对比结果：

| 文件 | 时间 | 相对原始备份 `nvram_original_backup.txt` 的内容差异 |
|---|---|---|
| `nvram.txt` | 18:13 | 无差异 |
| `nvram_test.txt` | 18:13 | 只把末尾 `Setup Prompt Timeout`（Token `0x1D9`）的 `Value` 从 `=<1>` 改成 `=<10>` |
| `nvram_test2.txt` | 18:13 | 只把 `Clear MCA at warm rst`（Token `0x11`，脚本内 `Offset =12`）从 Disabled 改为 Enabled |
| `verify.txt` | 18:18:02 | 与 `nvram_test2.txt` 的改动一致：`Clear MCA at warm rst` 读回为 Enabled；`Setup Prompt Timeout` 仍是原值 |
| `verify2.txt` | 18:51:11 | 除文件名/时间注释行外与原始备份完全一致，`Clear MCA at warm rst` 又回到 Disabled |

文件能证明的事实是 `Clear MCA at warm rst` 经历了 Disabled → Enabled → Disabled 的变化，且 `Setup Prompt Timeout` 那次数值修改没有在读回里生效。注意脚本里的 `Offset` 是所属 HII VarStore 内的偏移，不是 `Setup` 变量偏移（IFR 主文件里没有 `Clear MCA` 字样，它来自其它驱动提供的 HII 表单）。

不能从文件证明的是写入者：目录里没有留存当时的 AMISCE 命令行参数，也没有记录 18:13 到 18:18 之间是否进过 BIOS Setup 界面手改这一项。因此这份记录不能用来推翻"外部 `SetVariable` 返回 Security Violation"的实测，也不能当作 AMISCE 绕锁成功或失败的定论。本工具仍只推荐已验证的 USB 档案通道。

---

## 4. 读回检测：怎样在 SPI 里找到当前生效值

### 4.1 副本为什么这么多，三种错误筛法

16 MB 镜像里有 150 个以上 `Setup` 同源副本，来自 NVRAM compaction 留下的历史版本，加上空名、异名、不同 NVAR size 的变体，它们的值并不相同。

实测 r5 镜像中，`+0x190` 在共识副本里有 168 个是 `00`、9 个是 `03`，而当时生效值是 `03`。三种直观筛法都会出错：

| 筛法 | 结果 | 错在哪里 |
|---|---|---|
| 取多数值 | 判为 `00`（168 对 9） | 追加式存储保留旧状态，数量多的是历史版本，不是当前值 |
| 取全片文件偏移最大的副本 | 选中 `0x0620B7`（值 `03`） | 这是约三周前 flashrom 写探针留下的孤立记录，不在活跃链里。r5 活跃链链尾在 `0x04EA56`（比它小得多）；`0x0620B7` 的值碰巧也是 `03` 才在 r5 蒙对，放到真值为 `00` 的 r4 上就会判错 |
| 按名字 `Setup` + NVAR `size == 0x291` 筛 | 只命中 4 条（`0x0370B8`、`0x041FF4`、`0x0570B8`、`0x0620B7`） | 漏掉约 98% 的副本。注意 `0x291` 是 NVAR 头的 size 字段值，不是 payload 长度 `0x280`；大量副本名字为空、size 不同 |

统计口径里出现的 179 和 177 是两个不同特征串的计数：

- `analysis/nvar_audit.py` 默认自动选较高熵窗口（在 r5 上选到 payload 内偏移 `+0x140` 的 `000201323c464b5041464b5000000000`），全片命中 179 处。按名字+size 命中 4 处，漏检 `4/179` 之外的 175 处，即 97.8%。
- 工具 `detect` 固定用 payload 开头 16 字节 `01000001010100000101000101000101` 做初筛，再做共识比对，保留 177 个副本。这 177 个里只有 4 个满足上面的名字+size 条件，其余 173 个都会被漏掉（173/177 ≈ 97.7%）。
- 两种算法都指向同一结论：按名字+size 筛会漏掉约 98% 的副本。

### 4.2 NVAR 链指针的准确字节位置

空名副本在 payload 附近的布局如下（`p` 是 payload 起点，即特征串命中处）：

```text
偏移            字节数   字段
p - 10 (NVAR+0)   4     "NVAR" 签名
p - 6  (NVAR+4)   2     u16 size
p - 4  (NVAR+6)   3     u24 next_ptr（小端；值 0xFFFFFF 即字节 ff ff ff 表示链尾）
p - 1  (NVAR+9)   1     1 字节属性/标志
p      (NVAR+10)  ...   Setup payload（0x280 字节）
```

命名副本在 flag 字节后还有 `名字 + NUL`，所以数据起点不一定是 `NVAR+10`。统一以内容特征串命中位置为 `p`，不受名字长度影响。

指针是距离而不是绝对地址：

```text
下一条副本的数据起点 = 本条数据起点 p + next_ptr
```

实测试例（3 个指针字节位于 `p-4`，不是紧挨 `p` 的前 3 字节，中间隔了 `p-1` 的 flag 字节）：

```text
p = 0x04B695，u24 字节 b7 06 00 → next_ptr = 0x06B7 → 0x04B695 + 0x06B7 = 0x04BD4C ✓
p = 0x04DA6F，u24 字节 a0 02 00 → next_ptr = 0x02A0 → 0x04DA6F + 0x02A0 = 0x04DD0F ✓
p = 0x04EA56，u24 字节 ff ff ff → next_ptr = 0xFFFFFF → 链尾
```

链内记录从旧到新串联，链尾（`next_ptr == 0xFFFFFF` 的那条）就是这条链最近一次写入的状态。同一镜像内的指针自校验命中率：r4 为 147/157，r5 为 166/177；没串进链的主要是外部默认区的孤立记录。

代码对应关系：`build_chains()` 从 `p` 往前 40 字节内 `rfind(b"NVAR", ...)` 找签名，读 `i+6` 处 u24；若 `p + d` 也是候选副本，就建立前后继关系。候选副本过滤用逐字节众数生成"共识副本"，与共识差异 ≤ 120 字节（`SETUP_COPY_TOL`）才保留。`nvar_audit.py` 用的是和参考命名副本差异 `< 80` 字节。

### 4.3 单张镜像怎么挑活跃链

镜像里常见两条长链（两个 bank 轮换角色：当前活跃的链和冻结保留旧状态的链）：

| 镜像 | 链长 | 链尾（最新） | 链头（最旧） | 变体数 | 尾内容在其它链出现过？ |
|---|---|---|---|---|---|
| r4 | 113 | `0x07624F` | `0x062370` | 3 | 是（冻结链） |
| r4 | 36 | `0x04945E` | `0x04227E` | 6 | 否（活跃链） |
| r5 | 113 | `0x07624F` | `0x062370` | 3 | 是（冻结链） |
| r5 | 55 | `0x04EA56` | `0x04227E` | 12 | 否（活跃链） |

`pick_live_chain()` 的精确选择顺序：

1. 先取链长 ≥ 2 的链作为候选池；若一条都没有，退回全部链（含孤立单点）。
2. 计算每条链的 `tail_seen_elsewhere`（链尾 640 B 内容是否也出现在其它候选链的 payload 集合里）和 `variants`（链内不同 payload 数量）。
3. 按 `(tail_seen_elsewhere, -variants, -length)` 排序取第一条：先挑链尾没在别处出现的，再挑变体数多的，再挑链长的。

交叉验证：活跃链从 r4 的 36 条长到 r5 的 55 条，冻结链保持 113 条不变；链尾 `+0x190` 在 r4 为 `Auto`（`00`）、r5 为 `Level 3`（`03`），与上机状态一致。

这个启发式在什么情况下会退化：

- 所有候选链的 `tail_seen_elsewhere` 相同时（比如全是 `True`），第一排序键失效，退化为比变体数和链长。
- 在一张 2026-10-25 的本地 SPI 读盘（`C:\bios_work\ir35201\kli.bin`，97 个副本）上实际遇到过这种情况：链长 82、变体 13 的链与链长 8、变体 2 的链，"尾在别处出现过"都为"是"。工具按变体数选了 82 条的链，链尾值为 `0x190 = 00`，同时"判定依据"那行仍打印固定模板"链尾在其它链里找不到"。所以看报告要以表格列为准。
- 表格里"低区 [11] / 高区 [10]"是显示标签：代码按 `tail < 0x057000` 输出"低区 [11]"，否则"高区 [10]"，并不是解析出来的固件 bank 编号。

### 4.4 `--baseline` 差集法：代码逻辑与前提

`detect_lines()` 里基线模式做的是全片副本偏移集合差集：

```python
new  = sorted(set(copies_now) - set(copies_baseline))   # 当前有、基线没有的副本起点
gone = sorted(set(copies_baseline) - set(copies_now))   # 基线有、当前消失的副本起点
if new:
    live_tail = new[-1]    # 取新增副本里文件偏移最大的那个作为结论
else:
    # new 为空：打印提示并退回 4.3 的单镜像推断
```

判断逻辑为什么成立：NVRAM 追加写入时，新记录落在尚未占用的闪存偏移上，旧记录不擦除，于是"当前有而基线没有"的集合就是这两次读盘之间新写入的记录，其中偏移最大的就是最后一次写入。

它成立的前提和代码没拦的坑：

- 前提是两次读盘之间没有发生 NVRAM compaction。compaction 会删除或重排旧记录，一旦旧记录搬走，`new` 里就会混进非本次写入的副本，"差集里偏移最大"就失效了。r4→r5 实测新增 20 处、消失 0 处，只是那一次读盘区间内没有 compaction，不能据此认定 NVRAM 永不搬家。
- 代码只检查 `new` 非空，没有检查 `gone == 0`。报告会打印"新增 N 处、消失 M 处"，看到 `M` 不为 0 时要警惕 compaction。另外 `certain=True` 时报告标题仍写"读活跃链的链尾记录"，实际读的 `live_tail` 是 `new[-1]`，不一定在链尾。
- `--baseline` 的帮助字符串里写着"靠哪条链增长判定"，那是 help 文案没跟上实现，真实代码就是上面的 `new[-1]`。命令输出还会额外打印 `new` 里 `+0x190` 各取值的分布（如 `Level 3×9, Auto×…`），人工核对很方便。

关于 20、19、8 三个数的口径：它们都来自 r4→r5 对比，统计对象不同。

| 数字 | 统计口径 |
|---|---|
| 20 | 全片副本起点集合差集的新增个数 `len(new)` |
| 19 | 活跃链链长净增（36 → 55）；只算挂在该链上的记录增减，链指针重挂可能让链内净增小于差集新增数 |
| 8 | 新增副本里 `+0x190 = 03` 且 `+0x191 = 03` 两个条件同时满足的副本个数 |

### 4.5 最后的交叉核对

判定完成后，工具会读结果里 `+0x1A8`（DRAM Voltage）和 `+0x1A6`（VTT_DDR）检查 DDR4 的 2:1 关系：要求 `DRAM` 在 800–2000 mV 内且 `|2×VTT − DRAM| ≤ 60 mV`（例如 1300 / 650 mV）。对不上时会打印提示，说明这条记录可能不是真 Setup 或选错了链。

---

## 5. 结论边界汇总

- 已真机证实：Killer 10.50 上通过 USB 档案写 `Setup+0x190` 能改 CPU LLC 并跨重启保持；外部 `SetVariable` 全部被 SMM 锁拒绝；AFU 刷改过的主 BIOS 区被 Secure Flash 拦在 exit 24。
- 属于机制推断：档案载入在 SMM 内部走了哪条变量写路径、为什么不受全局锁限制。实证只到"载入后值落进 NVRAM 且跨重启持久"这一层。
- 属于启发式：单镜像选活跃链。基线差集法更强，但以"两次读取之间无 compaction"为前提。
- 尚未上机验证输出电压：数值电压字段（`0x18C/0x194/0x197/0x19B`）与枚举（`0x1B1/0x1B2`）有静态代码证据，但缺 SVI2 或万用表实测。
- 未完全查明：VarStore `0x2E` `DRAM` 的运行期来源与初值成因（它的 IFR 位置、门控分支和作用域已完全查明）。

---

## 附录 A：Killer 与 K4 的 CPU LLC 对照

### A.1 同一个字段，三层拆开看

| 层级 | Gaming K4 10.50 | Killer SLI 10.50 |
|---|---|---|
| 变量定义 | `Setup` 变量 640 B，VarStoreId `0x1`，GUID `EC87D643-EBA4-4BB5-A1E5-3F3E36B20DA9` | 同一定义，默认变量逐字节只差 2 处：`+0xB3`（`01`/`02`）与 `+0xB4`（`00`/`02`），与电压无关 |
| 字段定义 | `VarOffset 0x190`，`Size 8`（单位 bit，即 1 字节），`Min 0`，`Max 5`，`Flags 0x10` | 后端读取偏移与编码一致 |
| 菜单条目 | `OneOf` question，QId `0xF9`，选项 `Auto` + `Level 1..5` | IFR 中零引用 |

### A.2 K4 的 question 原文

```text
OneOf Prompt: "CPU Load-Line Calibration{p200#Level %d",
              Help: "FFSGUID:0951C12E-7D7E-49c9-93AA-593E8135904A",
              QuestionFlags: 0x10, QuestionId: 0xF9,
              VarStoreId: 0x1, VarOffset: 0x190,
              Flags: 0x10, Size: 8, Min: 0x0, Max: 0x5, Step: 0x0
              { 05 91 D7 03 D8 03 F9 00 01 00 90 01 10 10 00 05 00 }
  OneOfOption "Auto"    Value 0 (Default, MfgDefault)
  OneOfOption "Level 1" Value 1   （Level 2..5 对应 Value 2..5）
外层：GrayOutIf (EqIdVal QuestionId 0x206, Value 0x1)
      QId 0x206 = VarStoreId 0x5 "AMICallback" +0x00（声明 Size 0x2 = 16 位）
```

`{p200#...}` 是 IFRExtractor 对 HII 颜色/格式标记的文本化输出。opcode 头 `05 91` 的长度字节 `0x91 & 0x7F = 0x11` = 17 字节，与花括号内 17 字节一致。

对照 Killer 的 SOC LLC：

```text
0x2AEA0: OneOf Prompt: "VDDCR_SOC Load-Line Calibration…", QuestionId: 0xF7,
         VarStoreId: 0x1, VarOffset: 0x191, Size: 8, Min 0, Max 5
         { 05 91 E0 03 E1 03 F7 00 01 00 91 01 10 10 00 05 00 }
```

opcode 字节骨架完全一致，说明两板出自同一套 VFR 源文件。

### A.3 QId 跨版本不可比

| VarOffset | Killer 10.50 | K4 10.50 |
|---|---|---|
| `0x190` | 无 question | CPU LLC（QId `0xF9`） |
| `0x191` | VDDCR_SOC LLC（QId `0xF7`） | VDDCR_SOC LLC（QId `0xFB`） |
| `0x1B1` | VDDCR SOC Voltage 枚举（QId `0xF9`） | 无 |
| `0x1B2` | Vcore Offset Voltage 枚举（QId `0xF8`） | 无 |

QId `0xF9` 在 Killer 指 SOC 电压，在 K4 指 CPU LLC。两板 IFR 独立编译、编号空间不同。Killer 的 `0x00–0x11F` 已全满，新增 question 要选 `0x294` 之后的空闲 QId，且先 grep 确认没被 `EqIdVal` / `EqIdValList` 引用。移植时只能按 `VarOffset` + `VarStoreId` 对位，不能按 QId 对位。

### A.4 墓碑字符串

Killer 的 Setup 模块里保留了那条被删 question 的两条字符串，但没有任何 opcode 引用它们：

| 字符串 | K4 | Killer |
|---|---|---|
| Prompt `CPU Load-Line Calibration…` | `@0x3BBD8` | `@0x3BC95`（孤儿） |
| Help `FFSGUID:0951C12E-7D7E-49C9-93AA-593E8135904A` | `@0x3BC45` | `@0x3BD02`（孤儿） |
| `OneOf` 本体 | `@0x2AE01` | 不存在 |

字符串残留 + opcode 消失，说明 ASRock 在 VFR 源码里删掉了这条声明再重新编译，而不是用 `SuppressIf` 隐藏。偏移坐标取自逆向时的 IFRExtractor 导出，换工具版本请按字符串内容重新定位。

### A.5 `Help` 里的 `FFSGUID:0951C12E-…` 是什么

这个 `Help` 引用的是帮助配图，不是驱动 GUID，也不是门控标记。`0951C12E-7D7E-49C9-93AA-593E8135904A` 是 ROM 里一个真实 FFS 文件的 GUID，字节证据如下：

1. 在官方镜像解包目录 `stock.bin.dump` 中能找到该 GUID 命名的 FFS 目录，位于嵌套压缩卷内：`…\7 9E21FD93-…\0 EE4E5898-3914-4259-9D6E-DC7BD79403CF\1 Volume image section\0 5C60F367-A505-419A-859E-2A4FF6CA6FE5\374 0951C12E-7D7E-49C9-93AA-593E8135904A`。
2. 它的 section 是 `EE4E5898-…` 容器下的 `Raw section`，`body.bin` 大小 14,481 字节，开头是 PNG 签名 `\x89PNG\r\n\x1a\n`，IHDR 为 280×350、8 bit、RGBA（颜色类型 6）。
3. 直接在 16 MB 裸 ROM 里搜它的混合端序字节（`2E C1 51 09 …`）是 0 命中，因为这个 FFS 在 LZMA 压缩卷内部，压缩后明文字节不在裸镜像里。同理裸扫 Setup 模块自身 GUID 也是 0 命中，所以"裸搜不到 ⇒ 不是 ROM 里的真实 FFS"推断不成立。
4. 图片也不是空白图。解压 IDAT 并还原 PNG 行滤波后：所有像素 RGB 都是 `(255, 255, 255)`，Alpha 通道有 18 个离散值（从 0 到 255 不等，如 0、16、32、48、64、80、96、112…）。图案是用不透明白色线条画在透明底上的示意图——铺在白底上看是白色一片（像空白），抽出 Alpha 通道就能看见线条。Killer 工作目录里留存的 `0951_alpha.png`、`0951_on_gray.png` 就是当时抽 Alpha 通道、铺灰底查看的产物。

为什么 CPU LLC 的 Help 是 `FFSGUID:` 而旁边 SOC LLC 是英文说明文字：这是 ASRock 帮助系统的两种内容形式——`Help` 字段既可以填帮助文字，也可以用 `FFSGUID:` 指向一张示意图。这张图恰好就是给 CPU LLC 配的说明图（线条示意图），SOC LLC 配的是文字。字段语义到此就闭环了，不需要再往驱动或门控方向猜。

### A.6 为什么不直接把 K4 的 question 补回 Killer

不走 IFR 补丁路线的原因：

1. QId 撞车：不能照搬 K4 的 `0xF9`，得在 Killer 上找未占用且未被条件表达式引用的 QId。
2. 门控字节不同：K4 灰化门 `QId 0x206` 是 `AMICallback`（VarStore `0x5` `+0x00`，16 位）；Killer 对应的是 `QId 0x204`（`SystemAccess` VarStore `0x4` `+0x00`，8 位），不是同一个字节。如果把新 question 放进 Form `0x29EC` 内部，还会被 `0x254`/`0x255` 分支压制。
3. 长度联动：一次插入 `OneOf` 及选项大约增加 61 字节 opcode，需要同步改 IFR/HII 相关长度、section/FFS 长度和卷内布局，再用独立解析器确认 IFR diff 只有新增那一块。
4. 决定性障碍是刷不进去：改后的 Setup 落在签名区 `#3`，AFU 和 Instant Flash 都过不去 Secure Flash（exit 24）。要刷只能走 Linux flashrom 直写 SPI 或 CH341A 编程器，属于直接改写固件芯片的高风险操作。

USB 用户配置档案路线不需要改 IFR、签名区或编程器，代价只是菜单里仍不出现条目、用多份档案切换档位。，IFR、签名区和编程器都不再是前提，代价只是菜单里仍不出现条目、用多份档案切换档位。

## 相关工件指纹（便于复核 IFR 行号）

本文引用的 Killer 10.50 IFR 行号对应下列锁定工件（与 `C:\bios\UEFI-Corpus` 语料库 golden 一致）：

- Setup PE32 body：541,088 字节，SHA256 `22AED5331E5EA3195606646E7E7D4D27A8B7CF242D382405D665757761DFB16A`
- IFR 文本 `setup.en-US.ifr.txt`：385,350 字节，SHA256 `F0B97B9CC44E5FAE5F38C672C0030D6CBB7ACF07868284C892E301BDE3826925`
