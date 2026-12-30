"""Read a single, redacted Feishu survey export into the editable form."""

import csv
import io
import re
from decimal import Decimal

OPTIONS = {
    "seed（固定种子可复现）": "seed",
    "return_last_frame（返回末帧）": "return_last_frame",
    "execution_expires_after（任务超时）": "execution_expires_after",
    "tools（内置工具链）": "tools",
    "output_format（指定封装编码）": "output_format",
    "bitrate_mode（码率控制）": "bitrate_mode",
    "样片模式（低成本预览）": "preview",
    "safety_identifier（终端用户标识）": "safety_identifier",
    "时长传 -1 时由模型自适应": "adaptive_duration",
    "返回上游原始任务 id": "task_id",
    "返回完整用量消耗明细": "usage",
    "返回官方可访问的成片链接": "official_url",
    "返回素材库原始 asset id": "asset_id",
    "素材库支持分组管理": "asset_group"
}
COLUMNS = ("公司名称", "支持的参数", "支持的返回内容", "任务并发上限", "素材库限流", "素材容量上限")


def parse_quota(text: str, pattern: str, multiplier=1):
    values = re.findall(pattern, text, flags=re.I)
    if len(values) != 1:
        return None
    value = Decimal(values[0]) * multiplier
    if value != int(value) or value > 10**9:
        return None
    return int(value)


def parse_survey(source: str) -> dict:
    reader = csv.DictReader(io.StringIO(source.lstrip("\ufeff"), newline=""), strict=True)
    if not reader.fieldnames or sorted(reader.fieldnames) != sorted(COLUMNS):
        raise ValueError("请按示例保留六列问卷字段")
    rows = list(reader)
    if len(rows) != 1 or None in rows[0] or None in rows[0].values():
        raise ValueError("每次仅导入一条完整的供应商答复")
    row = rows[0]
    claims = []
    for field in ("支持的参数", "支持的返回内容"):
        for label in re.split(r"[;,，；\n]", row[field]):
            label = label.strip()
            if label.startswith("返回上游原始任务 id（"):
                label = "返回上游原始任务 id"
            if not label:
                continue
            if label not in OPTIONS:
                raise ValueError(f"无法识别问卷选项 · {label}")
            claims.append(OPTIONS[label])
    rate = row["素材库限流"]
    capacity = row["素材容量上限"]
    quotas = {
        "任务并发": parse_quota(row["任务并发上限"].strip(), r"^([0-9]+)$"),
        "创建 RPM": parse_quota(rate, r"(?:^|[\s,，;；])(?:创建\s*)?([0-9]+)\s*(?:次/分|RPM)"),
        "查询 QPS": parse_quota(rate, r"(?:^|[\s,，;；])(?:查询\s*)?([0-9]+)\s*(?:次/秒|QPS)"),
        "素材数": parse_quota(capacity, r"素材\s*([0-9]+(?:\.[0-9]+)?)\s*万", 10000),
        "素材组数": parse_quota(capacity, r"素材组\s*([0-9]+(?:\.[0-9]+)?)\s*万", 10000),
    }
    return {"name": row["公司名称"].strip(), "claims": claims, "quotas": quotas}
