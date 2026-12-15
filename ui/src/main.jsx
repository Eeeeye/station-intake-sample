import React, { useEffect, useState, useMemo, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  App,
  Alert,
  Avatar,
  Button,
  ConfigProvider,
  Empty,
  Input,
  Select,
  Spin,
  Table,
  Watermark,
} from "antd";
import zhCN from "antd/locale/zh_CN";
import {
  TeamOutlined,
  CalendarOutlined,
  EnvironmentOutlined,
  ThunderboltOutlined,
  ReloadOutlined,
  ImportOutlined,
  SearchOutlined,
  RightOutlined,
  SwapOutlined,
} from "@ant-design/icons";
import { request, choices, dateTime, tone } from "./api";
import { Details } from "./details";
import { Calendar, Capacity, Events, Upload } from "./panels";
import "./theme.css";

const nav = [
  ["people", "我的候选人", TeamOutlined],
  ["calendar", "面试日程", CalendarOutlined],
  ["sites", "站点名额", EnvironmentOutlined],
  ["events", "事件记录", ThunderboltOutlined],
];
function Toolbar({ cat, filters, change }) {
  const pick = (key, label, options) => (
    <Select
      key={key}
      allowClear
      placeholder={label}
      aria-label={label}
      value={filters[key]}
      onChange={(val) => change(key, val)}
      options={choices(options)}
    />
  );
  return (
    <div className="filters">
      <Input
        allowClear
        prefix={<SearchOutlined />}
        placeholder="搜索编号或手机尾号"
        aria-label="搜索"
        value={filters.q || ""}
        maxLength={16}
        onChange={(e) => change("q", e.target.value)}
      />
      {pick("station_id", "意向站点", cat.stations)}
      {pick("source_channel", "线索来源", cat.channels)}
      {cat.self === "lead" &&
        pick(
          "owner",
          "负责专员",
          Object.fromEntries(
            Object.entries(cat.staff)
              .filter(([k]) => k !== "lead")
              .map(([k, v]) => [k, v.label]),
          ),
        )}
      {pick("status", "报名状态", cat.states)}
      <Button type="text" onClick={() => change()}>
        重置
      </Button>
    </div>
  );
}
function People({ rows, cat, sites, show }) {
  const [filters, set] = useState({});
  function change(k, v) {
    set((a) => (k ? { ...a, [k]: v } : {}));
  }
  const match = rows.filter((r) =>
    Object.entries(filters).every(([k, v]) => {
      if (!v) return true;
      if (k === "q")
        return (
          r.display_name.includes(v.trim()) ||
          r.phone_mask.slice(-4).includes(v.trim())
        );
      return r[k] === v;
    }),
  );
  const counts = [
    ["complete", "待预约", "资料齐全，等候选时段"],
    ["booked", "已预约", "已占用站点名额"],
    ["handoff", "待人工跟进", "需要专员继续沟通"],
  ];
  const columns = [
    {
      title: "候选人",
      key: "name",
      width: 182,
      render: (_, r) => (
        <button className="who" onClick={() => show(r.id)}>
          <span className={"circle " + r.owner}>
            {r.display_name.slice(-2)}
          </span>
          <div>
            <b>{r.display_name}</b>
            <small>{r.phone_mask}</small>
          </div>
        </button>
      ),
    },
    {
      title: "报名状态",
      key: "phase",
      width: 116,
      render: (_, r) => (
        <span className={"status " + tone[r.status]}>
          {cat.states[r.status]}
        </span>
      ),
    },
    {
      title: "意向站点",
      key: "site",
      width: 136,
      render: (_, r) => (
        <div>
          <b>{cat.stations[r.station_id]}</b>
          <small>{r.area_text}</small>
        </div>
      ),
    },
    {
      title: "到岗意向",
      key: "intention",
      width: 112,
      render: (_, r) => (
        <span className={"intent " + r.intent}>
          <i />
          <i />
          <i />
          {cat.intent[r.intent]}
        </span>
      ),
    },
    {
      title: "来源",
      key: "source",
      width: 105,
      render: (_, r) => cat.channels[r.source_channel],
    },
    {
      title: "负责人",
      key: "owner",
      width: 92,
      render: (_, r) => cat.staff[r.owner].label,
    },
    {
      title: "面试时间",
      key: "when",
      width: 123,
      render: (_, r) => <span className="tnum">{dateTime(r.slot_start)}</span>,
    },
    {
      title: "",
      key: "action",
      width: 78,
      render: (_, r) => (
        <Button
          type="link"
          aria-label={"打开" + r.display_name}
          onClick={() => show(r.id)}
        >
          查看
          <RightOutlined />
        </Button>
      ),
    },
  ];
  return (
    <>
      <div className="counters">
        <button
          className={
            "summaryBox emerald " + (!filters.status ? "selected" : "")
          }
          onClick={() => change("status", undefined)}
        >
          <div>全部线索</div>
          <b>{rows.length}</b>
          <small>
            {cat.self === "lead" ? "全组候选人" : "仅显示本人负责的候选人"}
          </small>
        </button>
        {counts.map(([key, title, note]) => (
          <button
            key={key}
            className={
              "summaryBox " +
              tone[key] +
              (filters.status === key ? " selected" : "")
            }
            onClick={() =>
              change("status", filters.status === key ? undefined : key)
            }
          >
            <div>{title}</div>
            <b>{rows.filter((x) => x.status === key).length}</b>
            <small>{note}</small>
          </button>
        ))}
      </div>
      <section className="card">
        <div className="row">
          <h2>
            候选人列表 <small>{match.length} 人</small>
          </h2>
          <span className="note">按最近更新排序</span>
        </div>
        <Toolbar cat={cat} filters={filters} change={change} />
        <Table
          rowKey="id"
          className="people"
          columns={columns}
          dataSource={match}
          scroll={{ x: 946 }}
          locale={{
            emptyText: (
              <Empty
                description="暂无匹配记录"
                image={Empty.PRESENTED_IMAGE_SIMPLE}
              />
            ),
          }}
          pagination={{
            pageSize: 8,
            showSizeChanger: false,
            hideOnSinglePage: true,
            showTotal: (n) => "共 " + n + " 人",
          }}
        />
      </section>
    </>
  );
}

