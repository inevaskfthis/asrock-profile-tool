#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""nvar_audit.py —— 判 NVRAM 变量的值之前，先审计「你的筛选条件漏了多少」。

★ 为什么需要这个（X370 Killer SLI 10.50 实测，两次翻车）：
    同一个 AMI Setup 变量在 NVAR 库里�� **150+ 个同源副本**（嵌套 store / 变体名 /
    不同 size），而「名字==Setup 且 size==0x291」只能筛出 **4 个** —— 差两个数量级。
    据此会得出两个错误结论：「NVRAM 零变化」「这个字段不在 NVRAM 里」。

★ 什么时候跑：
    任何要回答「变量 X 现在是什么值 / 写进去没有 / 在不在 NVRAM 里」之前，
    **先跑一遍这个**。它会告诉你按内容扫描能命中多少、按你的条件只命中多少、
    两者差多少 ⇒ 如果差得离谱，你的筛选条件就是坏的。

用法：
    python nvar_audit.py <镜像.bin> [--name Setup] [--size 0x291]
    python nvar_audit.py r5.bin --baseline r4.bin       # 顺带看哪一批新增了
    python nvar_audit.py r5.bin --sig 01000001010100000101000101000101

输出里最重要的一行是：
    ⚠ 条件筛选只覆盖内容扫描的 2.5%（4 / 157）⇒ 你的筛选条件漏了 99%
