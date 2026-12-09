/**
 * 一键创建本租户默认的「通用助手」：服务端按运营维护的配置建好、启用、共享给全公司（根部门含下级）、
 * 企业还没有默认就设为默认（POST /v1/tenant-settings/general-agent，和开通初始化同一个建法）。
 *
 * ★ 建出来的是普通智能体，没有任何「内置智能体」特例：之后和别的智能体一样可以改、可以换掉默认。
 * ★ 模型 Key 建时自动带上全部公有对话模型：选的是公有模型就马上能用。选了私有模型时还要分配，
 *   有模型管理权限就顺手分配；没有的话告诉用户还差这一步、找谁做。
 */
import type { MgKey } from "@/api/model-gateway";
import { http, modelGatewayHttp } from "@/lib/http";

interface GeneralAgentOut {
  agent_id: string;
  name: string;
  created: boolean;
  shared_to_all: boolean;
  made_default: boolean;
  model_ready: boolean;
}

export interface SeedResult {
  agentId: string;
  name: string;
  /** 模型能用了（否则要去「模型 › Key 管理」分配） */
  modelAssigned: boolean;
  /** 共享给了全公司（没找到根部门时为 false） */
  sharedToAll: boolean;
  /** 设成了首页默认（已有默认时不覆盖） */
  madeDefault: boolean;
}

export async function seedGeneralAgent(model: string, canAssignModel: boolean): Promise<SeedResult> {
  const r = await http.post<GeneralAgentOut>("/v1/tenant-settings/general-agent", { model });
  let modelAssigned = r.model_ready;
  if (!modelAssigned && canAssignModel) {
    // 智能体的客户端 Key 随创建建好：类型 Agent、编码 = 智能体 id。在已有的模型上加上选的这个
    const keys = await modelGatewayHttp.get<MgKey[]>("/api/v1/keys", { key_type: "client", client_type: "Agent", q: r.agent_id });
    const key = keys.find((k) => k.client_code === r.agent_id);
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
