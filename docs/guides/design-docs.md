# 写设计文档

## 写哪一种，放哪

| 种类 | 回答什么 | 位置 |
|---|---|---|
| 方案设计 | 怎么解决、为什么这么选 | [agent-platform/doc/design/](../../agent-platform/doc/design/)`<主题>-design.html` |
| C4 图 | 系统、组件、类、时序各长什么样 | [c4-model/](../../c4-model/)`<系统>/`，画法见 [skills/c4-model/SKILL.md](../../skills/c4-model/SKILL.md) |
| 总入口页 | 一个跨组件的设计由哪些图组成、怎么配合 | `c4-model/<系统>/design-<主题>.html` |
| 原型 | 页面长什么样、怎么操作 | [agent-platform/doc/prototype/](../../agent-platform/doc/prototype/) |

都是单文件 HTML，浏览器直接打开；图用内联 SVG。顺序是先方案、评审通过再画 C4 和写代码。

## 方案设计

**只写方案正文**：数据怎么规划、流程怎么走、冲突怎么解决、为什么这样取舍。流程多用图。

不写这些：

- 代码路径、表字段、接口定义、配置项、Redis 键。它们属于 C4 代码图和代码。
- 版本历史、「上一版怎样、现在怎样」。改方案就直接改成新的样子。
- 「本文只讲……」这类说明、实现记录。
- 「风险与待决」「留给详细设计」「业界参照」这几章。它们写在评审时的回复里。

平台级的设计先看业界怎么做，选主流的做法，用分期控制第一期做多少，不按眼下的量压缩方案。

## 让初学者读得懂

适用于方案、C4 图里的「原理」、总入口页。

- 开头用一句白话加一个比方说清整体。
- 专业名词第一次出现就解释，并举一个例子；多的话单独列一张「先认识几个词」。
- 说到一个数，就说清它从哪来。公式和算法给一个带数字的算例。
- 每个阶段配一张图，图上的字也用白话。
- 代码里的名字只在需要对照代码时提一次。

写得好的例子：[service-foundation-design.html](../../agent-platform/doc/design/service-foundation-design.html)、[data-platform-design.html](../../agent-platform/doc/design/data-platform-design.html)。

## 总入口页

一个设计散在多个组件的图里时，建一个总入口页：上半部分讲原理，下半部分列出全部子图，每个链接配一句「看什么」。子图里写一句「整体设计见……」指回来。链接在新标签页打开。

例子：[design-run-dispatch.html](../../c4-model/agent/executor/design-run-dispatch.html)、[design-dataplatform.html](../../c4-model/dataplatform/design-dataplatform.html)。

## C4 图的约定

画法和模板以 [skills/c4-model/](../../skills/c4-model/SKILL.md) 为准，本项目另外要求：

- **代码图按领域拆**，一个领域一张，文件名 `code-<组件>-<领域>.html`。
- **图上画的默认都已经实现**，类的 `source` 写它在哪个文件。先画后做的要标出来，做完去掉标记：类的 `source` 写「还没有实现…」，表写 `"planned": true`，整张都没做就让 `description` 以「还没有实现」开头。
- 类名、文件、表的列和索引跟代码对不上，或者代码里的表没画，CI 不过。〔查：`make c4`〕
- 每张代码图写清：这个领域是做什么的、对外提供什么能力、为什么这么设计、每个类的职责。
- 一个组件有多张图就放进自己的子目录（如 `c4-model/agent/sandbox/`），系统的根目录只留上下文、容器、组件、部署这几张。
- 时序图里的「原理」只讲机制和为什么，不列「现在的代码和图的差别」。

## 原型

- 示例数据里的假密钥用 `demo_`、`sec_` 开头。写成真实厂商的格式（`sk_live_`、`ghp_`、`AKIA`），推送会被 GitHub 拦下。
- 不放真实的服务器地址、账号、客户名字。
- 页面怎么组织，照 [frontend.md](frontend.md) 的「页面怎么组织」。

## 改了代码以后

实现和设计不一样了，同一次改动里把设计稿、C4 图、README 一起改掉。设计稿开头的「状态」写清楚：待评审、已实现、未部署。
