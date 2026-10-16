"""车牌号工具：归一化、合法性校验、类型推断。

中国民用汽车号牌基本规则（本项目覆盖范围）：

* 普通车牌（蓝底/黄底）：1 位省份简称 + 1 位发牌机关字母 + 5 位序号（共 7 位）
* 新能源车牌（绿底）：1 位省份简称 + 1 位发牌机关字母 + 6 位序号（共 8 位）
* 序号中不使用字母 I、O（避免与 1、0 混淆）
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Tuple

# 31 个省级行政区简称 + 使/领/警/学/港/澳/挂 等特殊字符
PROVINCES = "京津冀晋蒙辽吉黑沪苏浙皖闽赣鲁豫鄂湘粤桂琼渝川贵云藏陕甘青宁新"
SPECIAL_HEADS = "使领警学港澳挂"
PROVINCE_CHARS = set(PROVINCES) | set(SPECIAL_HEADS)

LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # 去掉 I、O
DIGITS = "0123456789"
LETTER_DIGITS = LETTERS + DIGITS

RE_NORMAL = re.compile(
    r"^[%s][%s][%s]{4}[%s%s]$" % (PROVINCES + SPECIAL_HEADS, LETTERS, LETTER_DIGITS,
                                  LETTER_DIGITS, SPECIAL_HEADS)
)
RE_NEW_ENERGY = re.compile(
    r"^[%s][%s](?:[DF][%s]{5}|[%s]{5}[DF])$" % (PROVINCES, LETTERS, LETTER_DIGITS, LETTER_DIGITS)
)

# 常见混淆字符修正（数字/字母形近）
_CONFUSE = {"I": "1", "O": "0", "Q": "0", "S": "5", "Z": "2", "B": "8", "D": "0"}

# 全角 -> 半角
_FULLWIDTH = {chr(0xFF01 + i): chr(0x21 + i) for i in range(94)}
_FULLWIDTH[chr(0x3000)] = " "

# 需要剔除的分隔符与标点
_PUNCT = set(" \t\r\n.·。-,，:：;；'\"|/\\_()[]{}<>")


def to_halfwidth(text: str) -> str:
    """全角转半角，并去除常见分隔符。"""
    out: List[str] = []
    for ch in text:
        ch = _FULLWIDTH.get(ch, ch)
        if ch in _PUNCT:
            continue
        out.append(ch)
    return "".join(out)


def normalize_plate(text: Optional[str]) -> str:
    """把任意输入归一化成标准车牌写法（大写、无分隔符）。"""
    if not text:
        return ""
    text = to_halfwidth(str(text)).upper()
    text = re.sub(r"[^0-9A-Z\u4e00-\u9fa5]", "", text)
    return text


def is_valid_plate(text: Optional[str]) -> bool:
    """是否为合法车牌号。"""
    plate = normalize_plate(text)
    if not plate:
        return False
    if RE_NEW_ENERGY.match(plate):
        return True
    return bool(RE_NORMAL.match(plate))


def is_new_energy(text: Optional[str]) -> bool:
    return bool(RE_NEW_ENERGY.match(normalize_plate(text)))


def fix_common_errors(text: Optional[str]) -> str:
    """修正识别结果中常见的字符混淆（仅在无法直接通过校验时使用）。"""
    plate = normalize_plate(text)
    if not plate or is_valid_plate(plate):
        return plate
    chars = list(plate)
    for i, ch in enumerate(chars):
        if i <= 1:
            continue  # 省份与发牌机关位不参与混淆替换
        if ch in _CONFUSE:
            chars[i] = _CONFUSE[ch]
    return "".join(chars)


def plate_type_label(text: Optional[str]) -> str:
    plate = normalize_plate(text)
    if not plate:
        return "未知"
    if is_new_energy(plate):
        return "新能源号牌"
    if len(plate) == 7:
        return "普通号牌"
    return "未知"


def edit_distance(a: str, b: str) -> int:
    """莱文斯坦距离，用于比较识别结果与实际车牌的相似度。"""
    a, b = normalize_plate(a), normalize_plate(b)
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def plate_similarity(a: str, b: str) -> float:
    """0~1 的相似度。"""
    a, b = normalize_plate(a), normalize_plate(b)
    if not a and not b:
        return 1.0
    longest = max(len(a), len(b)) or 1
    return max(0.0, 1.0 - edit_distance(a, b) / longest)


def mask_plate(text: Optional[str]) -> str:
    """脱敏显示，例如 京A12345 -> 京A1**45。"""
    plate = normalize_plate(text)
    if len(plate) < 5:
        return plate
    keep_head, keep_tail = 3, 2
    return plate[:keep_head] + "*" * (len(plate) - keep_head - keep_tail) + plate[-keep_tail:]


def split_head(plate: str) -> Tuple[str, str]:
    """拆出省份简称与其余部分。"""
    plate = normalize_plate(plate)
    if not plate:
        return "", ""
    if plate[0] in PROVINCE_CHARS:
        return plate[0], plate[1:]
    return "", plate


def candidate_ranking(texts: Iterable[str]) -> List[str]:
    """按合法性优先、长度降序整理候选车牌。"""
    seen: Dict[str, int] = {}
    for t in texts:
        p = fix_common_errors(t)
        if not p:
            continue
        seen[p] = seen.get(p, 0) + (2 if is_valid_plate(p) else 1)
    return [p for p, _ in sorted(seen.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))]
