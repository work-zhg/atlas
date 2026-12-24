/**
 * 各运营应用的页面地址（线上，经 API 网关）。每个应用是单独部署的站点，互相跳转是整页跳转：
 * 用原生 <a>，不能用 Next 的 Link（它会加上自己应用的前缀）。
 *
 * ★ 地址按系统编码定，不另外登记：<编码>-ops-ui。运营中心自己是 opscenter-ui。
 *   scripts/tests/test_ops_ui.py 核对每个登记的系统都有这个站点。
 */
export const OPSCENTER = "opscenter";

export function opsUrl(system: string, path = "/"): string {
  return `/${system === OPSCENTER ? "opscenter-ui" : `${system}-ops-ui`}${path}`;
}
