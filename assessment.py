"""One survey per supplier, one independent review per capability."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Capability:
    key: str
    title: str
    priority: str
    group: str
    check: str


CAPABILITIES = (
    Capability("seed", "固定种子", "P0", "请求参数", "固定输入与种子，重复生成并比对结果。"),
    Capability("return_last_frame", "返回末帧", "P0", "请求参数", "请求末帧并核对图片与成片最后一帧。"),
    Capability("adaptive_duration", "自适应时长", "P0", "返回内容", "传入 -1 并确认上游按内容决定时长。"),
    Capability("task_id", "上游原始任务 ID", "P0", "返回内容", "用返回的 ID 在上游查询同一任务。"),
    Capability("usage", "完整用量明细", "P0", "返回内容", "对照账单，核实响应中各项消耗。"),
    Capability("asset_id", "原始素材 ID", "P0", "返回内容", "将返回的素材 ID 直接用于下一次生成。"),
    Capability("execution_expires_after", "任务超时", "P1", "请求参数", "设置短超时，检查排队任务是否到期终止。"),
    Capability("tools", "内置工具链", "P1", "请求参数", "发起带工具参数的请求，检查调用记录。"),
    Capability("safety_identifier", "终端用户标识", "P1", "请求参数", "确认标识能透传到上游审计记录。"),
    Capability("output_format", "封装与编码", "P1", "请求参数", "检查成片容器与编码是否符合请求。"),
    Capability("preview", "样片模式", "P1", "请求参数", "比较预览和正式生成的输出与用量。"),
    Capability("official_url", "官方成片链接", "P1", "返回内容", "核对链接来源及有效期。"),
    Capability("asset_group", "素材分组", "P1", "返回内容", "创建两个分组，检查跨组检索结果。"),
    Capability("bitrate_mode", "码率控制", "P2", "请求参数", "对比不同码率策略的成片元数据。"),
)
KEYS = {cap.key for cap in CAPABILITIES}
REQUIRED = {cap.key for cap in CAPABILITIES if cap.priority == "P0"}
QUOTAS = {"任务并发": 40, "创建 RPM": 60, "查询 QPS": 10, "素材数": 10000, "素材组数": 100}


@dataclass
class Supplier:
    name: str
    claims: set[str] = field(default_factory=set)
    quotas: dict[str, int] = field(default_factory=dict)
    reviews: dict[str, dict] = field(default_factory=dict)

    def ingest(self, claims: list[str], quotas: dict[str, int]) -> None:
        if not isinstance(claims, list) or not all(isinstance(k, str) and k in KEYS for k in claims):
            raise ValueError("问卷含未知能力项")
        if not isinstance(quotas, dict) or set(quotas) != set(QUOTAS):
            raise ValueError("请填写全部配额")
        if any(type(n) is not int or not 0 <= n <= 10**9 for n in quotas.values()):
            raise ValueError("配额需为 0 到 10 亿之间的整数")
        self.claims = set(claims)
        self.quotas = quotas.copy()

    def review(self, key: str, result: str, evidence: str) -> None:
        if key not in KEYS or result not in ("通过", "未通过", "未验证"):
            raise ValueError("能力项或核验状态无效")
        if not isinstance(evidence, str) or len(evidence) > 240:
            raise ValueError("依据最多 240 字")
        if result == "未验证":
            self.reviews.pop(key, None)
            return
        if not evidence.strip():
            raise ValueError("请记录实测依据")
        self.reviews[key] = {"result": result, "evidence": evidence.strip()}

    def snapshot(self) -> dict:
        rows = {}
        for cap in CAPABILITIES:
            review = self.reviews.get(cap.key, {})
            result = review.get("result", "未验证")
            claimed = cap.key in self.claims
            rows[cap.key] = {
                "claimed": claimed,
                "result": result,
                "evidence": review.get("evidence", ""),
                "conflict": bool(review) and claimed != (result == "通过"),
            }
        passed = sum(rows[key]["result"] == "通过" for key in REQUIRED)
        failed = any(rows[key]["result"] == "未通过" for key in REQUIRED)
        gaps = [name for name, minimum in QUOTAS.items() if self.quotas.get(name, 0) < minimum]
        if failed or gaps:
            status = "接入受阻"
        elif passed < len(REQUIRED):
            status = "待核验"
        else:
            status = "可试接"
        return {"name": self.name, "rows": rows, "quotas": self.quotas.copy(),
                "gaps": gaps, "passed": passed, "status": status}
