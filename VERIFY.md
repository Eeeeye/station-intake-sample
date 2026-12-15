# 验收记录

2026-12-15 在本机 Linux ARM64 容器中验证。Compose 启动全新数据库，后端 15 个用例通过，随后 Chromium 走查页面通过。日期、UUID、执行耗时和分配到最后名额的具体人选会变。名额、版本、去重与事件数量是固定断言。

## 执行

```sh
sh verify.sh
```

脚本创建独立的项目名，使用临时端口。浏览器通过应用容器的回环地址操作合成资料。数据库测试另建随机模式，结束时只删除该测试模式。若只验证接口，或只复跑并发验收，可在已启动的演示项目中分别执行以下命令。

```sh
docker compose exec -T intake python -m unittest discover -v
docker compose exec -T intake python -m unittest -v tests.test_contract.Contracts.test_08_throughput
```

[接口测试与压测脚本](tests/test_contract.py) · [浏览器脚本](tools/browser.cjs) · [本轮结果摘录](evidence/checks.txt)

| 检查 | 输入 | 期望与实测 |
|---|---|---|
| 接口与权限 01、07 | 未登录、重复筛选项、跨专员访问、未给查看理由 | 拒绝，错误体只有 `code` 和 `message`。成功读取样例号码时记录理由，审计中无明文号码 |
| 导入 02–04 | 百行 CSV、XLSX、JSON 及错误行 | 首批 90，重复 10，轮询各 30。第二批新增 0。按区域、站点分配分别测试，坏行整批回退 |
| 状态 05、06、15 | 八态两两组合，含自环与终态 | 独立规则表检验 64 对，再通过 64 次 HTTP 目标操作检查实际状态与版本，非法变更无副作用 |
| 竞争名额 08 | 50 个独立 HTTP 客户端同时抢 D4 的 5 个名额 | 5 个成功、45 个 409。站点占用、时段占用、有效预约、已预约人数、预约创建事件均为 5 |
| 改约与重复操作 09、12、13 | 跨站满额、原站满额改时段、旧版本取消、8 次并发重复预约 | 失败保留旧位，原站换时间只占一个名额，重复预约 1 成功、7 冲突 |
| 推送 10、14 | 接收后模拟首次回执丢失、再次投递、签名不符、归档 | 6 条送达、6 条唯一接收、1 条发生重试。错误签名返回 401。归档后释放占用、停止号码读取 |
| 推荐 11 | 合成街道坐标与站点余量 | 可约优先，距离升序，余量降序，站点编号打破同分。时段按时间升序 |
| 页面 | 全新演示的 10 条记录，使用主管与专员两种权限 | 水印、号码遮盖、查看与归档理由、12 秒清除、编辑留痕、预约及取消、日周切换、导入和名额更新均通过 |

## 接口约定

`/api/v1` 下的 [OpenAPI JSON](openapi.json) 记录 19 个 HTTP 操作。以下操作仅针对本机样例。模拟登录需 `X-Demo: synthetic` 头及 `{"account":"lead"}`，返回的短期令牌按 Bearer 方式放入请求头。可选账号为 `lead`、`a`、`b`、`c`。接口返回带时区时间戳，页面和日程边界统一按 UTC+8。

| 操作 | 要点 |
|---|---|
| `POST /leads`、`POST /leads/import` | 传 `route` 和 `rows`，或 `route`、`format` 与 `content_base64`。规则为 `station`、`area`、`round_robin`。同一事务中插入新令牌，重复不消耗轮次 |
| `GET /candidates`、`GET /candidates/{id}` | 站点、状态、来源和负责人可筛选。详情含合成令牌、当前可操作项、版本与最近 25 次操作。列表只给掩码 |
| `PATCH /candidates/{id}` | 传 `revision` 与 `changes`。值取自 `GET /catalog` 的字段字典。车辆值采用 `yes/no/unknown`，写库时转为布尔值或空值 |
| `POST /candidates/{id}/status` | 变更需当前版本。拒绝必须选择 `reason`。从待预约到已预约、已预约到待预约使用预约和取消接口 |
| `POST /vault/detokenize` | 仅受权角色可凭 `token` 和 `reason` 短暂查看。响应不缓存。页面不把号码放入组件状态或浏览器存储 |
| `GET /stations?candidate_id=…` | 返回推荐、距离与可约时段。切换意向时以实际预约站点为准。主管用 `PATCH /stations/{id}` 配合 `expected` 调整总量 |
| `POST /bookings`、`PATCH /bookings/{id}`、`POST /bookings/{id}/cancel` | 先锁定候选人，涉及多个站点时按编号加锁。仅在余量充足时增加占用。改约先占新位再释放旧位，任何一步失败均回滚 |
| `GET /schedule` | `start` 为本地日期，`span` 为 `day` 或 `week`。已面试保留历史时段。面试后转跟进或归档为不合适会释放招聘名额 |
| `GET /events`、`POST /mock/events` | 事件和业务变化同事务入库。接收器检查签名和时间窗，按唯一事件编号去重。事件体仅含编号、版本、状态和类型 |

### 事件验证

`candidate.created` 记录首次导入，已完整的资料另写 `candidate.completed`。修改、确认已面试、录用及归档写 `candidate.updated`，转人工写 `handoff.requested`。预约与取消分别写 `booking.created` 和 `booking.cancelled`。改约在同一事务里写取消旧预约、新建预约、更新候选人三条事件。

本机发送端以时间戳的 ASCII 字节、一个英文句点、原始 JSON 字节依次拼接，计算 HMAC-SHA256。`X-Sent-At` 为秒级时间戳，`X-Signature` 为 `sha256=` 加十六进制摘要。失败重试延迟从 1 秒开始，最大 60 秒。接收端按事件编号去重，重试沿用同一事件编号。测试通过模拟丢失第一次确认来复现重复投递。
