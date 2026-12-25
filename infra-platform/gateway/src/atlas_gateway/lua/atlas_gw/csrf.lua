local bit = require "bit"

local _M = {}

function _M.same_origin()
  local origin = ngx.var.http_origin
  if origin then
    return origin == ngx.var.scheme .. "://" .. (ngx.var.http_host or "")
  end
  return ngx.var.http_sec_fetch_site == "same-origin"
end

local function equal(a, b)
  if #a ~= #b then
    return false
  end
  local diff = 0
  for i = 1, #a do
    diff = bit.bor(diff, bit.bxor(a:byte(i), b:byte(i)))
  end
  return diff == 0
end

function _M.check(s)
  if not _M.same_origin() then
    return false
  end
  local cookie = ngx.var["cookie_" .. s.csrf_cookie]
  local header = ngx.var["http_" .. s.csrf_header:lower():gsub("-", "_")]
  if not cookie or not header or cookie == "" then
    return false
  end
  return equal(cookie, header)
end

return _M
