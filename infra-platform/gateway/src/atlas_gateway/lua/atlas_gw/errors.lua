local cjson = require "cjson.safe"
local locale = require "atlas_gw.locale"

local _M = {}

function _M.body(code, key, params)
  return cjson.encode({
    code = code,
    message = locale.say(key, params),
    details = {},
    request_id = ngx.var.request_id,
  })
end

function _M.exit(status, code, key, params)
  ngx.status = status
  ngx.header["Content-Type"] = "application/json; charset=utf-8"
  ngx.header["Cache-Control"] = "no-store"
  ngx.say(_M.body(code, key, params))
  return ngx.exit(status)
end

return _M
