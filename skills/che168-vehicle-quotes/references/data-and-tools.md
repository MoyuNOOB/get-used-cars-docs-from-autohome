# 数据、命令与交付核对

工具均只处理本地文件，不代替浏览器访问和目视审核。先用当前 `load_workspace_dependencies` 确定 Python、Node 和依赖目录。Python 用 Pillow、numpy、lxml，核对 Excel 用 openpyxl 只读；Excel 由 `@oai/artifact-tool` 编写。不要把本机运行时版本或旧批次路径写死到新脚本里。

## 工作目录

每一新批使用独立目录，每车系独立队列；多车系可以共用 `vehicles.json`，但 `listings.json` 需各自保存并传 `--listings`。恢复现有批次先识别其文件名/模式，不能用新工具重置已有清单。

```text
batch/
  checkpoint.json
  listings.json
  annotations.json
  detail-<id>.html + 实际引用的资源目录
  config-<id>.html + 实际引用的资源目录
  vehicles.json
  photos-<id>.jpg
  verify-<id>.jpg
  previews/
  audit.json
```

`listings.json` 每条包含 `rank, id, url, listing, main, brand, series`。清单从已保存的第一页提取，一经审核开始不因重排覆盖。审核结果保留所有条目，状态至少区分候选、主图跳过、已处理、待参数、待报价、待目视核对、核对完成。

`annotations.json` 以车源 ID 为键，由目视审图填写，例如：

```json
{
  "60491583": {
    "mainDecision": "accept",
    "mainPhotoIndex": 1,
    "mainReason": "主图大图复核，无可辨平台或商家信息",
    "photosReviewed": true,
    "discardPhotos": [4, 5],
    "discardReasons": {"4": "背景商家招牌", "5": "商家脚垫"},
    "platesReviewed": true,
    "coordinateSize": [720, 540],
    "coordinateSizes": {"2": [720, 480]},
    "plates": {"1": [[[100, 300], [200, 300], [200, 340], [100, 340]]]},
    "plateVisualVerified": false
  }
}
```

示例坐标不是该 ID 的实际车牌，必须根据本车实际照片重标。图号从1开始，对应去重后的原图序号；排除副图后也不要改图号。先比对列表主图与详情相册，填写 `mainPhotoIndex`，不可假定相册第1张必然是列表主图；若相册没有列表主图，先把已审核的列表主图另存并适配来源，不能换主图规避审核。`plates` 每图可有多个四边形。`coordinateSize` 是统一预览坐标宽高；混合比例照片用 `coordinateSizes` 逐图覆盖。无牌可见也需明确完成 `platesReviewed`，不自动代表 `plateVisualVerified`。

`vehicles.json` 是处理后的记录，另含 `title, basic, params, sources, photos, folder, brandEnglish, newPrice, newPriceKind, askingPrice, mileageKm`。价格单位元；`newPriceKind` 为 `tax`、`msrp` 或 `missing`。`params` 是按页面顺序的 `[分类, 参数, 原值]` 数组，符号和单位用字符串保存，不转成真假值。

## 离线命令

下面的 `<python>`、`<node>`、`<skill>`、`<batch>`、`<output>` 是当前环境的真实路径替代位。先运行 `--help`；不要把尖括号原样复制进 shell。

```text
<python> <skill>/scripts/vehicle_data.py list --html <batch>/list-full.html --batch <batch> --brand 吉利 --series 缤越
<python> <skill>/scripts/vehicle_data.py gallery --html <batch>/detail-ID.html --batch <batch> --id ID
<python> <skill>/scripts/vehicle_data.py prepare --batch <batch> --output <output> --id ID --brand-english "GEELY / BINYUE"
```

- `list` 只提取队列，不自动把占位图或未审核图片认定通过。已有 `listings.json` 时拒绝覆盖。
- `gallery` 解码本地资源并按内容去重，生成两列拼图；每格720×570，上方图像最多720×540，下方编号。偏移为 `(列号×720, 行号×570)`。不是所有画面都一定是4:3，标注时使用实际尺寸。
- `prepare` 要求主图通过、照片和车牌检查完成，且实际主图不能列入排除项。保存 JPEG 和覆盖后拼图，增量写入 `vehicles.json`；相同 ID 已存在则停止要求核对，不自动覆盖旧成品。
- 对 `verify-ID.jpg` 逐车目视核对，修正漏牌、露边、歪斜等问题。通过后把该车 `vehicles.json` 中 `plateVisualVerified` 改为 true；更改处理结果要同步修正来源审核记录。若未通过，先把有误文件备份到工作目录，再做受影响车的修复，不全量重跑。
- 页结构变更、价格节点缺失、远程资源、配置车型不匹配时脚本会失败；观察真实网页后最小适配，不能默默猜值或把验证页继续处理。

## 报价生成

读取当前 spreadsheets skill。将 `scripts/build_quotes.mjs` 复制到本批可写工具目录，并在该目录建立指向运行时 `node_modules` 的符号链接（Windows 可用 directory junction），以使官方库可导入；运行原脚本时也必须确保其所在路径能解析官方库。显式传模板路径可避免复制后的相对位置变化：

```text
<node> <batch>/tools/build_quotes.mjs --batch <batch> --template <skill>/assets/DF_AUTO_Vehicle_Quotation_Template.xlsx --date YYYY-MM-DD --id ID
<python> <skill>/scripts/audit_outputs.py --batch <batch> --report <batch>/audit.json
```

`--date` 用用户当前时区的报价日期；不复制旧批次写死日期。省略 `--id` 只为所有尚未生成的记录创建报价。已有文件只提示 `EXISTS_REQUIRES_AUDIT`，仍须核对；修复已存在报价先说明原因，再用 `--id ID --replace`，旧文件会备份到工作目录 `superseded-quotes/`。

模板映射：`E5`品牌车型、`E7`年款配置、`G8:H8`FOB留空、`G10`报价日期、`G12`车源编号；新增 `A34:H49` 信息区，`D35`指导价、`D36`车商价、`D37`来源、`D38`上牌、`D39`公里数。`详细技术参数` 第5行表头、第6行起为完整参数。参数 sheet 来源使用该车源 ID 的配置页。

未知上牌时间/未上牌保留网页原意，不强造日期。价格缺失显示空白并说明，里程单位按原文解析；800公里不能变成800万公里。车型未提供完整信息时以页面实际数据为准。

报价工具读取模板、填数值和图片、重算、扫描公式错误、输出主表及参数预览后导出 XLSX。查看预览避免照片遮挡、文字截断、超长配置溢出。`audit_outputs.py` 只读核对成品文件；仅传 `--report` 时写工作目录核对报告，省略则不写任何文件。它检查实际 JPG、FOB空、数值价格、税费说明、来源链接、参数逐行、Excel错误、额外交付文件和目视核对状态。汇报已完成图数时使用 `verifiedPhotos`，不使用包含待处理项的 `preparedPhotos`。格式审计通过不能代替图片内容审查。

## 进度记账

checkpoint 至少记录本批筛选条件、每车系列表来源/第一页条数、保留/跳过/待处理 ID、下一车源、待配置项、待目视项、已核对的辆数/照片数、最后更新时间和具体阻塞。

计数取实际审计：只有工作簿和照片均有效、完整配置匹配且目视审核通过的车辆计入完成数。无参数、缺报价、只有 HTML 或下载占位图均是待处理。第一页所有车源都有最终结果才标车系完成。新任务列表不自动继承旧车系或旧日期；只保留用户已确认的通用交付习惯。
