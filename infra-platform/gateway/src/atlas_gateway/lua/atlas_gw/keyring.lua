local cjson = require "cjson.safe"
local b64 = require "ngx.base64"
local ed = require "atlas_gw.ed25519"
local http = require "atlas_gw.http"

local dict = ngx.shared.gw_jwks
local _M = {}
local conf
local parsed = { version = -1, keys = {} }

local function parse(text)
  local doc = cjson.decode(text)
  if type(doc) ~= "table" or type(doc.keys) ~= "table" then
    return nil, "不是 JWKS"
  end
  local out, n = {}, 0
  for _, k in ipairs(doc.keys) do
    if type(k) == "table" and k.kty == "OKP" and k.crv == "Ed25519" and type(k.kid) == "string"
      and type(k.x) == "string" and (k.use == nil or k.use == "sig") and (k.alg == nil or k.alg == "EdDSA") then
      local raw = b64.decode_base64url(k.x)
      if raw and #raw == 32 then
        out[k.kid] = raw
        n = n + 1
      end
    end
  end
  if n == 0 then
    return nil, "里面没有 Ed25519 公钥"
  end
  return out
end

local function store(text)
  local keys, err = parse(text)
  if not keys then
    return nil, err
  end
  if dict:get("jwks") == text then
    return true
  end
  dict:set("jwks", text)
  dict:incr("version", 1, 0)
  return true, "changed"
end

local function write_cache(text)
  local tmp = conf.cache .. ".tmp"
  local f, err = io.open(tmp, "wb")
  if not f then
    ngx.log(ngx.WARN, "atlas_gw keyring: 写不了缓存文件 ", tmp, "：", err)
    return
  end
  f:write(text)
  f:close()
  local ok, rerr = os.rename(tmp, conf.cache)
  if not ok then
    ngx.log(ngx.WARN, "atlas_gw keyring: 换不了缓存文件：", rerr)
  end
end

function _M.init(c)
  conf = c
  local f = io.open(conf.cache, "rb")
  if not f then
    return
  end
  local text = f:read("*a")
  f:close()
  local ok, err = store(text)
  if not ok then
    ngx.log(ngx.WARN, "atlas_gw keyring: 缓存文件不能用（", err, "），等拉取")
  end
end

function _M.refresh()
  if not dict:add("fetching", true, math.ceil(conf.timeout_ms / 1000) + 2) then
    return nil, "别的 worker 正在拉"
  end
  local res, err = http.get(conf.addr, conf.port, conf.host, conf.path, conf.timeout_ms)
  local ok, changed
  if not res then
    ok, changed = nil, err
  elseif res.status ~= 200 then
    ok, changed = nil, "用户中心返回 " .. res.status
  else
    ok, changed = store(res.body)
    if ok then
      dict:set("fetched_at", ngx.now())
      if changed == "changed" then
        write_cache(res.body)
        ngx.log(ngx.NOTICE, "atlas_gw keyring: 公钥集已更新")
      end
    end
  end
  dict:delete("fetching")
  return ok, changed
end

function _M.start()
  if ngx.worker.id() ~= 0 then
    return
  end
  local tick
  tick = function(premature)
    if premature then
      return
    end
    local ok, err = _M.refresh()
    if not ok and err ~= "别的 worker 正在拉" then
      ngx.log(ngx.WARN, "atlas_gw keyring: 拉公钥集失败：", err)
    end
    local delay = dict:get("fetched_at") and conf.refresh or conf.retry
    local tok, terr = ngx.timer.at(delay, tick)
    if not tok then
      ngx.log(ngx.ERR, "atlas_gw keyring: 定时器失败：", terr)
    end
  end
  ngx.timer.at(0, tick)
end

function _M.on_unknown_kid()
  if dict:add("kid_refetch", true, conf.kid_refetch_gap) then
    ngx.timer.at(0, function(premature)
      if not premature then
        _M.refresh()
      end
    end)
  end
end

function _M.key(kid)
  local v = dict:get("version") or 0
  if v ~= parsed.version then
    local keys = {}
    local text = dict:get("jwks")
    local raw = text and parse(text) or {}
    for k, bytes in pairs(raw) do
      local pk, err = ed.public_key(bytes)
      if pk then
        keys[k] = pk
      else
        ngx.log(ngx.WARN, "atlas_gw keyring: 公钥 ", k, " 不能用：", err)
      end
    end
    parsed = { version = v, keys = keys }
  end
  return parsed.keys[kid]
end

function _M.ready()
  return dict:get("jwks") ~= nil
end

function _M.status()
  return {
    ready = _M.ready(),
    version = dict:get("version") or 0,
    fetched_at = dict:get("fetched_at"),
  }
end

return _M
