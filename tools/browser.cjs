// End-to-end smoke test. Only targets a freshly seeded, disposable local demo.
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const port = Number(process.env.INTAKE_PORT || 8143);
assert(Number.isSafeInteger(port) && port >= 1024 && port < 65536);
const origin = "http://127.0.0.1:" + port;
async function run() {
  const b = await chromium.launch({
    headless: true,
    executablePath: process.env.CHROME_BIN || undefined,
  });
  try {
    const p = await b.newPage({
      viewport: { width: 1440, height: 1040 },
      locale: "zh-CN",
      timezoneId: "Asia/Shanghai",
      serviceWorkers: "block",
      acceptDownloads: true,
    });
    p.setDefaultTimeout(7500);
    const warnings = [];
    let reads = 0;
    await p.route("**/*", (route) => {
      const u = new URL(route.request().url());
      if (u.origin === origin || ["blob:", "data:"].includes(u.protocol))
        return route.continue();
      warnings.push("off-site request");
      return route.abort();
    });
    p.on("pageerror", () => warnings.push("uncaught exception"));
    p.on("console", (msg) => {
      if (msg.type() === "error") warnings.push("console error");
    });
    p.on("response", (response) => {
      if (!response.ok())
        warnings.push(
          response.status() + " " + new URL(response.url()).pathname,
        );
      if (response.url().endsWith("/vault/detokenize")) {
        reads++;
        if (response.headers()["cache-control"] !== "no-store")
          warnings.push("missing no-store");
      }
    });
    const q = (s) => p.locator(s);
    const button = (text) =>
      q("button:visible").filter({
        hasText: new RegExp("^" + [...text].join("\\s*") + "$"),
      });
    const click = (text) => button(text).click();
    const label = (text) => p.getByLabel(text, { exact: true });
    async function choose(field, filter = /./) {
      await label(field).click();
      await q(
        ".ant-select-dropdown:visible .ant-select-item-option:not(.ant-select-item-option-disabled)",
      )
        .filter({ hasText: filter })
        .first()
        .click();
      await q(".ant-select-dropdown:visible")
        .first()
        .waitFor({ state: "hidden" });
    }
    const waitText = async (selector, frag) => {
      await q(selector).filter({ hasText: frag }).first().waitFor();
    };
    async function maskCheck() {
      assert(!/120255501[0-9]{2}/.test(await q("body").innerText()));
      assert(
        await p.evaluate(
          () => localStorage.length === 0 && sessionStorage.length === 0,
        ),
      );
      assert.deepEqual(await p.context().cookies(), []);
    }
    async function shot(name) {
      await p.waitForTimeout(440);
      await maskCheck();
      assert((await q('div[style*="data:image"]').count()) >= 1);
      assert(
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
      if (process.env.SHOTS)
        await p.screenshot({
          path: path.join(process.env.SHOTS, name + ".png"),
        });
    }
    await p.goto(origin + "/");
    await waitText(".summaryBox", "全部线索");
    assert.equal(
      await q(".summaryBox b").first().innerText(),
      "10",
      "test needs a fresh demo",
    );
    assert.equal(await q(".who").count(), 8);
    assert.match(await q("tbody").innerText(), /120\*{4}01\d\d/);
    await shot("workbench");
    await label("搜索").fill("0190");
    await waitText(".who", "样例 90");
    assert.equal(await q(".who").count(), 1);
    await q(".who").click();
    await waitText(".profile h2", "样例 90");
    await shot("profile");
    await click("标记不合适");
    assert(await button("确认变更").isDisabled());
    await choose("不合适理由", "时间无法协调");
    assert(await button("确认变更").isEnabled());
    await click("返回");
    await click("查看号码");
    assert(await button("仅显示一次").isDisabled());
    assert.equal(reads, 0);
    await choose("查看理由", "回复咨询");
    await click("仅显示一次");
    await q("[data-contact]:visible").waitFor();
    assert(/^12025550190$/.test(await q("[data-contact]").textContent()));
    assert.equal(reads, 1);
    await p.evaluate(() => window.dispatchEvent(new Event("blur")));
    await button("查看号码").waitFor();
    assert.equal(await q("[data-contact]").textContent(), "");
    await maskCheck();
    await click("查看号码");
    await choose("查看理由", "确认面试时间");
    await click("仅显示一次");
    await q("[data-contact]:visible").waitFor();
    await button("查看号码").waitFor({ timeout: 15300 });
    assert.equal(reads, 2);
    assert.equal(await q("[data-contact]").textContent(), "");
    await maskCheck();
    console.log(
      "Masks, watermark, required reasons, vault, tab blur, timed purge, empty web storage passed",
    );
    await click("更正资料");
    await choose("工作方式", "兼职");
    await click("保存更正");
    await waitText(".profile li", "全职 → 兼职");
    assert.equal(
      await q(".profile li").filter({ hasText: "查看联系方式" }).count(),
      2,
    );
    await choose("面试时段");
    await click("确认面试");
    await button("确认改约").waitFor();
    await choose("面试站点", "新港站");
    await choose("面试时段");
    await click("确认改约");
    await waitText(".profile li", "改约至 新港站");
    await waitText(".current", "新港站");
    await click("取消预约");
    await click("确认取消");
    await button("确认面试").waitFor();
    await click("转人工跟进");
    await click("确认变更");
    await waitText(".identity .status", "人工跟进");
    await click("标记不合适");
    assert(await button("确认变更").isDisabled());
    await choose("不合适理由", "已另有安排");
    await click("确认变更");
    await waitText(".profile li", "已另有安排");
    assert.equal(await button("查看号码").count(), 0);
    await q(".ant-drawer-close").click();
    await waitText("tbody", "不合适");
    console.log(
      "Change history, book, reschedule, cancel, human follow-up and archive passed",
    );
    await click("面试日程");
    await q(".event").first().waitFor();
    assert.equal(await q(".calendar .event").count(), 3);
    await shot("calendar");
    await q(".calendar section")
      .filter({ has: q(".event") })
      .first()
      .locator(".date")
      .click();
    await q(".calendar.day .event").first().waitFor();
    await click("站点名额");
    await label("新港站总名额").fill("7");
    await q("article")
      .filter({ hasText: "新港站" })
      .getByText("更新名额")
      .click();
    await waitText(".balance", "/ 7");
    await shot("quota");
    console.log("Week, day, quota edit passed");
    await click("我的候选人");
    await click("导入线索");
    for (const kind of ["CSV", "XLSX"]) {
      const [download] = await Promise.all([
        p.waitForEvent("download"),
        click(kind + " 样表"),
      ]);
      assert.equal(download.suggestedFilename(), "leads." + kind.toLowerCase());
      assert(fs.statSync(await download.path()).size > 1000);
    }
    await q("input[type=file]").setInputFiles(
      path.resolve(__dirname, "../examples/leads.csv"),
    );
    await click("确认导入");
    await waitText(".report", "新增 90 条");
    assert.equal(
      await q(".report .status").filter({ hasText: "30 条" }).count(),
      3,
    );
    await shot("batch");
    await click("返回列表");
    await waitText(".summaryBox b", "100");
    await click("事件记录");
    await waitText("article", "最近推送");
    await choose("切换身份", "青禾");
    await waitText(".summaryBox", "仅显示本人");
    assert.equal(await q("nav button").count(), 3);
    assert.equal(await button("导入线索").count(), 0);
    assert.equal(
      await q("tbody")
        .filter({ hasText: /松果|星野/ })
        .count(),
      0,
    );
    await p.setViewportSize({ width: 1280, height: 800 });
    await shot("specialist");
    await click("站点名额");
    await q("article").first().waitFor();
    assert.equal(await button("更新名额").count(), 0);
    assert.deepEqual(warnings, []);
    console.log(
      "CSV/XLSX downloads, CSV import, event panel, role change passed",
    );
    console.log("Local workflow passed without page errors");
  } finally {
    await b.close();
  }
}
run().catch((e) => {
  console.error(e.message.slice(0, 450));
  process.exitCode = 1;
});
