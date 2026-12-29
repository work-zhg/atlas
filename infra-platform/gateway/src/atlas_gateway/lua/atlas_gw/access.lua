local auth = require "atlas_gw.auth"
local config = require "atlas_gw.config"
local errors = require "atlas_gw.errors"
local keyring = require "atlas_gw.keyring"

local _M = {}

function _M.run()
  local s = config.get()
  if not keyring.ready() then
    return errors.exit(503, "KEYS_UNAVAILABLE", "login.unavailable")
  end
  local id, status, code, message = auth.authenticate(s)
  if not id then
    return errors.exit(status, code, message)
  end
  ngx.var.gw_carrier = id.carrier
  local route = s.routes[ngx.var.gw_route] or {}
  if id.mcp and not route.pending_password_ok then
    return errors.exit(403, "PASSWORD_CHANGE_REQUIRED", "login.changePasswordFirst")
  end
  ngx.var.gw_uid = id.uid
  ngx.var.gw_tenant = id.tenant
end

return _M
