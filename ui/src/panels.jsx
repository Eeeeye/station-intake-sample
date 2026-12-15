import React, { useState, useEffect } from "react";
import {
  App,
  Alert,
  Button,
  Empty,
  InputNumber,
  Modal,
  Progress,
  Segmented,
  Select,
  Table,
  Watermark,
} from "antd";
import {
  LeftOutlined,
  RightOutlined,
  DownloadOutlined,
  CloudUploadOutlined,
  EnvironmentOutlined,
} from "@ant-design/icons";
import { dateTime, daysAfter, shanghai, choices } from "./api";

export function Calendar({ cat, api, tick, show }) {
  const [start, setDay] = useState(cat.day);
  const [length, setLength] = useState(7);
  const [data, receive] = useState([]);
  const [err, report] = useState("");
  useEffect(() => {
    const signal = new AbortController();
    api(
      "/schedule?start=" + start + "&span=" + (length === 1 ? "day" : "week"),
      { signal: signal.signal },
    )
      .then((a) => {
        if (!signal.signal.aborted) {
          receive(a);
          report("");
        }
      })
      .catch((e) => {
        if (!signal.signal.aborted) report(e.message);
      });
    return () => signal.abort();
  }, [api, start, length, tick]);
  return (
    <section className="card">
      <div className="row">
        <div className="tools">
          <Button
            aria-label="上一段"
            icon={<LeftOutlined />}
            onClick={() => setDay(daysAfter(start, -length))}
          />
          <h2>
            {start}
            {length === 7 ? " 至 " + daysAfter(start, 6) : ""}
          </h2>
          <Button
            icon={<RightOutlined />}
            aria-label="下一段"
            onClick={() => setDay(daysAfter(start, length))}
          />
          <Button onClick={() => setDay(cat.day)}>今天</Button>
        </div>
        <Segmented
          value={length}
          onChange={setLength}
          options={[
            { label: "日视图", value: 1 },
            { label: "周视图", value: 7 },
          ]}
        />
      </div>
      {err ? (
        <Alert type="error" title={err} />
      ) : (
        <div className={"calendar " + (length === 7 ? "week" : "day")}>
          {Array.from({ length }, (_, i) => {
            const day = daysAfter(start, i);
            const items = data.filter((d) =>
              shanghai(d.slot_start).startsWith(day),
            );
            return (
              <section className={day === cat.day ? "today" : ""} key={day}>
                <button
                  className="date"
                  onClick={() => {
                    setDay(day);
                    setLength(1);
                  }}
                >
                  <small>
                    星期{"日一二三四五六"[new Date(day).getUTCDay()]}
                  </small>
                  <b>{day.slice(5).replace("-", " / ")}</b>
                </button>
                {items.map((item) => (
                  <button
                    key={item.id}
                    className="event"
                    onClick={() => show(item.candidate_id)}
                  >
                    <b>
                      {dateTime(item.slot_start).slice(-5)}{" "}
                      {item.status === "done" ? "已面试" : ""}
                    </b>
                    <span>{item.name}</span>
                    <small>
                      {cat.stations[item.station_id]} ·{" "}
                      {cat.staff[item.owner].label}
                    </small>
                  </button>
                ))}
                {!items.length && <small className="muted">无预约</small>}
              </section>
            );
          })}
        </div>
      )}
    </section>
  );
}
export function Capacity({ cat, sites, act }) {
  const [draft, change] = useState({});
  return (
    <div className="siteGrid">
      {sites.map((r) => (
        <article className="card" key={r.id}>
          <div className="row">
            <h2>
              <EnvironmentOutlined /> {r.name}
            </h2>
            <small>
              {r.id} · {cat.staff[r.owner].label} 负责
            </small>
          </div>
          <div className="balance">
            <span>剩余名额</span>
            <b>{r.open_quota}</b>
            <span> / {r.capacity}</span>
          </div>
          <Progress
            percent={r.capacity ? (100 * r.used) / r.capacity : 0}
            showInfo={false}
            strokeColor="#287364"
          />
          <div className="row">
            <small>已占用 {r.used}</small>
            <small>
              {r.slots.length
                ? "最早可约 " + dateTime(r.slots[0].slot_start)
                : "无可约时段"}
            </small>
          </div>
          {cat.self === "lead" && (
            <div className="tools manage">
              <label htmlFor={"quota-" + r.id}>总名额</label>
              <InputNumber
                id={"quota-" + r.id}
                aria-label={r.name + "总名额"}
                min={r.used}
                max={250}
                precision={0}
                value={draft[r.id] ?? r.capacity}
                onChange={(x) => change((d) => ({ ...d, [r.id]: x }))}
              />
              <Button
                disabled={draft[r.id] == null || draft[r.id] === r.capacity}
                onClick={async () => {
                  const data = await act(
                    "/stations/" + r.id,
                    { expected: r.capacity, capacity: draft[r.id] },
                    "PATCH",
                    "名额已更新",
                  );
                  if (data) change((d) => ({ ...d, [r.id]: null }));
                }}
              >
                更新名额
              </Button>
            </div>
          )}
        </article>
      ))}
    </div>
  );
}
export function Events({ api, tick }) {
  const [snapshot, set] = useState(null);
  const [error, report] = useState("");
  useEffect(() => {
    let current = true;
    api("/events")
      .then((x) => {
        if (current) {
          set(x);
          report("");
        }
      })
      .catch((e) => {
        if (current) report(e.message);
      });
    return () => {
      current = false;
    };
  }, [tick, api]);
  if (error) return <Alert type="error" title={error} />;
  if (!snapshot) return null;
  return (
    <>
      <div className="counters">
        {Object.entries({
          total: "累计写入",
          delivered: "已送达",
          received: "接收端去重后",
          retried: "触发过重试",
        }).map(([key, label]) => (
          <div className="summaryBox" key={key}>
            <p>{label}</p>
            <b>{snapshot[key]}</b>
          </div>
        ))}
      </div>
      <article className="card">
        <div className="row">
          <h2>最近推送</h2>
          <span className="note">本地模拟接收端 · 按事件编号去重</span>
        </div>
        <Table
          pagination={{
            pageSize: 10,
            hideOnSinglePage: true,
            showSizeChanger: false,
          }}
          dataSource={snapshot.recent}
          rowKey="seq"
          columns={[
            { title: "序号", dataIndex: "seq" },
            { title: "事件", dataIndex: "event" },
            { title: "尝试次数", dataIndex: "attempts" },
            {
              title: "送达时间",
              render: (_, r) =>
                r.delivered_at ? dateTime(r.delivered_at) : "等待发送",
            },
          ]}
        />
      </article>
    </>
  );
}

