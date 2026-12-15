import React, { useEffect, useState, useRef } from "react";
import { Alert, App, Button, Drawer, Select, Spin, Watermark } from "antd";
import {
  CheckCircleFilled,
  ExclamationCircleFilled,
  EditOutlined,
  LockOutlined,
  ClockCircleOutlined,
} from "@ant-design/icons";
import { choices, dateTime, tone } from "./api";

const list = (a) => a.map((label) => ({ value: label, label }));
const keyOf = (k, v) =>
  k === "has_ebike" ? (v === null ? "unknown" : v ? "yes" : "no") : v;
const value = (cat, k, v) => cat.fields[k][keyOf(k, v)] ?? "—";
const steps = {
  collecting: "继续采集",
  complete: "确认资料齐全",
  interviewed: "确认已面试",
  handoff: "转人工跟进",
  hired: "确认录用",
  rejected: "标记不合适",
};
function Phone({ cat, api, p }) {
  const [why, choose] = useState();
  const [mode, set] = useState("off");
  const ref = useRef(null),
    tid = useRef(),
    abort = useRef();
  const { message } = App.useApp();
  function conceal() {
    clearTimeout(tid.current);
    abort.current?.abort();
    if (ref.current) ref.current.textContent = "";
    choose(undefined);
    set("off");
  }
  useEffect(() => {
    const hide = () => {
      if (document.hidden) conceal();
    };
    window.addEventListener("blur", conceal);
    window.addEventListener("pagehide", conceal);
    document.addEventListener("visibilitychange", hide);
    return () => {
      window.removeEventListener("blur", conceal);
      window.removeEventListener("pagehide", conceal);
      document.removeEventListener("visibilitychange", hide);
      clearTimeout(tid.current);
      abort.current?.abort();
    };
  }, []);
  async function reveal() {
    if (!why || mode !== "asking") return;
    const ctrl = new AbortController();
    abort.current = ctrl;
    set("busy");
    try {
      const result = await api("/vault/detokenize", {
        body: { reason: why, token: p.token },
        signal: ctrl.signal,
      });
      if (ctrl.signal.aborted || !ref.current || document.hidden) return;
      // Deliberately kept out of component state, storage and logs.
      ref.current.textContent = result.value;
      tid.current = setTimeout(
        conceal,
        Math.min(result.visible_seconds, 12) * 1000,
      );
      set("once");
    } catch (e) {
      if (!ctrl.signal.aborted) {
        conceal();
        message.error(e.message);
      }
    }
  }
  if (!p.options.length) return null;
  return (
    <div className="phone">
      <strong ref={ref} hidden={mode !== "once"} data-contact="once" />
      {mode === "off" ? (
        <Button
          icon={<LockOutlined />}
          size="small"
          onClick={() => set("asking")}
        >
          查看号码
        </Button>
      ) : mode === "once" ? (
        <>
          <small>12 秒内自动隐藏</small>
          <Button size="small" onClick={conceal}>
            立即隐藏
          </Button>
        </>
      ) : (
        <>
          <Select
            aria-label="查看理由"
            value={why}
            placeholder="选择查看理由"
            options={list(cat.contact)}
            onChange={choose}
          />
          <Button
            type="primary"
            disabled={!why}
            loading={mode === "busy"}
            onClick={reveal}
          >
            仅显示一次
          </Button>
          <Button type="text" onClick={conceal}>
            取消
          </Button>
          <small>查看会留痕，切出页面即隐藏</small>
        </>
      )}
    </div>
  );
}
function Facts({ p, cat, save, busy }) {
  const [draft, write] = useState(null);
  const changes = Object.fromEntries(
    Object.entries(draft || {}).filter(([k, v]) => v !== keyOf(k, p.fields[k])),
  );
  return (
    <section>
      <div className="row">
        <h3>报名资料</h3>
        {p.options.length > 0 &&
          (draft ? (
            <div className="tools">
              <Button type="text" onClick={() => write(null)}>
                放弃
              </Button>
              <Button
                type="primary"
                loading={busy}
                disabled={!Object.keys(changes).length}
                onClick={() =>
                  save(
                    "/candidates/" + p.id,
                    { changes },
                    "PATCH",
                    "更正已记录",
                  )
                }
              >
                保存更正
              </Button>
            </div>
          ) : (
            <Button
              type="text"
              icon={<EditOutlined />}
              onClick={() => write({})}
            >
              更正资料
            </Button>
          ))}
      </div>
      <dl className="facts">
        {Object.entries(p.fields).map(([k, v]) => (
          <div key={k}>
            <dt>{cat.labels[k]}</dt>
            <dd>
              {draft ? (
                <Select
                  aria-label={cat.labels[k]}
                  disabled={
                    k === "station_id" &&
                    ["booked", "interviewed"].includes(p.status)
                  }
                  options={choices(cat.fields[k])}
                  value={draft[k] ?? keyOf(k, v)}
                  onChange={(x) => write((d) => ({ ...d, [k]: x }))}
                />
              ) : (
                value(cat, k, v)
              )}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
function Booking({ p, sites, cat, save, busy }) {
  const initial =
    sites.find((s) => s.id === p.station_id && s.slots.length) ||
    sites.find((s) => s.slots.length);
  const [sid, select] = useState(initial?.id);
  const [slot, pick] = useState();
  const [cancel, ask] = useState(false);
  const b = p.booking;
  if (!b && p.status !== "complete") return null;
  const slots =
    sites
      .find((s) => s.id === sid)
      ?.slots.filter(
        (x) => !(b && sid === b.station_id && x.slot_start === b.slot_start),
      ) || [];
  const url = "/bookings" + (b ? "/" + b.id : "");
  return (
    <section>
      <div className="row">
        <h3>{b ? "面试安排" : "预约面试"}</h3>
        <small>可约优先 · 按距离与余量推荐</small>
      </div>
      {b && (
        <div className="row current">
          <b>
            <ClockCircleOutlined /> {cat.stations[b.station_id]} ·{" "}
            {dateTime(b.slot_start)}
          </b>
          <Button size="small" type="text" onClick={() => ask(true)}>
            取消预约
          </Button>
        </div>
      )}
      {cancel ? (
        <div className="tools">
          <span>取消会释放名额，确定继续吗？</span>
          <Button onClick={() => ask(false)}>保留预约</Button>
          <Button
            loading={busy}
            danger
            onClick={() =>
              save(url + "/cancel", {}, "POST", "已取消并退回名额")
            }
          >
            确认取消
          </Button>
        </div>
      ) : (
        <div className="pick">
          <Select
            aria-label="面试站点"
            placeholder="选择站点"
            value={sid}
            onChange={(v) => {
              select(v);
              pick(undefined);
            }}
            options={sites.map((s) => ({
              value: s.id,
              label:
                s.name +
                " · " +
                s.distance_km +
                " km · " +
                (s.open_quota
                  ? "余 " + s.open_quota
                  : s.slots.length
                    ? "可改时段"
                    : "已满"),
              disabled: !s.slots.length,
            }))}
          />
          <Select
            aria-label="面试时段"
            placeholder="选择时段"
            value={slot}
            onChange={pick}
            options={slots.map((s) => ({
              value: s.slot_start,
              label: dateTime(s.slot_start) + " · 余 " + s.remaining,
            }))}
          />
          <Button
            type="primary"
            disabled={!slot || !sid}
            loading={busy}
            onClick={() =>
              save(
                url,
                {
                  ...(!b ? { candidate_id: p.id } : {}),
                  station_id: sid,
                  slot_start: slot,
                },
                b ? "PATCH" : "POST",
                b ? "已改约" : "面试已预约",
              )
            }
          >
            {b ? "确认改约" : "确认面试"}
          </Button>
        </div>
      )}
    </section>
  );
}
function Actions({ p, cat, busy, save }) {
  const [target, pick] = useState(null);
  const [why, set] = useState();
  if (!p.options.length) return <div className="closed">该档案已归档</div>;
  return (
    <section>
      <h3>人工处理</h3>
      {!target ? (
        <div className="tools">
          {p.options
            .filter((x) => x !== "booked" && !(x === "complete" && p.booking))
            .map((x) => (
              <Button danger={x === "rejected"} key={x} onClick={() => pick(x)}>
                {steps[x]}
              </Button>
            ))}
        </div>
      ) : (
        <div className="confirm">
          <p>
            确认将 {p.display_name} 的状态由「{cat.states[p.status]}」改为「
            {cat.states[target]}」？
          </p>
          {p.booking && target !== "interviewed" && (
            <p>此操作会同时取消当前预约。</p>
          )}
          <div className="tools">
            {target === "rejected" && (
              <Select
                aria-label="不合适理由"
                placeholder="请选择理由（必填）"
                value={why}
                options={list(cat.reasons)}
                onChange={set}
              />
            )}
            <Button
              onClick={() => {
                pick(null);
                set(undefined);
              }}
            >
              返回
            </Button>
            <Button
              type="primary"
              danger={target === "rejected"}
              disabled={target === "rejected" && !why}
              loading={busy}
              onClick={() =>
                save(
                  "/candidates/" + p.id + "/status",
                  { status: target, reason: why },
                  "POST",
                  "状态已更新",
                )
              }
            >
              确认变更
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}
function historyLabel(cat, item) {
  const d = item.details;
  switch (item.operation) {
    case "edit":
      return Object.entries(d.changes)
        .map(
          ([k, v]) =>
            cat.labels[k] +
            " " +
            value(cat, k, v.before) +
            " → " +
            value(cat, k, v.after),
        )
        .join("，");
    case "reschedule":
      return "改约至 " + cat.stations[d.station] + " · " + dateTime(d.at);
    case "status":
      return (
        cat.states[d.before] +
        " → " +
        cat.states[d.after] +
        (d.reason ? " · " + d.reason : "")
      );
    case "contact":
      return "查看联系方式 · " + d.reason;
    case "import":
      return "分配至 " + cat.staff[d.owner].label;
    default:
      return "建立档案";
  }
}
function Profile({ p, sites, cat, api, act }) {
  const [busy, set] = useState(false);
  async function save(path, body, method, msg) {
    if (busy) return;
    set(true);
    try {
      await act(path, { revision: p.revision, ...body }, method, msg);
    } finally {
      set(false);
    }
  }
  const props = { cat, p, sites, save, busy };
  return (
    <div className="profile">
      <div className="identity">
        <div className="row">
          <div className="tools">
            <span className={"circle " + p.owner}>
              {p.display_name.slice(-2)}
            </span>
            <h2>{p.display_name}</h2>
            <span className={"status " + tone[p.status]}>
              {cat.states[p.status]}
            </span>
          </div>
          <small>
            {cat.channels[p.source_channel]} · {cat.staff[p.owner].label} 负责
          </small>
        </div>
        <div className="tools contact">
          <b className="tnum">{p.phone_mask}</b>
          <Phone {...props} api={api} />
        </div>
      </div>
      <section>
        <h3>沟通摘要</h3>
        <p>{p.summary}</p>
        <div className="checks">
          {p.checks.map((x) => (
            <span key={x.label} className={x.ok ? "yes" : "wait"}>
              {x.ok ? <CheckCircleFilled /> : <ExclamationCircleFilled />}
              {x.label}
            </span>
          ))}
        </div>
        <small>仅提示资料完整度，录用和归档由专员确认。</small>
      </section>
      <Booking {...props} />
      <Actions {...props} />
      <Facts {...props} />
      <section>
        <div className="row">
          <h3>操作记录</h3>
          <small>最近 25 条 · 版本 {p.revision}</small>
        </div>
        <ol>
          {p.history.map((item, i) => (
            <li key={i}>
              <small>
                {dateTime(item.at)} ·{" "}
                {cat.staff[item.actor]?.label || "样例导入"}
              </small>
              <span>{historyLabel(cat, item)}</span>
            </li>
          ))}
        </ol>
        <small>
          已同意 {p.consent_version} · 保留至{" "}
          {String(p.retention_until).slice(0, 10)}
        </small>
      </section>
    </div>
  );
}
export function Details({ id, cat, api, act, epoch, close, stamp }) {
  const [state, put] = useState(null);
  const [issue, report] = useState("");
  useEffect(() => {
    const ctrl = new AbortController();
    const opts = { signal: ctrl.signal };
    Promise.all([
      api("/candidates/" + id, opts),
      api("/stations?candidate_id=" + id, opts),
    ])
      .then(([p, sites]) => {
        if (!ctrl.signal.aborted) put({ p, sites, epoch });
      })
      .catch((e) => {
        if (!ctrl.signal.aborted) report(e.message);
      });
    return () => ctrl.abort();
  }, [id, api, epoch]);
  return (
    <Drawer
      size={620}
      title="候选人档案"
      open
      onClose={close}
      extra={<small>{stamp}</small>}
    >
      <Watermark
        content={stamp}
        font={{ color: "rgba(16,45,36,.08)", fontSize: 13 }}
      >
        {issue ? (
          <Alert type="error" title={issue} />
        ) : state?.epoch === epoch ? (
          <Profile key={epoch} {...state} cat={cat} api={api} act={act} />
        ) : (
          <Spin />
        )}
      </Watermark>
    </Drawer>
  );
}
