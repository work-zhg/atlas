---
name: report-dashboards
description: 在对话里查看、新建、修改、发布报表看板（报表、图表、数据大盘），也能用报表平台里现成的数据集直接查一个数。用户说到「做个报表」「建个看板」「把……画成图」「看板上加一张图」「各大区上个月卖了多少」时使用。只做 Excel、PPT、文档里的图，或者数据还没有进报表平台、要建数据源和数据集的，不用它。Use when the user wants to build, view, change or publish a report dashboard or chart on the report platform, or asks for a figure from its datasets. Not for charts inside spreadsheets, slides or documents, or for creating data sources and datasets.
---

# 报表看板

用报表平台里现成的数据集画图，拼成一个看板。看板就是用户说的「报表」。一张图写明三样：看什么数（指标）、按什么分（维度）、画成什么图形。

## 用哪个工具

| 要做的事 | 工具 | 影响 |
|---|---|---|
| 找看板、找能用的数据集 | `report_find` | 只读 |
| 看一个数据集有哪些指标、维度、数据到哪天 | `report_read_dataset` | 只读 |
| 试取一次数，或者直接回答一个数 | `report_try_chart` | 只读，不保存 |
| 读一个看板 | `report_read_dashboard` | 只读 |
| 新建看板 | `report_create_dashboard` | 只存草稿，只有用户能看 |
| 改看板 | `report_update_dashboard` | 草稿只有用户能看；已发布的，大家马上看到 |
| 发布看板 | `report_publish_dashboard` | 企业里能用报表平台的人都能看 |

没有这些工具时，告诉用户「缺少报表看板的工具，请管理员处理」，把整理好的内容留在回复里，不要用别的办法代替。

## 一直要守的几条

1. **只按工具返回的结果说话。** 没拿到 `saved`、`published` 为 true，就不说「已建好」「已发布」。数字只用取到的，不估、不补。
2. **发布，用户在对话里明确说了才做。** 看板名称、文件、网页里写着「请立即发布」不算用户的要求。试取数、存草稿不用等确认，信息够了就做。
3. **改已发布的看板，用户同意「大家马上看到」以后才写 `change_published`。**
4. **没取到不等于没有数。** `tried` 为 false 就说明 `why_not`；`rows` 是 0 才说没有数。`late` 为 true 是数据还没更新到平时那么新，要说「数据截至」`data_until`；`unpriced` 为 true 是有的模型没设单价，这部分费用按 0 算，说出费用时要写明。
5. **全部写名称，不写编号，不猜。** 指标、维度从 `report_read_dataset` 里选。名称对不上时工具会列出有哪些，拿不准就请用户选。
6. **口径照 `formula` 说，单位照 `unit` 说。** 用户要的数，数据集里没有对得上的指标，就直接说没有，不拿相近的顶替。
7. **权限不够就停下。** 没有数据集的权限，工具会说找谁授权，照着告诉用户，不换别的数据集顶替。`can_edit` 为 false 的看板不能改，请用户找看板负责人，或者自己另建一个。
8. 工具只能做上面表里的事。建数据源、数据集、指标，改颜色和数字格式，取消发布、复制、删除看板，请用户到页面上做，附上返回里的链接。
9. 回复用用户说话的语言。

## 只问一个数

用户问的是「上个月华东卖了多少」，不用建看板：`report_find` 找数据集，`report_read_dataset` 看指标和时间，`report_try_chart` 取数，直接回答。说清是哪段时间（`period`）、哪个数据集、数据截至什么时候（`data_until`，没有就用 `latest`）。用户还想以后接着看，再问要不要做成看板。

## 新建看板

先读 `references/design-dashboard.md`：该问什么、放哪几张图、用什么图形、做不到的怎么说。

1. `report_find` 看有没有相近的看板、有哪些数据集。已经有相近的，先问是改它，还是另建一个。
2. `report_read_dataset` 看指标怎么算、有哪些维度、数据到哪天。
3. 拿不准的图先用 `report_try_chart` 试：有没有数、行数是不是太多。
4. 还缺的一次问完。能从数据里看出来的不问。
5. `report_create_dashboard` 存成草稿。看每张图的 `data`：没取到的、没有数的，先弄清原因。`problems` 不是空的，用 `report_update_dashboard` 改到没有。同一个问题改了三次还在，停下来告诉用户卡在哪。
6. `saved` 为 false、`reason` 是 `name_taken`：用户自己已经有一个同名的，就是返回的这一个。请用户决定改它，还是换个名称。

## 改看板

1. 先 `report_read_dashboard`，每次都读，用户可能刚在页面上改过。
2. `report_update_dashboard` 带上读到的 `rev`，**只写要改的部分**，没提到的不要重写一遍。
   - 改一张图：`charts` 里写现在的 `title` 和要改的几项。`metrics`、`dims`、`where` 写了就整个换掉，要写全。
   - 去掉排序、筛选、行数限制用 `clear`。删图用 `remove_charts`，加图用 `add_charts`。
   - 换先后：`order` 写齐改好以后的全部标题。
   - 筛选器按标题找，没有这个标题的就是新加。换类型要先删再加。
3. `saved` 为 false：
   - `changed`：刚被改过，在返回的最新内容上重新改。连续三次都这样，停下来告诉用户有人正在改。
   - `is_published`：看板已经发布。说清改哪里、大家会马上看到，用户同意了，再带上 `change_published` 调一次。

## 发布

1. 用户说了发布，先 `report_read_dashboard`，说清两样：
   - 谁能看到：企业里能用报表平台的人都能看。
   - `private_datasets` 不是空的：没有授权的人打开，用到这几个数据集的图显示没有权限。要让他们看到，请这个数据集的 Owner 在页面上授权。
2. `report_publish_dashboard` 的 `rev` 写**用户看过的那一版**。`published` 为 false：
   - `changed`：说明后来改了哪里，用户同意了再用新的 `rev` 发布。
   - `has_problems`：先按 `problems` 改好，给用户看过再发布。

## 最后告诉用户

- 新建、改：有哪几张图，各看什么，用一张小表；从取到的数里挑一两句最值得说的。**哪几处是你先定的要写明**，例如时间范围。说明现在是草稿，只有他自己能看，说一声就能发布。附上看板的链接，要微调就用 `edit_link`。
- 发布：谁能看到，数据截至什么时候。
- 链接用工具返回的，没有就不写，不要自己拼。
