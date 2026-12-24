export interface SandboxTemplate {
  template_uuid: string;
  code: string;
  description: string;
  server: string;
  version: number;
  published_version: number | null;
  published_at: string | null;
  updated_by: string;
  yaml?: string;
  published_sha?: string | null;
  drifted?: boolean | null;
}