export function Upload({ api, cat, act, close, stamp }) {
  const { message } = App.useApp();
  const [file, pick] = useState(null);
  const [rule, choose] = useState("round_robin");
  const [working, set] = useState(false);
  const [report, done] = useState(null);
  function download(ext) {
    api("/leads/example/" + ext, { download: true }).catch((e) =>
      message.error(e.message),
    );
  }
  async function submit() {
    if (!file || working) return;
    const ext = file.name.toLowerCase().split(".").at(-1);
    if (file.size > 650000 || !["csv", "xlsx"].includes(ext)) {
      message.error("请选择小于 650 KB 的 CSV 或 XLSX 文件。");
      return;
    }
    try {
      set(true);
      const bytes = new Uint8Array(await file.arrayBuffer());
      let data = "";
      for (let j = 0; j < bytes.length; j += 8192)
        data += String.fromCharCode(...bytes.subarray(j, j + 8192));
      const result = await act(
        "/leads/import",
        { route: rule, format: ext, content_base64: btoa(data) },
        "POST",
        "导入完成",
      );
      if (result) done(result);
    } catch {
      message.error("文件读取失败，未继续导入。");
    } finally {
      set(false);
    }
  }
  return (
    <Modal open title="导入线索" onCancel={close} footer={null} width={530}>
      <Watermark content={stamp} font={{ color: "rgba(20,45,40,.08)" }}>
        {report ? (
          <section className="report">
            <h2>新增 {report.inserted} 条</h2>
            <p>
              共读取 {report.received} 条，跳过 {report.duplicates} 条重复线索。
            </p>
            <div className="tools">
              {Object.entries(report.assigned).map(([key, n]) => (
                <span className="status green" key={key}>
                  {cat.staff[key].label} {n} 条
                </span>
              ))}
            </div>
            <Button type="primary" onClick={close}>
              返回列表
            </Button>
          </section>
        ) : (
          <div className="import">
            <p>
              仅限下方的本地合成表格，按联系方式令牌去重。请勿上传真实资料。
            </p>
            <div className="tools">
              {["csv", "xlsx"].map((x) => (
                <Button
                  key={x}
                  icon={<DownloadOutlined />}
                  onClick={() => download(x)}
                >
                  {x.toUpperCase()} 样表
                </Button>
              ))}
            </div>
            <label className="file">
              <CloudUploadOutlined />
              <b>{file ? "已选择一个文件" : "点击选择表格"}</b>
              <small>CSV 或 XLSX · 至多 200 行</small>
              <input
                type="file"
                aria-label="选择表格"
                accept=".csv,.xlsx"
                onChange={(e) => pick(e.target.files[0])}
              />
            </label>
            <h4>分配方式</h4>
            <Select
              aria-label="分配规则"
              options={choices({
                round_robin: "依序轮流分配",
                station: "按意向站点",
                area: "按意向区域",
              })}
              value={rule}
              onChange={choose}
            />
            <Button
              block
              loading={working}
              disabled={!file}
              type="primary"
              onClick={submit}
            >
              确认导入
            </Button>
          </div>
        )}
      </Watermark>
    </Modal>
  );
}