"""

import argparse
import re
import sys


# ── NVAR 条目结构（AMI，已定死）────────────────────────────────────────────
# 'NVAR'(4) + u16 size(从 'NVAR' 起算) + 5B头(ff ff ff 8x NN) + ASCII名 + NUL + 数据
# ⚠ GUID 不在 NVAR 前 16 字节（那是上一条的尾部）；5B 头不是校验和
#
# ★ 名字字段的偏移实测（r5.bin @0x0370A7 逐字节核对）：
#     off 0..3  : 4e 56 41 52      "NVAR"
#     off 4..5  : 91 02            size = 0x291
#     off 6..10 : ff ff ff 82 00   5 字节头
#     off 11    : 53 65 74 75 70 00   "Setup\0"  ← 名字从 NVAR+11 起
#   ⇒ 头是 5 字节（不是 6），但 NVAR(4)+size(2)+头(5)=11，所以名字在 +11。
#   这里写死 NAME_OFF=11；写成 9 或 10 都会一个都筛不出来。
NAME_OFF = 11


def iter_nvar(d):
    """逐条产出 (NVAR 起点, 记录名 or None, size, 数据起点)。"""
    for m in re.finditer(b"NVAR", d):
        s = m.start()
        if s + NAME_OFF > len(d):
            continue
        size = d[s + 4] | (d[s + 5] << 8)
        if size < NAME_OFF or s + size > len(d):
            continue
        e = d.find(b"\x00", s + NAME_OFF, s + size)
        name, dstart = None, s + NAME_OFF
        if e > s + NAME_OFF:
            raw = d[s + NAME_OFF:e]
            if all(32 <= c < 127 for c in raw):
                name, dstart = raw.decode("ascii"), e + 1
        yield s, name, size, dstart


def find_sig(d, sig, blen):
    """用内容特征串全片扫描 —— 这才是「变量在哪」的正确问法。"""
    out = []
    for m in re.finditer(re.escape(sig), d):
        p = m.start()
        if p + blen <= len(d):
            out.append(p)
    return out


def main():
    ap = argparse.ArgumentParser(
        description="审计 NVRAM 变量筛选条件的漏检率（避免只看 4 个副本就下结论）")
    ap.add_argument("image")
    ap.add_argument("--name", default="Setup", help="按记录名筛（默认 Setup）")
    ap.add_argument("--size", default="0x291", help="按记录 size 筛（默认 0x291）")
    ap.add_argument("--sig", help="内容特征串 hex（推荐；不给则自动挑高熵窗口）")
    ap.add_argument("--sigoff", type=lambda x: int(x, 0), default=0,
                    help="特征串在副本内的偏移（给 --sig 时用；自动模式会自动填）")
    ap.add_argument("--blen", type=lambda x: int(x, 0), default=0x280,
                    help="副本数据长度（默认 0x280 = 640）")
    ap.add_argument("--baseline", help="基线镜像；给了就报「新增/变化的副本」")
    a = ap.parse_args()

    d = open(a.image, "rb").read()
    print("镜像 %s  (%d 字节 = %.1f MB)" % (a.image, len(d), len(d) / 1048576.0))

    # ── 1) 命名副本（旧的错误做法能看到的东西）─────────────────────────
    # ⚠ iter_nvar 的 name 是 **str**（内部已 decode），别拿 bytes 去比
    want = a.name
    wsz = int(a.size, 0)
    named = [(ds, sz) for _, nm, sz, ds in iter_nvar(d) if nm == want and sz == wsz]
    print()
    print("① 按「记录名 == %s 且 size == %s」筛：" % (a.name, a.size))
    print("   命中 %d 条" % len(named))
    for ds, sz in named[:8]:
        print("     数据 @0x%06X  (NVAR size=0x%X)" % (ds, sz))

    # ── 2) 内容特征串扫描（正确做法）───────────────────────────────────
    # ⚠ 别直接取副本的**前 16 字节**当 sig —— Setup 变量开头是一串 0x00/0x01，
    #   熵极低，全片只命中 2 处（实测），等于白扫。必须挑高熵窗口。
    if a.sig:
        sig = bytes.fromhex(a.sig)
        how = "命令行指定"
    else:
        if not named:
            print()
            print("!! 命名副本一个都没有 ⇒ 无法自动取特征串，请手工给 --sig")
            print("   （十六进制，从已知真副本里挑一个**高熵**的 16B 窗口）")
            return 2
        # 在已知真副本里搜 16B 窗口：所有命名副本都相同 + 字节种类最多
        cands = []
        for a0, _ in named:
            blk = d[a0:a0 + a.blen]
            for off in range(0, len(blk) - 16, 4):
                w = blk[off:off + 16]
                if all(d[b0 + off:b0 + off + 16] == w for b0, _ in named):
                    cands.append((len(set(w)), off, w))
        cands.sort(reverse=True)
        if not cands:
            print()
            print("!! 找不到跨副本一致的 16B 窗口 ⇒ 请手工给 --sig")
            return 2
        sig = cands[0][2]
        sig_off = cands[0][1]
        how = ("自动从命名副本里挑的高熵窗口（熵=%d 字节种类，副本内 off=0x%03X）"
               % (cands[0][0], cands[0][1]))
    if a.sig:
        # 命令行给 sig 时，默认它在副本开头（off=0）；可用 --sigoff 纠正
        sig_off = a.sigoff
    print()
    print("② 按内容特征串全片扫描（正确做法，特征串 %s）：" % how)
    print("   sig = %s   副本内偏移 off=0x%03X" % (sig.hex(), sig_off))
    raw = find_sig(d, sig, a.blen)
    hits = [p - sig_off for p in raw]        # ★ 对齐成「副本数据起点」
    hits = [p for p in hits if p >= 0]
    print("   命中 %d 处（对齐后落在 0x%06X – 0x%06X）"
          % (len(hits), min(hits), max(hits)))
    if len(hits) <= 2 and not a.sig:
        print("   ⚠ 只命中 %d 处 ⇒ 这个特征串熵太低（全 0 字节最常见），"
              "手工挑一个高熵的 16B 窗口再跑" % len(hits))

    # ── 3) 漏检率 —— 这是本脚本存在的理由 ──────────────────────────────
    print()
    if named and hits:
        cover = 100.0 * len(named) / len(hits)
        print("③ ★ 漏检率")
        print("   条件筛选覆盖 %.1f%%  (%d / %d)  ⇒ 漏掉 %.1f%%"
              % (cover, len(named), len(hits), 100.0 - cover))
        if cover < 50:
            print()
            print("   ⚠⚠ 你的筛选条件漏掉了 %.1f%% 的副本 —— **据此下结论必然出错**"
                  % (100.0 - cover))
            print("      历史上因为这个，两次得出错误结论：")
            print("        ❌「U 盘档案载入后 NVRAM 零变化」")
            print("        ❌「SOC LLC 的值不在 NVRAM 里」")
            print("      实际那两处都写进去了，只是藏在名字/size 不同的副本里。")
            print()
            print("   正确做法：②的全片扫描 + 结构合理性交叉验证 + 两次读取对比哪批新增。")
    elif not named:
        print("③ 命名副本 0 个、内容扫描 %d 个 ⇒ 你的名字假设就是错的" % len(hits))

    # ── 4) 交叉验证：把明显是巧合命中的剔掉 ────────────────────────────
    # ⚠ 参考副本不能用 hits[0]！特征串全片扫描排出来的第一个很可能是
    #    **"字节刚好只有特征串那 16 字节、其余全 0"** 的巧合块 ——
    #    实测 179 处里有 177 处是这种，用它当参考会「差异 0 字节」全判真。
    #    正确做法：先在**命名副本**里取一个已知真副本当参考。
    if len(hits) > 1:
        refaddr = named[0][0] if named else None
        if refaddr is None:
            print()
            print("④ 结构交叉验证：跳过（没有命名副本可当参考）")
        else:
            ref = d[refaddr:refaddr + a.blen]
            good, bad = [], 0
            for p in hits:
                blk = d[p:p + a.blen]
                diff = sum(1 for i in range(min(a.blen, len(blk)))
                           if blk[i] != ref[i])
                if diff < 80:
                    good.append((p, diff))
                else:
                    bad += 1
            print()
            print("④ 结构交叉验证（参考 = 命名副本 @0x%06X，差异 <80 字节算真副本）"
                  % refaddr)
            print("   判为真副本 %d 处，判为巧合命中 %d 处" % (len(good), bad))
            if good:
                ds = [p for p, _ in good]
                print("   范围 0x%06X – 0x%06X" % (min(ds), max(ds)))
                lo = min(dd for _, dd in good)
                hi = max(dd for _, dd in good)
                print("   与参考的差异 %d–%d 字节（Killer 真副本实测 5–9）"
                      % (lo, hi))
                if hi > 80:
                    print("   ⚠ 差异偏大 ⇒ 特征串或参考副本选得不对")
                if not bad and len(good) > 20:
                    print("   ★ 零巧合命中 —— 这个特征串够用，%d 处全是真副本"
                          % len(good))

    # ── 5) 基线对比：哪一批是新增的（定活体的唯一可靠办法）──────────────
    if a.baseline:
        b = open(a.baseline, "rb").read()
        # ★ 基线也必须用**同一个 sig_off** 对齐，否则两边坐标不同，"新增"全是假的
        hb = set(p - sig_off for p in find_sig(b, sig, a.blen))
        hb = set(p for p in hb if p >= 0)
        new = [p for p in hits if p not in hb]
        print()
        print("⑤ 基线对比 %s → %s" % (a.baseline, a.image))
        print("   基线命中 %d，当前 %d，新增 %d 处" % (len(hb), len(hits), len(new)))
        # 新增副本里，哪些字节变了 —— 这才是"写入落到哪"的直接证据
        ref = d[named[0][0]:named[0][0] + a.blen] if named else None
        shown = 0
        for p in new:
            if shown >= 10:
                print("     ...（还有 %d 处，--verbose 看全部）" % (len(new) - 10))
                break
            line = "     ★ 新增 @0x%06X" % p
            if ref:
                blk = d[p:p + a.blen]
                if len(blk) == len(ref):
                    ch = [(i, ref[i], blk[i]) for i in range(len(ref))
                          if blk[i] != ref[i]]
                    if ch:
                        line += "  变化 %d 处: %s" % (
                            len(ch),
                            " ".join("+0x%03X:%02X>%02X" % t for t in ch[:4]))
                    else:
                        line += "  （内容与参考完全相同）"
            print(line)
            shown += 1
        if new:
            print()
            print("   ⇒ 这一批就是上次写入真正落盘的位置。")
            print("     ★ 别用「偏移最大的就是活体」这种启发式（实测会选中旧快照）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
