local ban = require "atlas_gw.ban"
local cjson = require "cjson.safe"
local keyring = require "atlas_gw.keyring"
local metrics = require "atlas_gw.metrics"

local _M = {}

local function json(status, value)
  ngx.status = status
  ngx.header["Content-Type"] = "application/json; charset=utf-8"
  ngx.say(cjson.encode(value))
  return ngx.exit(status)
end

function _M.readyz()
  local st = keyring.status()
  return json(st.ready and 200 or 503, st)
end

function _M.metrics()
  ngx.header["Content-Type"] = "text/plain; version=0.0.4; charset=utf-8"
  ngx.print(metrics.render())
  return ngx.exit(200)
end

function _M.bans()
  if ngx.req.get_method() ~= "GET" then
    return json(405, { message = "只支持 GET" })
  end
  local list, shared = ban.list()
  setmetatable(list, cjson.array_mt)
  return json(200, { bans = list, shared = shared })
end

function _M.unban(addr)
  if ngx.req.get_method() ~= "DELETE" then
    return json(405, { message = "只支持 DELETE" })
  end
  return json(200, { ip = addr, was_banned = ban.unban(addr) })
end

return _M
