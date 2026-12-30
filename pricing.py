"""Preview a CSV against the current catalog before applying a whole batch."""

import csv
import io
import re
import unicodedata
from decimal import Decimal

BASE = ("供应商", "模型平台", "模型编号")
DETAILS = ("资源类别", "模型映射id", "所在平台")
PRICE = "模型折扣"
ALIASES = {"平台": "模型平台", "模型": "模型编号", "模型id": "模型编号",
           "映射id": "模型映射id", "折扣": PRICE, "折扣率": PRICE}


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip().casefold()


def discount(text: str) -> str:
    raw = normalize(text).replace(" ", "")
    if not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)[%折]?", raw) or len(raw) > 20:
        raise ValueError("折扣格式无效")
    number = Decimal(raw.rstrip("折%"))
    if raw.endswith("折") and number <= 10:
        number /= 10
    elif number > 1 or raw.endswith("%"):
        number /= 100
    if number > 1:
        raise ValueError("折扣超出范围")
    return format(number.normalize(), "f")


def read_rows(source: str) -> list[dict]:
    reader = csv.reader(io.StringIO(source.lstrip("\ufeff"), newline=""), strict=True)
    headers = [normalize(cell) for cell in next(reader, [])]
    headers = [ALIASES.get(cell, cell) for cell in headers]
    missing = set((*BASE, PRICE)) - set(headers)
    if missing:
        raise ValueError("缺少列 · " + "、".join(sorted(missing)))
    if len(set(headers)) != len(headers) or set(headers) - set((*BASE, *DETAILS, PRICE)):
        raise ValueError("请检查重复列或未知列名")
    rows = []
    for row in reader:
        if not row:
            continue
        if len(row) != len(headers):
            raise ValueError(f"第 {reader.line_num} 行的列数与表头不符")
        rows.append(dict(zip(headers, (cell.strip() for cell in row))))
    if not rows:
        raise ValueError("报价为空")
    return rows


def platforms(text: str) -> set[str]:
    return {normalize(value) for value in re.split("[,;，；]", text) if value.strip()}


def matches(row: dict, record: dict) -> bool:
    for field in (*BASE, "资源类别", "模型映射id"):
        if row.get(field) and normalize(row[field]) != normalize(record[field]):
            return False
    scope = row.get("所在平台", "")
    if not scope:
        return True
    requested = platforms(scope)
    return bool(requested) and requested <= platforms(record["所在平台"])


def preview(source: str, catalog: list[dict]) -> dict:
    items = []
    seen = set()
    for row in read_rows(source):
        item = {"row": row, "error": ""}
        items.append(item)
        try:
            if not all(row[key] for key in BASE):
                raise ValueError("请补齐供应商、模型平台与模型编号")
            item["new"] = discount(row[PRICE])
            found = [i for i, record in enumerate(catalog) if matches(row, record)]
            if not found:
                raise ValueError("未找到对应记录，请核对报价")
            if len(found) > 1:
                choices = [" / ".join(catalog[i][key] for key in DETAILS) for i in found]
                raise ValueError("匹配多条，请补充定位字段 · " + " 或 ".join(choices))
            target = found[0]
            if target in seen:
                raise ValueError("同一批次重复指定一条记录")
            seen.add(target)
            item["target"] = target
            item["old"] = catalog[target][PRICE]
            item["changed"] = item["old"] != item["new"]
        except ValueError as exc:
            item["error"] = str(exc)
    return {"items": items, "blocked": any(item["error"] for item in items),
            "changes": sum(item.get("changed", False) for item in items)}


def apply(source: str, catalog: list[dict]) -> list[dict]:
    plan = preview(source, catalog)
    if plan["blocked"]:
        raise ValueError("请先解决全部报价冲突")
    updated = [record.copy() for record in catalog]
    for item in plan["items"]:
        updated[item["target"]][PRICE] = item["new"]
    return updated