function Workbench({ account, change }) {
  const [snap, refresh] = useState(null);
  const [notice, report] = useState("");
  const [page, navigate] = useState("people");
  const [current, show] = useState(null);
  const [upload, setUpload] = useState(false);
  const [loading, setLoading] = useState(false);
  const [tick, setTick] = useState(0);
  const { message } = App.useApp();
  const active = useRef(true);
  const auth = useRef("");
  const version = useRef(0);
  const [drawerEpoch, updateDrawer] = useState(0);
  const api = useMemo(
    () => (path, opts) => request(path, { ...opts, token: auth.current }),
    [],
  );
  async function load() {
    const v = ++version.current;
    setLoading(true);
    report("");
    try {
      if (!auth.current)
        auth.current = (
          await request("/mock/staff", { body: { account } })
        ).access_token;
      const [cat, rows, sites] = await Promise.all([
        api("/catalog"),
        api("/candidates"),
        api("/stations"),
      ]);
      if (v === version.current && active.current) {
        refresh({ cat, rows, sites });
        setTick((x) => x + 1);
      }
    } catch (e) {
      if (active.current) {
        report(e.message);
        auth.current = "";
      }
    } finally {
      if (active.current && v === version.current) setLoading(false);
    }
  }
  useEffect(() => {
    load();
    return () => {
      active.current = false;
      auth.current = "";
    };
  }, []);
  async function act(path, body, method = "POST", done = "已保存") {
    try {
      const result = await api(path, { body, method });
      if (!active.current) return null;
      message.success(done);
      await load();
      updateDrawer((x) => x + 1);
      return result;
    } catch (e) {
      message.error(e.message);
      await load();
      updateDrawer((x) => x + 1);
      return null;
    }
  }
  if (!snap)
    return notice ? (
      <Alert
        type="error"
        title={notice}
        action={<Button onClick={load}>重试</Button>}
      />
    ) : (
      <div className="loading">
        <Spin />
        正在加载本机样例
      </div>
    );
  const { cat, rows, sites } = snap;
  const actor = cat.staff[account];
  const stamp = actor.label + " · " + actor.code + " · " + cat.day;
  const menu = nav.filter((x) => x[0] !== "events" || account === "lead");
  const props = { cat, rows, sites, tick, api, act, show, stamp };
  return (
    <div className="workspace">
      <aside>
        <div className="brand">
          <img src="/assets/mark.svg" alt="" />
          到站<span>招聘</span>
        </div>
        <div className="label">工作台</div>
        <nav>
          {menu.map(([key, label, I]) => (
            <button
              key={key}
              aria-current={page === key ? "page" : undefined}
              onClick={() => navigate(key)}
            >
              <I />
              {label}
            </button>
          ))}
        </nav>
        <div className="sideFoot">
          <span className="lamp" />
          本地演示
          <br />
          <small>仅使用合成资料</small>
        </div>
      </aside>
      <main>
        <header>
          <span>
            招聘工作台 <RightOutlined /> {menu.find((x) => x[0] === page)[1]}
          </span>
          <div className="account">
            <span className="note">{cat.day}</span>
            <i />
            <Avatar size={32}>{actor.label.at(-1)}</Avatar>
            <Select
              aria-label="切换身份"
              value={account}
              options={Object.entries(cat.staff).map(([k, r]) => ({
                value: k,
                label: r.label + " · " + r.code,
              }))}
              variant="borderless"
              suffixIcon={<SwapOutlined />}
              onChange={change}
            />
          </div>
        </header>
        <Watermark
          content={stamp}
          font={{ color: "rgba(30,61,53,0.078)", fontSize: 13 }}
          gap={[103, 92]}
        >
          <div className="content">
            <div className="row intro">
              <div>
                <h1>{menu.find((x) => x[0] === page)[1]}</h1>
                <p>
                  {
                    {
                      people: "核对资料、安排到站时间，或交给专员继续跟进。",
                      calendar: "按北京时间查看预约及已完成的面试。",
                      sites: "查看站点剩余名额与可预约时段。",
                      events: "对照推送记录和本站接收回执。",
                    }[page]
                  }
                </p>
              </div>
              <div className="tools">
                <Button
                  icon={<ReloadOutlined />}
                  loading={loading}
                  onClick={load}
                >
                  刷新
                </Button>
                {account === "lead" && page === "people" && (
                  <Button
                    type="primary"
                    icon={<ImportOutlined />}
                    onClick={() => setUpload(true)}
                  >
                    导入线索
                  </Button>
                )}
              </div>
            </div>
            {notice && <Alert type="error" title={notice} />}
            {page === "people" && <People {...props} />}
            {page === "calendar" && <Calendar {...props} />}
            {page === "sites" && <Capacity {...props} />}
            {page === "events" && <Events {...props} />}
            <footer>
              {stamp} <span>仅演示预约流程，录用和归档均由专员确认</span>
            </footer>
          </div>
        </Watermark>
      </main>
      {current && (
        <Details
          key={current}
          {...props}
          id={current}
          epoch={drawerEpoch}
          close={() => show(null)}
        />
      )}
      {upload && <Upload {...props} close={() => setUpload(false)} />}
    </div>
  );
}
const theme = {
  token: {
    colorPrimary: "#116456",
    colorInfo: "#116456",
    colorText: "#173630",
    colorTextSecondary: "#647575",
    colorBorder: "#dbe3de",
    colorBgLayout: "#f5f7f6",
    fontFamily:
      '-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif',
    borderRadius: 9,
    controlHeight: 36,
    boxShadowSecondary: "0 9px 45px #102d2622",
  },
  components: {
    Table: {
      headerBg: "#f6f8f7",
      headerColor: "#61736b",
      cellPaddingBlock: 13,
    },
    Drawer: { footerPaddingBlock: 14 },
  },
};
function Page() {
  const [who, set] = useState("lead");
  return (
    <ConfigProvider locale={zhCN} theme={theme}>
      <App>
        <Workbench key={who} account={who} change={set} />
      </App>
    </ConfigProvider>
  );
}
createRoot(document.getElementById("root")).render(<Page />);
