import { useEffect, useState } from "react";

/** 打字停下来再查：每敲一个字就查一次后端没必要 */
export function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** 表格一页多少行（服务端分页） */
export const PAGE_SIZE = 20;

/**
 * 服务端分页的页码。filter 是筛选条件（拼成字符串）：条件一变就回到第一页。
 * pagination(total) 直接给 DataTable。
 */
export function usePaging(filter = "") {
  const [at, setAt] = useState({ filter, page: 1 });
  const page = at.filter === filter ? at.page : 1;
  return {
    page,
    pagination: (total: number | undefined) => ({
      current: page,
      pageSize: PAGE_SIZE,
      total,
      onChange: (p: number) => setAt({ filter, page: p }),
      showSizeChanger: false,
      showTotal: (n: number) => `共 ${n} 条`,
      hideOnSinglePage: true,
    }),
    /** 对方不给总数、只说后面还有没有（代码托管实例的项目列表）：能翻到下一页，不写共多少条 */
    openEnded: (hasMore: boolean | undefined, pageSize = PAGE_SIZE) => ({
      current: page,
      pageSize,
      total: page * pageSize + (hasMore ? 1 : 0),
      onChange: (p: number) => setAt({ filter, page: p }),
      showSizeChanger: false,
      hideOnSinglePage: true,
    }),
  };
}

/**
 * 在浏览器里翻页。★ 只给数据本来就得一次取全的列表用（对方接口没有分页、或要拿全部算出来的），
 * 用的地方写清为什么；我们自己库里的列表一律服务端分页。
 */
export const LOCAL_PAGING = {
  pageSize: PAGE_SIZE,
  showSizeChanger: false,
  showTotal: (n: number) => `共 ${n} 条`,
  hideOnSinglePage: true,
};
