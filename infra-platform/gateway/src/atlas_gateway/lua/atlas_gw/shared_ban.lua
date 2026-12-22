-- 几台网关合起来数登录失败（c4-model/apigateway/code-auth.html）：计数和封禁放在 Redis 里。
--   没配 gateway.ban.redis 就不用它，每台各数各的（ban.lua 的共享内存）。
--   atlas:gateway:sys:login-fail:{ip}   哈希：字段 "" = 这个 IP，字段 = 账号；值 = "次数 窗口开始时刻"
--   atlas:gateway:sys:login-bans        有序集合：成员 = ip 或 ip|账号，分数 = 封到什么时候
-- ★ 时刻一律取 Redis 的钟：各台网关的钟有偏差。
-- ★ 每个函数在 Redis 用不了时返回 nil, err，由 ban.lua 退回本机计数：只会放宽，不会误封。
local redis = require "resty.redis"

local _M = {}
local FAIL = "atlas:gateway:sys:login-fail:"
local BANS = "atlas:gateway:sys:login-bans"
-- 登录要等它：连不上时最多让登录慢这么久（毫秒）
local TIMEOUT_MS = 300
local conf, policy

-- 回 {成员, 次数, …}：这一次失败触发了哪些封禁
local RECORD = [[
local now = tonumber(redis.call('TIME')[1])
local window, duration = tonumber(ARGV[3]), tonumber(ARGV[4])
local out = {}
local function count(field, member, threshold)
  local n, start = 0, now
  local a, b = string.match(redis.call('HGET', KEYS[1], field) or '', '^(%d+) (%d+)$')
  if a and now - tonumber(b) < window then
    n, start = tonumber(a), tonumber(b)
  end
  n = n + 1
  if n < threshold then
    redis.call('HSET', KEYS[1], field, n .. ' ' .. start)
    redis.call('EXPIRE', KEYS[1], window)
    return
  end
  redis.call('HDEL', KEYS[1], field)
  redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', now)
  redis.call('ZADD', KEYS[2], now + duration, member)
  redis.call('EXPIRE', KEYS[2], duration)
  out[#out + 1] = member
  out[#out + 1] = n
end
if ARGV[2] ~= '' then
  count(ARGV[2], ARGV[1] .. '|' .. ARGV[2], tonumber(ARGV[5]))
end
count('', ARGV[1], tonumber(ARGV[6]))
return out
]]

-- 没过期的全部封禁：{成员, 还剩几秒, …}。封禁有几条由登录失败的来源数决定，运维看的，不分页
local LIST = [[
local now = tonumber(redis.call('TIME')[1])
local rows = redis.call('ZRANGEBYSCORE', KEYS[1], '(' .. now, '+inf', 'WITHSCORES')
for i = 2, #rows, 2 do
  rows[i] = tonumber(rows[i]) - now
end
return rows
]]

local LEFT = [[
local now = tonumber(redis.call('TIME')[1])
local out = {}
for i, member in ipairs(ARGV) do
  local s = redis.call('ZSCORE', KEYS[1], member)
  out[i] = s and math.max(0, tonumber(s) - now) or 0
end
return out
]]

local UNBAN = [[
local gone = 0
for _, member in ipairs(redis.call('ZRANGE', KEYS[2], 0, -1)) do
  if member == ARGV[1] or string.sub(member, 1, #ARGV[1] + 1) == ARGV[1] .. '|' then
    gone = gone + redis.call('ZREM', KEYS[2], member)
  end
end
redis.call('DEL', KEYS[1])
return gone
]]

function _M.init(p)
  policy, conf = p, p.redis
end

function _M.enabled()
  return conf ~= nil
end

local function eval(script, nkeys, ...)
  local red = redis:new()
  red:set_timeouts(TIMEOUT_MS, TIMEOUT_MS, TIMEOUT_MS)
  local ok, err = red:connect(conf.host, conf.port)
  if not ok then
    return nil, err
  end
  if red:get_reused_times() == 0 then
    if conf.password then
      ok, err = red:auth(conf.password)
      if not ok then
        red:close()
        return nil, err
      end
    end
    if conf.db ~= 0 then
      ok, err = red:select(conf.db)
      if not ok then
        red:close()
        return nil, err
      end
    end
  end
  local res, rerr = red:eval(script, nkeys, ...)
  if not res then
    red:close()
    return nil, rerr
  end
  red:set_keepalive(60000, 16)
  return res
end

-- 这个 IP、这个 IP 上的这个账号还要封几秒（0 = 没封）
function _M.left(addr, account)
  local res, err = eval(LEFT, 1, BANS, addr, account and (addr .. "|" .. account))
  if not res then
    return nil, err
  end
  return res[1], res[2] or 0
end

-- 记一次失败。回 {{member=, count=}, …}：这次触发的封禁
function _M.record(addr, account)
  local res, err = eval(RECORD, 2, FAIL .. addr, BANS, addr, account or "", policy.window,
    policy.duration, policy.account_threshold, policy.threshold)
  if not res then
    return nil, err
  end
  local out = {}
  for i = 1, #res, 2 do
    out[#out + 1] = { member = res[i], count = res[i + 1] }
  end
  return out
end

-- 回 {{member=, left=还剩几秒}, …}
function _M.list()
  local res, err = eval(LIST, 1, BANS)
  if not res then
    return nil, err
  end
  local out = {}
  for i = 1, #res, 2 do
    out[#out + 1] = { member = res[i], left = tonumber(res[i + 1]) }
  end
  return out
end

-- 解封一个 IP：连同它上面各个账号的封禁和计数。回解了几条
function _M.unban(addr)
  return eval(UNBAN, 2, FAIL .. addr, BANS, addr)
end

return _M
