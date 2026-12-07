## 双周文献推送

工作流 **Biweekly arXiv and journal digest** 合并 arXiv 与 14 本期刊，按统一分数排序，最多发送 20 篇。默认从北京时间 **2026-12-14（周一）06:00** 起隔周运行。GitHub Actions 每周发起调度，脚本按固定锚点跳过中间周。计划任务每次查询连续且互不重叠的 14 个 UTC 日期，窗口在运行前约三天关闭，以给 arXiv 公告和期刊登记留出时间。arXiv 使用首次提交日期，期刊优先使用 Crossref 记录的在线出版日期，缺少完整在线日期时使用印刷出版日期。

### 在已有 fork 上安装

把补丁应用到你的 fork 本地工作副本，提交并推送到默认分支。补丁基于上游 `main` 的 808e6a0 快照。先运行 `git apply --check zotero-biweekly.patch`，检查通过后运行 `git apply zotero-biweekly.patch`。已有的 GitHub Actions Secrets 和 `CUSTOM_CONFIG` 可以继续使用。若此前按上游 AI 示例设置 arXiv 分类，可在原 `CUSTOM_CONFIG` 中修改这一部分，其余字段保留。

```yaml
source:
  arxiv:
    category: ["physics.optics", "quant-ph", "cond-mat.mes-hall"]
    include_cross_list: true
```

主工作流固定启用 `arxiv` 和 `journals`。原 `executor.max_paper_num` 仍可设置更低的上限。比如原来填了 10，希望每期最多显示 20 篇时，把它改为 20。定时工作流须在 fork 的 Actions 页启用。

在该工作流中点 **Run workflow** 可做预览。默认只抓取、去重和排序，日志会显示入选的两个来源的篇数。勾选 **Send the digest to the configured recipient** 才生成摘要和发送邮件。手动运行默认查看最近 14 个完整 UTC 日期。原 **Test** 工作流仍可用于测试原版设置。

### 综合排序和摘要

先按 DOI 或标准化标题去重，优先保留期刊条目。然后用标题和摘要筛选拓扑光子学、莫尔或平带光子学、非厄米光子学、量子光学和集成光子对等方向。标题匹配权重更高，缺少摘要的论文也可以凭标题入选。默认最多保留 300 篇 arXiv 和 200 篇期刊候选供精排，匹配篇数低于上限时取实际匹配数。日志会分别显示去重和初筛后的篇数。可通过 `CUSTOM_CONFIG` 的现有 `executor` 字段调整上限。

```yaml
executor:
  digest_candidate_limits:
    arxiv: 300
    journals: 200
```

精排沿用上游 Zotero 文献库的摘要相似度和近期文献加权。综合分为 `0.85 × 相关性 + 0.15 × 归一化 JIF`。JIF 用 `log(1 + JIF)` 缩放到与相关性同一量级。没有 JIF 的 arXiv 条目取影响因子项的中间值。两类文章共用 20 篇上限。

期刊条目链接到出版社。Crossref 缺少摘要时用标题算相关性，邮件会标明摘要不可用。同一窗口匹配到的 arXiv 版本可以补充摘要或正文。跨窗口延迟登记的论文可能遗漏。摘要调用和 arXiv 正文下载集中在入选条目。

2025 年度两年 JIF 和 ISSN 位于 `src/zotero_arxiv_daily/digest.py`。JIF 可逐年更新，来源为期刊出版方公布的指标。

- [Nature Portfolio](https://www.nature.com/nature-portfolio/about-journals/journal-metrics) · [Light: Science & Applications](https://www.nature.com/lsa/journal-information)
- [AAAS](https://www.science.org/content/page/journal-metrics) · [Optica](https://opg.optica.org/content/author/portal/item/style-metrics/)
- [ACS Photonics](https://pubs.acs.org/apchd5) · [Nano Letters](https://pubs.acs.org/NanoLett)
- [APS](https://www.aps.org/about/news) · [Physical Review A](https://journals.aps.org/pra/about) · [Physical Review B](https://journals.aps.org/prb/about)
- [Wiley](https://onlinelibrary.wiley.com/journal/18638899)
