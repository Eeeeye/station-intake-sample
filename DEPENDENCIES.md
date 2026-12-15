# 依赖与许可范围

这是对锁定的应用包元数据所做的核查。构建不会安装浏览器测试工具。操作系统、容器运行时、数据库服务器、基础镜像及语言运行时独立管理。未进行完整镜像的法律许可审计。

| 组件 | 版本或来源 | 声明 |
| --- | --- | --- |
| FastAPI、Pydantic、Valkey Python 客户端及其他 MIT 组件 | [Python 版本清单](requirements.txt) | MIT |
| asyncpg、opentelemetry-api | 0.32.0、1.46.1 | Apache-2.0 |
| Starlette、Uvicorn、Click、idna | 见版本清单 | BSD-3-Clause |
| XlsxWriter | 3.3.6 | BSD-2-Clause |
| React、React DOM、Ant Design、图标、dayjs 与 esbuild | [npm 锁文件](ui/package-lock.json) | MIT |
| PostgreSQL、pgvector | PostgreSQL 16 及其扩展 | PostgreSQL License |
| Valkey | 7.2 | BSD-3-Clause |
| Python 兼容包 `typing_extensions` | 4.16.0 | **PSF-2.0** |

若组织将许可严格限定为 MIT、Apache-2.0、BSD 与 PostgreSQL，须先确认 Python 兼容包例外。FastAPI 0.168.1、Pydantic 2.14.4 及相关包声明了 `typing_extensions` 依赖。在当前锁定版本中未发现声明 GPL 或 AGPL 的直接或传递 Python、npm 应用包。以上不涵盖 Linux 基础镜像中的系统软件。

复核锁文件可运行以下命令。

```sh
docker compose exec -T intake python - <<'PY'
from importlib.metadata import distributions
for p in sorted(distributions(), key=lambda p:p.name.lower()):
    tag = p.metadata.get("License-Expression") or p.metadata.get("License") or "unknown"
    print(p.name, p.version, tag.splitlines()[0])
PY
node -e 'for(const [k,v] of Object.entries(require("./ui/package-lock.json").packages))if(k)console.log(k,v.version,v.license)'
```

本仓库只包含源代码和演示证据。第三方库由包管理器在构建时下载，依其各自许可使用。

## 独立浏览器验证

[测试锁文件](qa/package-lock.json)中的 Playwright 和 playwright-core 为 Apache-2.0，fsevents 是 MIT 的可选依赖。测试用浏览器和基础镜像仅在单独的检查容器中运行。复核 Python 兼容包声明可查阅 [typing-extensions 4.16.0](https://pypi.org/project/typing-extensions/4.16.0/)。样表号码取自 [NANPA 的 555 虚构号段](https://www.nanpa.com/numbering/555-line-numbers)。
