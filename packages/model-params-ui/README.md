# @atlas/model-params-ui

登记模型参数的编辑器（`ParamSpecsEditor`）。模型平台「登记模型」、运营中心「上架市场模型」用的是同一个：
模型登记了哪些参数，调用方就能传哪些（模型网关 `shared/params.py`）。

- **通用参数**：思考、思考额度、思考力度、温度、top_p、top_k、思考正文。清单和含义来自模型平台的
  `GET …/param-catalog`（`generic`），这里只勾选、收窄可选值或范围、填默认值。
- **自定义参数**：厂商私有的能力（如通义的 `enable_search`）。自己起 key，填写到上游请求的字段，
  可以限定只用于哪些账号的线路（`accountOptions` 不给就不显示这一列）。

只用 antd 和内联样式，不依赖别的共享包。
