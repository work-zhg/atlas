import { http, modelGatewayHttp } from "@/lib/http";

export interface SeedResult {
  agentId: string;
  name: string;
  modelAssigned: boolean;
  sharedToAll: boolean;
  madeDefault: boolean;
}

export async function seedGeneralAgent(model: string, canAssignModel: boolean): Promise<SeedResult> {
  const r = await http.post("/v1/tenant-settings/general-agent", { model });
  let modelAssigned = r.model_ready;
  if (!modelAssigned && canAssignModel) {
    const keys = await modelGatewayHttp.get("/api/v1/keys", { key_type: "client", client_type: "Agent", q: r.agent_id });
    const key = keys.data.find((k) => k.client_code === r.agent_id);
    if (key) {
      const models = [...new Set([...key.models.map((m) => m.name), model])];
      await modelGatewayHttp.put(`/api/v1/keys/${key.id}`, { models });
      modelAssigned = true;
    }
  }
  return {
    agentId: r.agent_id,
    name: r.name,
    modelAssigned,
    sharedToAll: r.shared_to_all,
    madeDefault: r.made_default,
  };
}
