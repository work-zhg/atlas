export interface MarketVersion {
  slug: string;
  version: number;
  status: "published" | "revoked";
  description: string;
  size_bytes: number;
  file_count: number;
  has_scripts: boolean;
  status_reason: string | null;
  published_by: string;
  published_at: string;
}

export interface MarketSkill {
  slug: string;
  latest: number | null;
  description: string | null;
  versions: MarketVersion[];
}
