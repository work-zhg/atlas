-- LoginGuard：登录失败太多就暂时不让登录（c4-model/apigateway/code-auth.html）。
--   check()   只挂在登录路由的 access_by_lua：这个 IP、或这个 IP 上的这个账号被封 → 403
--   record()  只挂在登录路由的 log_by_lua：回 401 才记一次失败；窗口内满阈值就封
-- 两级计数，窗口 window 秒，满了封 duration 秒：
--   IP + 账号  account_threshold：配错密码的脚本、忘了密码的人，只封他这个账号在这个网络上的登录
--   IP         threshold（高得多，兜底）：换着账号试（撞库）
-- 计数和封禁放在哪：
--   配了 gateway.ban.redis   放 Redis，几台网关合起来数（shared_ban.lua）；Redis 用不了的那段时间，
--                            每台退回自己的共享内存里数
--   没配                     共享内存 gw_ban（只有一台网关时就是准的）；reload 不丢，restart 清空
-- ★ 只拦登录接口，不拦已登录的请求：公司共用出口 IP 时，原先一个 IP 被封，同网络所有已登录的人
--   全部 403 掉线半小时（多人验证 2026-12-14 #5）。已经登录的人手里有令牌，封他们挡不住撞库。
-- ★ 只数登录接口的 401：访问令牌过期的 401 是前端刷新的正常流程，公司共用出口 IP 时数进去会封掉整个办公室。
-- ★ 登录成功不清零：否则夹一次正确登录就能从头再来。
local cjson = require "cjson.safe"
local errors = require "atlas_gw.errors"
local ip = require "atlas_gw.ip"
local shared = require "atlas_gw.shared_ban"

local dict = ngx.shared.gw_ban
local _M = {}
local policy = { window = 600, threshold = 100, account_threshold = 10, duration = 1800 }
local allow = {}
-- 账号进共享内存的键：截断，免得乱填的超长账号把表撑大
local MAX_ACCOUNT = 128

function _M.init(p)
  policy = p
  allow = ip.compile(p.allow)
  shared.init(p)
end

local function allowed(addr)
  return ip.match_any(allow, addr)
end

-- 请求体里的「企业代码/账号」（小写、去空白）。不是 JSON、没写账号 → nil，只按 IP 计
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

-- 本机封着的还剩几秒（0 = 没封）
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
  -- 本机的也要看：Redis 用不了时封的在这里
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

-- 计数从第一次失败算起，窗口到了自动清掉（incr 不会续期已有的 key）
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
    -- log 阶段不能连网络：放到定时器里马上做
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

-- 本机运维：查看、解封。回封禁表，和共享封禁表的情况（off 没配 / ok / down 用不了，只列了本机的）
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

-- 解封一个 IP：连同它上面各个账号的封禁和计数。共享的在哪台解都一样，本机的要在那一台上解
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
