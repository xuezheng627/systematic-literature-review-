# 自动文献收集、总结与可视化 Skill

## 这是什么

这是一个给 Codex 使用的文献整理 skill 包。你只需要告诉 Codex 一个研究方向或关键词，它就可以帮你检索近一年高影响力期刊论文，筛选影响因子大于 5 的期刊，整理 PDF 获取流程，分类文献，生成中英文总结，并做出交互式可视化页面。

生成的页面通常包括：

- 主题分类图
- 方法热度图
- 主题和方法之间的关系图
- 期刊来源和影响因子列表
- 每篇文章的卡片
- 点击卡片后的中英文详细总结
- DOI、期刊官网和本地 PDF 链接

## 你需要安装什么

这个包里有两个 skill：

```text
systematic-literature-review
sciencedirect-live-session-fetcher
```

第一个是主 skill，用来检索、筛选、分类、总结和生成可视化页面。

第二个是辅助下载 skill，主要用于 ScienceDirect / Elsevier 文献。如果文章不是 OA，你需要先用自己的学校、图书馆或出版社账号在浏览器里合法登录，然后 Codex 才能继续帮你处理下载。

## 安装步骤

最简单的安装方式：

1. 把这个 GitHub 链接发给 Codex。
2. 让 Codex 帮你安装这个 skill。
3. 安装完成后，重启 Codex。

你可以直接这样对 Codex 说：

```text
请帮我从这个 GitHub 链接安装文献综述和可视化 skill：<GitHub 链接>
```

如果安装完成后 Codex 没有立刻识别这个 skill，重启 Codex 通常就可以。

## 安装后检查

安装完成并重启 Codex 后，可以直接问 Codex：

```text
这个文献综述和可视化 skill 安装好了吗？帮我检查一下。
```

或者：

```text
请检查 systematic-literature-review skill 是否已经可以正常使用。
```

Codex 会帮你检查 skill 是否存在、脚本是否能运行、可视化页面生成流程是否正常。

如果你想自己手动验证，也可以运行下面的命令：

```powershell
& '<python>' '<你的 skills 路径>\systematic-literature-review\scripts\quick_validate.py' '<你的 skills 路径>\systematic-literature-review'
```

如果你不会替换路径，可以直接把这一步也交给 Codex，让它帮你运行验证。把 `<python>` 换成你的 Python 3 路径。把 `<你的 skills 路径>` 换成你的真实路径，例如：

```text
C:\Users\yourname\.codex\skills
```

如果看到下面这句话，说明安装成功：

```text
PASS: systematic-literature-review skill is share-ready for offline validation.
```

## 怎么使用

安装好以后，直接在 Codex 里说你的研究方向即可。例如：

```text
使用 systematic-literature-review skill，帮我整理“……”方向近 1 年高影响力期刊论文，并生成中英文总结和可视化 dashboard。
```

也可以换成任何领域：

```text
使用 systematic-literature-review skill，帮我整理“你的研究主题/关键词”近 1 年高影响力期刊论文，并生成分类、总结和可视化页面。
```

如果你想要超过 30 篇，可以说：

```text
如果高质量相关论文超过 30 篇，就不要限制数量，全部整理。
```

## 遇到非 OA 文献怎么办

如果文章不是开放获取，Codex 会列出需要手动授权或下载的文献。

你需要做的是：

1. 在 Codex 打开的浏览器、Edge 或 Chrome 中登录你的学校、图书馆或出版社账号。
2. 按 Codex 提示打开文章页面。
3. 如果页面要求人工验证，请你手动完成。
4. 登录完成后告诉 Codex 继续。

Codex 不会询问、保存或绕过你的账号密码，也不会破解付费墙。它只会在你已经合法登录的浏览器会话中继续处理文献。

## 你会得到什么文件

每次运行后，Codex 通常会生成一个新的文献项目文件夹，里面包括：

```text
metadata/
pdfs/
manual-download.md
if-verification-needed.md
review-bilingual.md
relationship-map.md
dashboard-spec.json
你的-dashboard.html
你的-dashboard-data.js
你的-dashboard-details.js
```

你主要打开 `你的-dashboard.html` 就可以查看可视化页面。

## 注意事项

- 最终文献清单会受关键词、检索日期、学校授权范围和期刊官网影响因子页面影响，所以不同人运行结果可能略有不同。
- 页面样式和交互结构可以复现，但每个领域的主题分类和方法分类会根据论文内容变化。
- 如果浏览器里中文显示正常，但终端里中文看起来像乱码，通常只是终端编码问题，不代表文件坏了。

---

# Automated Literature Collection, Review, and Visualization Skill

## What This Is

This is a Codex skill package for academic literature review. You give Codex a research topic or keywords, and it helps collect recent high-impact journal papers, verify journals with Impact Factor above 5, manage PDF access, classify papers, write bilingual Chinese-English summaries, and generate an interactive visualization dashboard.

The dashboard usually includes:

- theme charts
- method hotspot charts
- theme-method relationship map
- journal source and Impact Factor list
- paper cards
- bilingual detail notes for each paper
- DOI, journal homepage, and local PDF links

## What To Install

This package contains two skills:

```text
systematic-literature-review
sciencedirect-live-session-fetcher
```

`systematic-literature-review` is the main skill for searching, filtering, summarizing, classifying, and building the dashboard.

`sciencedirect-live-session-fetcher` is an optional helper for ScienceDirect / Elsevier downloads after you have lawful institutional or publisher access in a browser.

## Installation

The easiest way to install:

1. Give the GitHub link to Codex.
2. Ask Codex to install this skill for you.
3. Restart Codex after installation.

You can say:

```text
Please install the literature review and visualization skill from this GitHub link: <GitHub link>
```

## Validate The Installation

After restarting Codex, simply ask:

```text
Is this literature review and visualization skill installed correctly? Please check it for me.
```

Codex can check whether the skill exists, whether the scripts run, and whether the dashboard workflow works.

If you want to validate manually, run:

```powershell
& '<python>' '<your-skills-path>\systematic-literature-review\scripts\quick_validate.py' '<your-skills-path>\systematic-literature-review'
```

If validation succeeds, you will see:

```text
PASS: systematic-literature-review skill is share-ready for offline validation.
```

## How To Use

Ask Codex like this:

```text
Use the systematic-literature-review skill to review recent high-impact papers on "...", and generate a bilingual summary and visualization dashboard.
```

Replace `...` with your own research topic or keywords.

## Non-OA Papers

For non-open-access papers, you need to log in manually through your own school, library, or publisher account in the browser. Codex will not ask for your password, store credentials, bypass paywalls, or solve human verification automatically.

After you complete the login, tell Codex to continue.

## Expected Output

Each run usually creates a literature review folder containing metadata, PDFs when available, manual download queues, bilingual reports, relationship maps, and an HTML dashboard.

Open the generated dashboard HTML file to view the interactive report.
