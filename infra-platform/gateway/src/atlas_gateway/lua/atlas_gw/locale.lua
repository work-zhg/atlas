local cjson = require "cjson.safe"
local http = require "atlas_gw.http"

local dict = ngx.shared.gw_locales
local _M = {}
local conf
local texts = {}
local parsed = { codes = {} }

function _M.init(c, t)
  conf = c
  texts = t
end

local function parse(text)
  local doc = cjson.decode(text)
  if type(doc) ~= "table" or type(doc.locales) ~= "table" then
    return nil, "不是语言名单"
  end
  local codes = {}
  for _, l in ipairs(doc.locales) do
    if type(l) == "table" and type(l.code) == "string" and l.code:match("^[%w%-]+$") then
      codes[#codes + 1] = l.code
    end
  end
  if #codes == 0 then
    return nil, "名单是空的"
  end
  return codes
end

local function opened()
  local text = dict:get("locales")
  if not text then
    return { conf.source }
  end
  if text ~= parsed.text then
    parsed = { text = text, codes = parse(text) or { conf.source } }
  end
  return parsed.codes
end

local function find(codes, tag)
  tag = tag:lower()
  for _, code in ipairs(codes) do
    if code:lower() == tag then
      return code
    end
  end
  local language = tag:match("^[^-]+")
  for _, code in ipairs(codes) do
    if code:lower():match("^[^-]+") == language then
      return code
    end
  end
end

local function wanted(header)
  local out = {}
  for item in header:gmatch("[^,]+") do
    local tag, rest = item:match("^%s*([%w%-]+)%s*;?%s*(.-)%s*$")
    local weight = rest == "" and 1 or tonumber((rest or ""):match("^q%s*=%s*([%d%.]+)$")) or 0
    if tag and weight > 0 then
      out[#out + 1] = { tag = tag, weight = weight, at = #out }
    end
  end
  table.sort(out, function(a, b)
    if a.weight ~= b.weight then
      return a.weight > b.weight
    end
    return a.at < b.at
  end)
  return out
end

function _M.pick(codes, chosen, header)
  if chosen and chosen ~= "" then
    return find(codes, chosen) or conf.source
  end
  local foreign = false
  for _, w in ipairs(wanted(header or "")) do
    local code = find(codes, w.tag)
    if code then
      return code
    end
    foreign = true
  end
  return foreign and find(codes, conf.fallback) or conf.source
end

function _M.current()
  return _M.pick(opened(), ngx.var["cookie_" .. conf.cookie], ngx.var.http_accept_language)
end

function _M.say(key, params)
  local said = (texts[ngx.var.gw_locale] or {})[key] or texts[conf.source][key] or key
  return (said:gsub("{(%w+)}", params or {}))
end

local function refresh()
  local res, err = http.get(conf.addr, conf.port, conf.host, conf.path, conf.timeout_ms)
  if not res then
    return nil, err
  end
  if res.status ~= 200 then
    return nil, "用户中心返回 " .. res.status
  end
  local codes, perr = parse(res.body)
  if not codes then
    return nil, perr
  end
  dict:set("locales", res.body)
  return true
end

function _M.start()
  if ngx.worker.id() ~= 0 then
    return
  end
  local tick
  tick = function(premature)
    if premature then
      return
    end
    local ok, err = refresh()
    if not ok then
      ngx.log(ngx.WARN, "atlas_gw locale: 拉语言名单失败，先用上一次的：", err)
    end
    local tok, terr = ngx.timer.at(ok and conf.refresh or conf.retry, tick)
    if not tok then
      ngx.log(ngx.ERR, "atlas_gw locale: 定时器失败：", terr)
    end
  end
  ngx.timer.at(0, tick)
end

return _M
