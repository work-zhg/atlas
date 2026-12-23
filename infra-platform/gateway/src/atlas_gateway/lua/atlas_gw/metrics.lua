-- 指标：GET /metrics（只听本机的运维端口），Prometheus 文本格式。名字、档位和各服务的一样
-- （infra-platform/libs/servicekit 的 metrics.py），同一个看板能一起看。
--   record()   挂在 http 级的 log_by_lua：每个请求一笔。登录路由自己有 log_by_lua，在那里一起调
--   render()   把共享内存里的数写成文本
-- ★ 分类只用「有限几个」的：路由（routes.yaml 里的）、方法、状态码。不记路径、IP、企业、用户：
--   每多一个取值就多一条线，扫描器随便试几个地址就能把指标库撑垮。
-- ★ 共享内存里的数 reload 不丢，restart 清零（采集器认得归零）。
local keyring = require "atlas_gw.keyring"

local dict = ngx.shared.gw_metrics
local _M = {}

local BUCKETS = { 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 1.5, 2, 3, 5, 10, 30, 60 }
local METHODS = {
  GET = true, HEAD = true, POST = true, PUT = true, PATCH = true, DELETE = true, OPTIONS = true,
}
-- 键：类别|分类…；分类里不会有 |（路由来自 routes.yaml，方法、状态码都收过口）
local SEP = "|"

local function incr(value, ...)
  local key = table.concat({ ... }, SEP)
  local _, err = dict:incr(key, value, 0)
  if err then
    ngx.log(ngx.WARN, "atlas_gw metrics: 记不下 ", key, "：", err)
  end
end

-- 事件流、WebSocket 开多久取决于用户，不算耗时
local function streaming(status)
  local kind = ngx.header.content_type
  return status == 101 or (type(kind) == "string" and kind:sub(1, 17) == "text/event-stream")
end

local function bucket_of(seconds)
  for i, le in ipairs(BUCKETS) do
    if seconds <= le then
      return i
    end
  end
  return #BUCKETS + 1
end

-- 转发给上游的结果：分清是上游回的 5xx，还是网关根本没连上。重试过的以最后一次为准
local function upstream_outcome()
  local last = (ngx.var.upstream_status or ""):match("(%d+)%s*$")
  if not last then
    return ngx.var.upstream_addr and "unreachable" or nil
  end
  local code = tonumber(last)
  -- 502、504 而且没收到响应头：Nginx 自己填的，上游没有应答
  if code >= 500 and (ngx.var.upstream_header_time or "-"):match("%-%s*$") then
    return "unreachable"
  end
  return code >= 500 and "server_error" or code >= 400 and "client_error" or "ok"
end

function _M.record()
  -- 请求行就不合法的（%00 之类）没走到 rewrite，变量是空的
  local route = ngx.var.gw_route
  if not route or route == "" then
    route = "-"
  end
  local method = ngx.req.get_method()
  method = METHODS[method] and method or "OTHER"
  local status = ngx.status
  incr(1, "req", method, route, status)
  if not streaming(status) then
    local seconds = tonumber(ngx.var.request_time) or 0
    incr(1, "bucket", method, route, bucket_of(seconds))
    incr(seconds, "sum", method, route)
  end
  local outcome = upstream_outcome()
  if outcome then
    -- 路由叫「服务:子路径」，透传站点叫「site:名字」
    incr(1, "call", route:match("^site:(.+)$") or route:match("^[^:]+") or route, outcome)
  end
end

local function escape(value)
  return (value:gsub("\\", "\\\\"):gsub('"', '\\"'):gsub("\n", "\\n"))
end

local function line(out, name, labels, value)
  local parts = {}
  for i = 1, #labels, 2 do
    parts[#parts + 1] = labels[i] .. '="' .. escape(labels[i + 1]) .. '"'
  end
  local set = #parts > 0 and "{" .. table.concat(parts, ",") .. "}" or ""
  out[#out + 1] = name .. set .. " " .. value
end

local function head(out, name, kind, help)
  out[#out + 1] = "# HELP " .. name .. " " .. help
  out[#out + 1] = "# TYPE " .. name .. " " .. kind
end

local function split(key)
  local parts = {}
  for part in key:gmatch("[^|]+") do
    parts[#parts + 1] = part
  end
  return parts
end

-- 共享内存里的键按类别分好
local function stored()
  local kinds = { req = {}, bucket = {}, sum = {}, call = {} }
  for _, key in ipairs(dict:get_keys(0)) do
    local parts = split(key)
    local rows = kinds[parts[1]]
    if rows then
      rows[#rows + 1] = { parts = parts, value = dict:get(key) or 0, key = key }
    end
  end
  for _, rows in pairs(kinds) do
    table.sort(rows, function(a, b) return a.key < b.key end)
  end
  return kinds
end

local function durations(out, kinds)
  local series, order = {}, {}
  for _, row in ipairs(kinds.bucket) do
    local method, route, i = row.parts[2], row.parts[3], tonumber(row.parts[4])
    local id = method .. SEP .. route
    if not series[id] then
      series[id] = { method = method, route = route, counts = {} }
      order[#order + 1] = id
    end
    series[id].counts[i] = row.value
  end
  local name = "http_request_duration_seconds"
  head(out, name, "histogram", "处理一个请求用了多久。事件流、WebSocket 不算")
  for _, id in ipairs(order) do
    local s, total = series[id], 0
    for i = 1, #BUCKETS + 1 do
      total = total + (s.counts[i] or 0)
      local le = BUCKETS[i] and tostring(BUCKETS[i]) or "+Inf"
      line(out, name .. "_bucket", { "method", s.method, "route", s.route, "le", le }, total)
    end
    line(out, name .. "_sum", { "method", s.method, "route", s.route }, dict:get("sum|" .. id) or 0)
    line(out, name .. "_count", { "method", s.method, "route", s.route }, total)
  end
end

function _M.render()
  local out, kinds = {}, stored()
  head(out, "http_requests_total", "counter", "收到的请求数")
  for _, row in ipairs(kinds.req) do
    local p = row.parts
    line(out, "http_requests_total", { "method", p[2], "route", p[3], "status", p[4] }, row.value)
  end
  durations(out, kinds)
  head(out, "http_client_requests_total", "counter",
    "转发给各服务的次数。outcome：ok、client_error（4xx）、server_error（5xx）、unreachable（连不上、超时）")
  for _, row in ipairs(kinds.call) do
    local p = row.parts
    line(out, "http_client_requests_total", { "target", p[2], "outcome", p[3] }, row.value)
  end
  head(out, "gateway_connections", "gauge", "现在开着的连接，按在干什么分")
  for _, state in ipairs({ "reading", "writing", "waiting" }) do
    line(out, "gateway_connections", { "state", state }, ngx.var["connections_" .. state] or 0)
  end
  local keys = keyring.status()
  head(out, "gateway_keys_ready", "gauge", "有没有能验签的公钥。0 = 所有要登录的接口都在回 503")
  line(out, "gateway_keys_ready", {}, keys.ready and 1 or 0)
  if keys.fetched_at then
    head(out, "gateway_keys_fetched_timestamp_seconds", "gauge", "上次取到公钥是什么时候")
    line(out, "gateway_keys_fetched_timestamp_seconds", {}, keys.fetched_at)
  end
  head(out, "gateway_metrics_free_bytes", "gauge", "记指标的共享内存还剩多少")
  line(out, "gateway_metrics_free_bytes", {}, dict:free_space())
  return table.concat(out, "\n") .. "\n"
end

return _M
