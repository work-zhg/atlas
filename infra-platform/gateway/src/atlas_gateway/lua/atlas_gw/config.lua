local cjson = require "cjson.safe"

local _M = {}
local settings

function _M.init(path)
  local f, err = io.open(path, "rb")
  if not f then
    error("atlas_gw: 读不到 " .. path .. "：" .. tostring(err))
  end
  local text = f:read("*a")
  f:close()
  local s, derr = cjson.decode(text)
  if type(s) ~= "table" then
    error("atlas_gw: " .. path .. " 不是合法的 JSON：" .. tostring(derr))
  end
  settings = s
  require("atlas_gw.ban").init(s.ban)
  require("atlas_gw.keyring").init(s.jwks)
  require("atlas_gw.locale").init(s.locales, s.texts)
  require("atlas_gw.access")
  require("atlas_gw.admin")
end

function _M.get()
  return settings
end

return _M
