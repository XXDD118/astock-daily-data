# astock-daily-data

每日盘后（工作日北京时间 16:10）用 GitHub Actions 抓 A股公开行情数据，JSON 提交回本仓库。

- `data/YYYY-MM-DD/sectors.json` — 行业+概念板块列表及成分股（含涨幅、主力净额）
- `data/YYYY-MM-DD/lhb.json` — 龙虎榜上榜个股 + 买卖席位明细
- `data/YYYY-MM-DD/pools.json` — 涨停池 / 炸板池（连板数、封板时间、所属板块等原始字段）
- `data/YYYY-MM-DD/meta.json` — 抓取时间、来源、每项条数与成败
- `data/latest.json` — 最新日期指针

数据源：东方财富公开接口，仅供研究参考，不构成投资建议。
