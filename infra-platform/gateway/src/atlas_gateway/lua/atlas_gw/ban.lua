-- LoginGuard：登录失败太多就暂时不让登录（c4-model/apigateway/code-auth.html）。
--   check()   只挂在登录路由的 access_by_lua：这个 IP、或这个 IP 上的这个账号被封 → 403
--   record()  只挂在登录路由的 log_by_lua：回 401 才记一次失败；窗口内满阈值就封
-- 两级计数，窗口 window 秒，满了封 duration 秒：
--   IP + 账号  account_threshold：配错密码的脚本、忘了密码的人，只封他这个账号在这个网络上的登录
--   IP         threshold（高得多，兜底）：换着账号试（撞库）
-- 计数和封禁表都在共享内存 gw_ban：网关每台机器一个实例，计数是准的；reload 不丢，restart 清空。
-- ★ 只拦登录接口，不拦已登录的请求：公司共用出口 IP 时，原先一个 IP 被封，同网络所有已登录的人
--   全部 403 掉线半小时（多人验证 2026-12-14 #5）。已经登录的人手里有令牌，封他们挡不住撞库。
-- ★ 只数登录接口的 401：访问令牌过期的 401 是前端刷新的正常流程，公司共用出口 IP 时数进去会封掉整个办公室。
-- ★ 登录成功不清零：否则夹一次正确登录就能从头再来。
local cjson = require "cjson.safe"
local errors = require "atlas_gw.errors"
local ip = require "atlas_gw.ip"

local dict = ngx.shared.gw_ban
local _M = {}
local policy = { window = 600, threshold = 100, account_threshold = 10, duration = 1800 }
local allow = {}
-- 账号进共享内存的键：截断，免得乱填的超长账号把表撑大
local MAX_ACCOUNT = 128

function _M.init(p)
  policy = p
  allow = ip.compile(p.allow)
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

local function blocked(until_ts, code, message)
  local left = math.max(1, math.ceil((until_ts - ngx.now()) / 60))
  return errors.exit(403, code, string.format(message, left))
end

function _M.check()
  local addr = ngx.var.remote_addr
  if allowed(addr) then
    return
  end
  local account = account_of()
  ngx.ctx.gw_login_account = account
  local until_ts = dict:get("ban:" .. addr)
  if until_ts then
    return blocked(until_ts, "IP_BLOCKED", "这个网络登录失败的次数太多，暂时不能登录，约 %d 分钟后再试")
  end
  if account then
    until_ts = dict:get("ban:" .. addr .. "|" .. account)
    if until_ts then
      return blocked(until_ts, "LOGIN_BLOCKED", "这个账号登录失败的次数太多，暂时不能登录，约 %d 分钟后再试")
    end
  end
end

-- 计数从第一次失败算起，窗口到了自动清掉（incr 不会续期已有的 key）
local function count(key, threshold)
  local n, err = dict:incr("fail:" .. key, 1, 0, policy.window)
  if not n then
    ngx.log(ngx.ERR, "atlas_gw ban: 记失败次数出错：", err)
    return
  end
  if n >= threshold then
    local until_ts = ngx.now() + policy.duration
    dict:set("ban:" .. key, until_ts, policy.duration)
    dict:delete("fail:" .. key)
    ngx.log(ngx.WARN, "atlas_gw ban: ", key, " 登录失败 ", n, " 次，封到 ", ngx.http_time(math.floor(until_ts)))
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
  if account then
    count(addr .. "|" .. account, policy.account_threshold)
  end
  count(addr, policy.threshold)
end

-- 本机运维：查看、解封
function _M.list()
  local out = {}
  local now = ngx.now()
  for _, key in ipairs(dict:get_keys(0)) do
    local rest = key:match("^ban:(.+)$")
    if rest then
      local until_ts = dict:get(key)
      if until_ts then
        local addr, account = rest:match("^([^|]+)|(.+)$")
        out[#out + 1] = {
          ip = addr or rest,
          account = account,
          ["until"] = ngx.http_time(math.floor(until_ts)),
          minutes_left = math.max(0, math.ceil((until_ts - now) / 60)),
        }
      end
    end
  end
  return out
end

-- 解封一个 IP：连同它上面各个账号的封禁和计数
function _M.unban(addr)
  local was = false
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
