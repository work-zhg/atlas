export interface OpInfo {
  id: string;
  module: string;
  code: string;
  name: string;
  source: string;
  roles?: string[];
}

export interface MenuInfo {
  id: string;
  parent_id: string | null;
  type: "dir" | "menu";
  code: string;
  name: string;
  icon: string | null;
  path: string | null;
  is_public: boolean;
  sort: number;
  source: string;
  role_count?: number;
}

export interface DataTypeInfo {
  id: string;
  app_id: string;
  code: string;
  name: string;
  description: string | null;
  data_count?: number;
}

export interface RoleInfo {
  id: string;
  app_id: string;
  code: string;
  name: string;
  description: string | null;
  is_builtin: boolean;
  shared: boolean;
  version: number;
  operation_count?: number;
  operation_ids?: string[];
  menu_ids?: string[];
}
