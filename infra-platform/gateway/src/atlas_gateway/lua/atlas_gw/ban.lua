local cjson = require "cjson.safe"
local errors = require "atlas_gw.errors"
local ip = require "atlas_gw.ip"
local shared = require "atlas_gw.shared_ban"

local dict = ngx.shared.gw_ban
local _M = {}
local policy = { window = 600, threshold = 100, account_threshold = 10, duration = 1800 }
local allow = {}
local MAX_ACCOUNT = 128

function _M.init(p)
  policy = p
  allow = ip.compile(p.allow)
  shared.init(p)
end

local function allowed(addr)
  return ip.match_any(allow, addr)
end

local function account_of()
  ngx.req.read_body()
  local body = ngx.req.get_body_data()
  if not body then
    return nil
  end
  local data = cjson.decode(body)
  if type(data) ~= "table" or type(data.account) ~= "string" then
    return nil
  end
  local account = data.account:match("^%s*(.-)%s*$"):lower()
  if account == "" then
    return nil
  end
  local tenant = type(data.tenant) == "string" and data.tenant:match("^%s*(.-)%s*$"):lower() or ""
  return (tenant .. "/" .. account):sub(1, MAX_ACCOUNT)
end

local function member(addr, account)
  return account and (addr .. "|" .. account) or addr
end

local function local_left(key)
  local until_ts = dict:get("ban:" .. key)
  return until_ts and math.max(1, until_ts - ngx.now()) or 0
end

local function blocked(left, code, message)
  return errors.exit(403, code, string.format(message, math.max(1, math.ceil(left / 60))))
end

function _M.check()
  local addr = ngx.var.remote_addr
  if allowed(addr) then
    return
  end
  local account = account_of()
  ngx.ctx.gw_login_account = account
  local by_ip = local_left(addr)
  local by_account = account and local_left(member(addr, account)) or 0
  if by_ip == 0 and shared.enabled() then
    local a, b = shared.left(addr, account)
    if a then
      by_ip, by_account = a, math.max(by_account, b)
    else
      ngx.log(ngx.ERR, "atlas_gw ban: 共享封禁表用不了，这次只看本机的：", b)
    end
  end
  if by_ip > 0 then
    return blocked(by_ip, "IP_BLOCKED", "这个网络登录失败的次数太多，暂时不能登录，约 %d 分钟后再试")
  end
  if by_account > 0 then
    return blocked(by_account, "LOGIN_BLOCKED", "这个账号登录失败的次数太多，暂时不能登录，约 %d 分钟后再试")
  end
end

local function log_ban(key, n)
  ngx.log(ngx.WARN, "atlas_gw ban: ", key, " 登录失败 ", n, " 次，封到 ",
    ngx.http_time(math.floor(ngx.now() + policy.duration)))
end

local function count_local(key, threshold)
  local n, err = dict:incr("fail:" .. key, 1, 0, policy.window)
  if not n then
    ngx.log(ngx.ERR, "atlas_gw ban: 记失败次数出错：", err)
    return
  end
  if n >= threshold then
    dict:set("ban:" .. key, ngx.now() + policy.duration, policy.duration)
    dict:delete("fail:" .. key)
    log_ban(key, n)
  end
end

local function record_local(addr, account)
  if account then
    count_local(member(addr, account), policy.account_threshold)
  end
  count_local(addr, policy.threshold)
end

local function record_shared(_, addr, account)
  local banned, err = shared.record(addr, account)
  if not banned then
    ngx.log(ngx.ERR, "atlas_gw ban: 共享计数用不了，这次记在本机：", err)
    return record_local(addr, account)
  end
  for _, b in ipairs(banned) do
    log_ban(b.member, b.count)
  end
end

function _M.record()
  if tonumber(ngx.var.status) ~= 401 then
    return
  end
  local addr = ngx.var.remote_addr
  if allowed(addr) then
    return
  end
  local account = ngx.ctx.gw_login_account
  if shared.enabled() then
    local ok, err = ngx.timer.at(0, record_shared, addr, account)
    if ok then
      return
    end
    ngx.log(ngx.ERR, "atlas_gw ban: 起不了定时器，这次记在本机：", err)
  end
  record_local(addr, account)
end

local function entry(key, left)
  local addr, account = key:match("^([^|]+)|(.+)$")
  return {
    ip = addr or key,
    account = account,
    ["until"] = ngx.http_time(math.floor(ngx.now() + left)),
    minutes_left = math.max(0, math.ceil(left / 60)),
  }
end

function _M.list()
  local out, state = {}, "off"
  if shared.enabled() then
    local rows, err = shared.list()
    state = rows and "ok" or "down"
    if err then
      ngx.log(ngx.ERR, "atlas_gw ban: 读共享封禁表失败：", err)
    end
    for _, r in ipairs(rows or {}) do
      out[#out + 1] = entry(r.member, r.left)
    end
  end
  for _, key in ipairs(dict:get_keys(0)) do
    local rest = key:match("^ban:(.+)$")
    local left = rest and local_left(rest) or 0
    if left > 0 then
      out[#out + 1] = entry(rest, left)
    end
  end
  return out, state
end

function _M.unban(addr)
  local was = false
  if shared.enabled() then
    local gone, err = shared.unban(addr)
    if err then
      ngx.log(ngx.ERR, "atlas_gw ban: 共享封禁表用不了，只解了本机的：", err)
    end
    was = (gone or 0) > 0
  end
  for _, key in ipairs(dict:get_keys(0)) do
    local kind, rest = key:match("^(%a+):(.+)$")
    if rest == addr or (rest and rest:sub(1, #addr + 1) == addr .. "|") then
      if kind == "ban" and dict:get(key) ~= nil then
        was = true
      end
      dict:delete(key)
    end
  end
  return was
end

return _M
