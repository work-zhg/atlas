local csrf = require "atlas_gw.csrf"
local jwt = require "atlas_gw.jwt"

local _M = {}

local SAFE = { GET = true, HEAD = true, OPTIONS = true }

function _M.authenticate(s)
  local carrier, token
  local authz = ngx.var.http_authorization
  if authz then
    token = authz:match("^[Bb][Ee][Aa][Rr][Ee][Rr]%s+(%S+)%s*$")
    if not token then
      return nil, 401, "TOKEN_INVALID", "登录凭据格式不对"
    end
    carrier = "BEARER"
  else
    token = ngx.var["cookie_" .. s.jwt.access_cookie]
    if not token or token == "" then
      return nil, 401, "UNAUTHENTICATED", "请先登录"
    end
    carrier = "COOKIE"
    if not SAFE[ngx.req.get_method()] then
      if not csrf.check(s.jwt) then
        return nil, 403, "CSRF_FAILED", "请求校验失败，请刷新页面后重试"
      end
    elseif ngx.var.http_upgrade and not csrf.same_origin() then
      return nil, 403, "CSRF_FAILED", "请求校验失败，请刷新页面后重试"
    end
  end
  local claims, code = jwt.verify(token, s.jwt)
  if not claims then
    if code == "TOKEN_EXPIRED" then
      return nil, 401, code, "登录已过期"
    end
    return nil, 401, code, "登录凭据无效，请重新登录"
  end
  return { uid = claims.sub, tenant = claims.tid, mcp = claims.mcp == true, carrier = carrier }
end

return _M
