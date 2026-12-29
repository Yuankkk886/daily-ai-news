# 每日国际 AI 新闻

每天整理一期国际 AI 领域重要新闻，做成可按日期翻看、按分类筛选的静态网页。
关注新模型、AI 产品、开发者工具、重要研究、芯片与算力、主要 AI 公司动态，
以及对写代码和做研究有实际影响的变化。

编辑原则：来源多样，主动跳出信息茧房；重要或有争议的宣称要交叉核对；
区分事实、宣称与观点；未验证的内容标注待验证；语气中肯，不夸张。

## 功能

- 按日期展示简报：今日要点、今日最值得关注、新闻卡片
  （分类、标题、摘要、为什么重要、来源链接）
- 分类筛选；上一期 / 下一期与日期下拉切换往期
- 无构建依赖的静态站（HTML + CSS + JS），GitHub Pages 可直接部署
- 手动发布脚本：校验简报 JSON 并按日期写入数据文件（同日期整期替换）
- 自动采集脚本：多地区 / 多语言 / 多类型来源搜索，LLM 交叉核对后生成简报
- GitHub Actions：每日定时采集并提交数据；自动部署 GitHub Pages

仓库内含两期种子数据（2026-12-28、2026-12-29），可直接预览效果。

## 目录结构

```
.
├── index.html                  # 静态站入口
├── assets/
│   ├── style.css
│   └── app.js                  # 读取 data/briefings.json 并渲染
├── data/
│   └── briefings.json          # 全部期次数据（按日期从新到旧）
├── examples/
│   └── briefing.example.json   # 手动发布一期的格式示例
├── scripts/
│   ├── publish_briefing.py     # 校验 + 按日期 upsert 一期简报
│   └── collect_news.py         # 搜索 + LLM 生成简报并发布
├── tests/                      # 单元测试（mock，不调用外部 API）
└── .github/workflows/
    ├── daily-collect.yml       # 每日 UTC 00:32（北京时间 08:32）采集
    └── pages.yml               # 部署 GitHub Pages
```

## 本地预览

```bash
cd daily-ai-news-github
python3 -m http.server 8000
# 浏览器打开 http://localhost:8000
```

不要直接双击 `index.html`：浏览器会拦截页面读取 `data/briefings.json`。

## 手动发布一期

按 `examples/briefing.example.json` 的格式写一期 JSON，然后：

```bash
python3 scripts/publish_briefing.py examples/briefing.example.json
```

脚本会校验日期、必填字段、来源链接格式和同期内标题重复，
再按日期写入 `data/briefings.json`：新日期新增，同日期整期替换。
一期简报的结构：

```json
{
  "date": "2026-12-30",
  "highlights": "今日要点，一段话",
  "focus": "今日最值得关注的一条及理由（可为空字符串）",
  "items": [
    {
      "category": "模型与产品",
      "title": "标题",
      "summary": "1-2 句摘要",
      "whyItMatters": "为什么重要，含证据边界",
      "sourceUrl": "https://example.com/source"
    }
  ]
}
```

## 自动采集

`scripts/collect_news.py` 会依次：

1. 用多地区、多语言、多类型来源的搜索词检索过去约 24 小时的 AI 新闻
   （北美、欧洲、中国、韩国、日本，含官方、学术、行业媒体与质疑/独立验证类来源）；
2. 把搜索结果和往期标题交给 LLM，要求交叉核对、去重、选 5-8 条并输出符合上述结构的 JSON；
3. 校验通过后按日期写入 `data/briefings.json`。

密钥只从环境变量读取，不写进代码。本地运行：

```bash
export SEARCH_API_KEY=你的搜索API密钥
export LLM_API_KEY=你的LLM_API密钥
python3 scripts/collect_news.py            # 采集并发布今天（Asia/Shanghai）一期
python3 scripts/collect_news.py --dry-run  # 只打印生成的简报，不写入
python3 scripts/collect_news.py --date 2026-12-30
```

可选环境变量：

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `SEARCH_API_URL` | 搜索 API 地址（Tavily 风格接口） | `https://api.tavily.com/search` |
| `LLM_BASE_URL` | OpenAI 兼容接口地址 | `https://api.deepseek.com` |
| `LLM_MODEL` | 模型名 | `deepseek-flash` |

搜索接口约定：`POST {"query": ..., "max_results": n}`，请求头
`Authorization: Bearer <SEARCH_API_KEY>`，响应含 `results` 数组
（每项至少 `title` / `url` / `content`）。换其他搜索服务时改
`scripts/collect_news.py` 里的 `search_web()` 一处即可。
LLM 只要是 OpenAI 兼容的 `chat/completions` 接口即可，
改 `LLM_BASE_URL` 与 `LLM_MODEL` 就能换服务商。

### 费用说明

自动采集每次运行会调用约 8 次搜索 API 和 1 次 LLM API，
两边都按各自服务商的计价收费（搜索通常按次或按额度，
LLM 按 token；输入里包含全部搜索结果，token 量不低）。
具体金额取决于服务商与模型，请在开通前看清定价并设置用量上限。
只用手动发布和静态站则不需要任何 API，也没有费用。

## 部署到 GitHub

1. 在 GitHub 新建仓库，把本项目推上去（公开或私有由你决定；
   私有仓库的 GitHub Pages 需要付费计划，公开仓库免费）。
2. 配置自动采集所需的 Secrets：
   仓库 **Settings → Secrets and variables → Actions → New repository secret**，
   添加 `SEARCH_API_KEY` 和 `LLM_API_KEY`。
   如需改接口地址或模型，在同页的 **Variables** 里添加
   `SEARCH_API_URL`、`LLM_BASE_URL`、`LLM_MODEL`（可选，不加则用默认值）。
3. 开启 Pages：**Settings → Pages → Build and deployment → Source**
   选择 **GitHub Actions**。之后每次推送到 `main` 分支，
   `pages.yml` 会自动部署；每日采集提交数据后也会触发重新部署。
4. 定时采集：`daily-collect.yml` 每天 UTC 00:32
   （即 Asia/Shanghai 08:32）运行，采集后把 `data/briefings.json`
   的更新提交回仓库。GitHub 的定时任务可能延迟几分钟，属平台行为。
   也可以在 **Actions** 页手动触发（workflow_dispatch）先试一期。

注意：Secrets 只在 Actions 运行时注入，不要把密钥写进代码或提交到仓库；
`.gitignore` 已忽略 `.env` 等本地密钥文件。

## 测试

```bash
python3 -m unittest discover -s tests -v
```

测试全部使用 mock，不调用任何外部 API、不产生费用。

## 与 Muse 内部版的区别

本项目源自一个 Muse 内部功能，两者展示形态相同，运行方式不同：

- **Muse 内部版**：网页是 Muse 内部的 fullstack 应用，
  由 Arlo 的每日定时任务搜索、整理并通过内部接口发布，
  不需要额外配置搜索或 LLM 的 API 密钥。
- **GitHub 版（本项目）**：纯静态站 + 数据文件，
  每日更新靠 GitHub Actions 定时运行采集脚本，
  需要你自备搜索 API 与 LLM API 的密钥并承担相应费用；
  好处是数据和代码都在你自己的仓库里，可独立部署、修改和迁移。

## 许可证

未添加开源许可证，保留全部权利。仓库公开仅供查看，未经仓库所有者许可，不得复制、修改或再分发本项目代码。
