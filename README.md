# 汽车之家二手车资料采集与报价

可安装的 Codex skill，用于从汽车之家 / 二手车之家指定车系页面筛选车辆、保存合格照片、使用 DF AUTO logo 覆盖前后车牌，并为每辆车制作独立 Excel 报价单及完整技术参数表。

## 安装到 Codex

在 Codex 中发送：

```text
从 https://github.com/MoyuNOOB/get-used-cars-docs-from-autohome 安装 skills/che168-vehicle-quotes 到本机。
```

也可使用 Codex 自带的 skill-installer：

```text
python <skill-installer>/scripts/install-skill-from-github.py --repo MoyuNOOB/get-used-cars-docs-from-autohome --path skills/che168-vehicle-quotes --ref main --method git
```

默认安装位置为 `$CODEX_HOME/skills/che168-vehicle-quotes`，未设置 `CODEX_HOME` 时使用 `~/.codex/skills/che168-vehicle-quotes`。私有仓库需要当前机器已有 GitHub 读取权限。安装器不会覆盖同名目录；更新前备份旧版本，再安装。安装后下一轮对话即可使用。

## 使用

```text
使用 $che168-vehicle-quotes，连接我已打开的汽车之家页面，采集吉利缤越全国默认排序第一页，按已确认规则制作报价资料。
```

默认每车系只检查全国、默认排序第一页的全部车源，不限年款，无总数量要求。用户明确指定新条件时按本次条件执行。

## 交付规则

- 主图任何位置有可辨平台或商家信息，整辆跳过；主图通过后，含商家信息的副图单独排除。
- 保存全部合格实拍图，使用 DF AUTO logo 透视覆盖全部可见前后车牌及空安装位，并目视复核。
- 每车一个目录：`交付根/品牌/车系/年款 车型配置 公里数 所在地/`；目录中仅保存 JPG 和独立 XLSX。
- 英文报价模板的 FOB 保持空白，新增指导价、车商定价和汽车之家链接，填入基本车辆信息和上牌时间。
- 指导价优先取新车含税价；缺少时取厂商指导价并标明“不含购置税”；均缺失则留空并说明。
- `详细技术参数` sheet 保存网页全部参数分类、参数名和原值，保留 ●、○、-、单位及来源。

## 文件与运行条件

| 路径 | 用途 |
| --- | --- |
| `skills/che168-vehicle-quotes/SKILL.md` | 入口与规则 |
| `skills/che168-vehicle-quotes/references/` | 浏览器、图片、本地资源与数据格式说明 |
| `skills/che168-vehicle-quotes/scripts/vehicle_data.py` | 离线提取、审图拼图、车牌覆盖 |
| `skills/che168-vehicle-quotes/scripts/build_quotes.mjs` | 读取模板并生成独立报价与参数表 |
| `skills/che168-vehicle-quotes/scripts/audit_outputs.py` | 成品核对与完成数量统计 |
| `skills/che168-vehicle-quotes/assets/` | 模板与 logo |
| `tests/test_vehicle_data.py` | 数据和图片处理测试 |

需要 Codex 中可用的浏览器或原生应用操作工具。脚本只处理通过浏览器保存的本地文件，不自动访问网站或解决验证码；验证码按当前工具规则交由用户处理或取得当次授权。

Python 依赖为 Pillow、numpy、lxml、openpyxl（只读核对 Excel）。制作 Excel 使用 Codex 运行时提供的 `@oai/artifact-tool`，按当前 spreadsheets skill 配置官方运行时依赖。仅克隆仓库不会自带该库。

运行测试：

```text
python tests/test_vehicle_data.py
```

仓库不包含实际车源图片、来源 HTML、客户资料或批次进度文件。
