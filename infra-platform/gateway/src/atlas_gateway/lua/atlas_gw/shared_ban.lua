local redis = require "resty.redis"

local _M = {}
local FAIL = "atlas:gateway:sys:login-fail:"
local BANS = "atlas:gateway:sys:login-bans"
local TIMEOUT_MS = 300
local conf, policy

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

function _M.left(addr, account)
  local res, err = eval(LEFT, 1, BANS, addr, account and (addr .. "|" .. account))
  if not res then
    return nil, err
  end
  return res[1], res[2] or 0
end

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

function _M.unban(addr)
  return eval(UNBAN, 2, FAIL .. addr, BANS, addr)
end

return _M
