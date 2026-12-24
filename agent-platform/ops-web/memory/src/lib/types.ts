export interface MemoryScope {
  code: string;
  description: string;
  key_fields: string[];
  check_permission: boolean;
  data_code: string | null;
  created_at: string;
  updated_at: string;
}
