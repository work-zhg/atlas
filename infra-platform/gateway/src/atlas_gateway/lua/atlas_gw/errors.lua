local cjson = require "cjson.safe"

local _M = {}

function _M.body(code, message)
  return cjson.encode({
    code = code,
    message = message,
    details = {},
    request_id = ngx.var.request_id,
  })
end

function _M.exit(status, code, message)
  ngx.status = status
  ngx.header["Content-Type"] = "application/json; charset=utf-8"
  ngx.header["Cache-Control"] = "no-store"
  ngx.say(_M.body(code, message))
  return ngx.exit(status)
end

return _M
