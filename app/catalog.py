"""Shared, synthetic vocabulary. Numbers below use the reserved NANPA fiction range."""

from datetime import UTC, datetime, timedelta, timezone

ZONE = timezone(timedelta(hours=8))
SLOTS = {
    "lead": {"label": "样例主管", "code": "M-01", "role": "主管"},
    "a": {"label": "青禾", "code": "D-17", "role": "专员"},
    "b": {"label": "松果", "code": "D-23", "role": "专员"},
    "c": {"label": "星野", "code": "D-36", "role": "专员"},
}
AREAS = {
    "青溪街道": (0.030, 0.010, "a"),
    "北桥街道": (0.046, 0.025, "b"),
    "松林街道": (0.015, 0.028, "c"),
}
SITES = [
    ("A1", "青溪站", 0.032, 0.011, 12, "a"),
    ("B2", "北桥站", 0.045, 0.026, 8, "b"),
    ("C3", "松林站", 0.010, 0.030, 10, "c"),
    ("D4", "新港站", 0.028, 0.014, 5, "a"),
]
CHANNELS = {"scan": "站点扫码", "ref": "伙伴推荐", "share": "链接分享", "jobs": "招聘平台"}
STATUS = {
    "new": "新线索",
    "collecting": "采集中",
    "complete": "待预约",
    "booked": "已预约",
    "interviewed": "已面试",
    "hired": "已录用",
    "rejected": "不合适",
    "handoff": "人工跟进",
}
JOBS = {"fulltime": "全职", "parttime": "兼职", "undecided": "待沟通"}
HEALTH = {"none": "暂无", "holding": "持有", "processing": "办理中", "unknown": "待确认"}
REASONS = ["时间无法协调", "已另有安排", "本人不再考虑", "与意向站点不符"]
CONTACT = ["确认面试时间", "沟通改约", "回复咨询"]
FLOW = {
    "new": ("collecting", "handoff", "rejected"),
    "collecting": ("complete", "handoff", "rejected"),
    "complete": ("booked", "handoff", "rejected"),
    "booked": ("complete", "interviewed", "handoff", "rejected"),
    "interviewed": ("hired", "handoff", "rejected"),
    "handoff": ("collecting", "complete", "rejected"),
    "hired": (),
    "rejected": (),
}
LABELS = {
    "name_token": "称呼令牌",
    "birth_ym": "出生年月",
    "area_text": "意向区域",
    "job_type": "工作方式",
    "has_ebike": "自有车辆",
    "start_text": "到岗时间",
    "experience_text": "配送经验",
    "health_cert": "证明状态",
    "station_id": "意向站点",
}
EDITABLE = {
    "birth_ym": {"1997-05": "1997 年 5 月", "2001-06": "2001 年 6 月", "1999-08": "1999 年 8 月"},
    "area_text": {v: v for v in AREAS},
    "job_type": JOBS,
    "has_ebike": {"yes": "有车", "no": "暂无", "unknown": "待确认"},
    "start_text": {v: v for v in ["本周", "下周", "两周内", "待沟通"]},
    "experience_text": {v: v for v in ["首次配送", "不足一年", "一年以上"]},
    "health_cert": HEALTH,
    "station_id": {s[0]: s[1] for s in SITES},
}
INTENT = {"soon": "本周到岗", "later": "可约时间", "ask": "待沟通"}
EVENTS = (
    "candidate.created",
    "candidate.updated",
    "candidate.completed",
    "booking.created",
    "booking.cancelled",
    "handoff.requested",
)


def today():
    return datetime.now(UTC).astimezone(ZONE).date()


def person(n):
    return f"样例 {int(n):02d}"


def number(n):
    return f"120255501{int(n):02d}"


def mask(n):
    return "120****" + number(n)[-4:]
