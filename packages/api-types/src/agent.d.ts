// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write agent

export interface paths {
    "/v1/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MeOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/models": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 可选的模型。agent_id：编辑已有的智能体；新建时不给。
         *
         *     按这个智能体的客户端 Key 列出（模型管理方案设计 7.2），与权限类型无关。
         */
        get: {
            parameters: {
                query?: {
                    agent_id?: string | null;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ModelListResponse"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/tools": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 内置工具 + 已接入 MCP 工具。bash 返回 available=false（决策 2）。
         *
         *     经 MCP 网关时，MCP 工具按这个智能体的 Key 列出（公开服务 + 授给它的），与权限类型无关。
         *     agent_id：编辑已有的智能体；新建时不给（还没有 Key，只列公开服务）。
         *     auth_subject：只对知识库有意义，这里不用。
         */
        get: {
            parameters: {
                query?: {
                    agent_id?: string | null;
                    auth_subject?: ("user" | "agent") | null;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ToolListResponse"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/spec-limits": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 编辑器里要提前提示的上限。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SpecLimitsOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/tools/steps": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 对话里把平台工具的调用说成人话（阅读 report.md、运行命令 pnpm test）。只有一份，在 engine 的
         *     工具注册表里；Atlas、TeamFlow、手机端的对话组件都按它显示。
         */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ToolStepsResponse"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/knowledge-sets": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 编辑器里可选的知识集，按这个 Agent 的权限主体列出（参数同 /tools）：
         *     以人为权限 = 当前用户能用的；以 Agent 为权限 = 它的数字员工能用的。
         *     运行时知识库按同一个主体（X-Auth-Uid）判，用不了的知识集跳过。
         */
        get: {
            parameters: {
                query?: {
                    agent_id?: string | null;
                    auth_subject?: ("user" | "agent") | null;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KnowledgeListResponse"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/knowledge-sets/catalog-preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 这些知识集在智能体的提示词里是什么样：只渲染，不读知识库。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CatalogPreviewIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CatalogPreviewOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    /** @description 搜索名称 / 标识 / 描述 */
                    q?: string | null;
                    status?: string | null;
                    /** @description 按模型 id 过滤 */
                    model?: string | null;
                    /** @description mine = 我创建的；shared = 共享给我的；不传 = 全部能看到的 */
                    scope?: ("mine" | "shared") | null;
                    limit?: number;
                    /** @description 上一页的 next_cursor */
                    cursor?: string | null;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentListOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description 创建时同时写入 version 1，status=draft；建数字员工、创建者 = OWNER（数字员工设计 §5.1）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentDetailOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 创建智能体的起点。默认值都在后端；模型留空，前端按这个企业能用的模型填。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentTemplateOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/default": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 首页输入框默认用的智能体（平台配置 platform.default_agent）。
         *
         *     没设、已不是启用状态、或这个人看不到它 → 404：前端退回让用户自己选。
         *     ★ 默认智能体就是普通智能体：能不能看到照常按共享判，这里不开任何口子。
         */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentDetailOut"];
                    };
                };
            };
        };
        /**
         * @description 设为本租户的默认智能体（agent_id 为空 = 取消默认）。只有租户管理员能改：它影响本租户
         *     所有人的首页。
         */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DefaultAgentIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DefaultAgentOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 按 id 批量取：看不到的、不存在的不在结果里（业务系统显示一批智能体用，不逐个取详情）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentBatchIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentBatchOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/share-use": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 让一批人都能用这些智能体：只补没有授权的，已有的级别不动。要补的智能体得是我的（OWNER）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentShareUseIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentShareUseOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentDetailOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /**
         * @description 归档语义：agent 置 archived、其会话一并归档，数字员工停用。
         *
         *     不是物理删除 —— run.agent_version_id 需要 agent_version 存活才能解释历史会话（§5.4）。
         */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentArchivedOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        /** @description ★ 保存即产生新版本并切换 current_version_id，不做原地更新（§5.4）。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentDetailOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/agents/{agent_id}/draft": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 编辑器自动保存草稿：不产生版本，「发布」时才写版本。带上编辑版本（rev），别人改过 → 409。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentDraftIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentDraftOut"];
                    };
                };
            };
        };
        post?: never;
        /** @description 放弃未发布的修改，回到当前版本。rev 同保存草稿：别人改过 → 409。 */
        delete: {
            parameters: {
                query?: {
                    rev?: number | null;
                };
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/editing": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 编辑器开着时每 20 秒调一次：记下「我在编辑」，回其他正在编辑的人（编辑器上提示）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentEditorsOut"];
                    };
                };
            };
        };
        /** @description 关掉编辑器。只去掉自己，不用核对权限。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/publish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 发布：草稿写成新版本，新对话用它。草稿状态的智能体同时启用 —— 启用要所有者。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentPublishIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentDetailOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/preview-thread": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 调试预览用的会话：不进会话列表，里面的每一轮按草稿（没有草稿就是当前版本）运行。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ThreadOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/status": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentStatusUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentDetailOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/auth-subject": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 切换权限类型（数字员工设计 §7.1）：只有 OWNER；只影响之后新建的 run。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AuthSubjectUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentDetailOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/identity": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 「身份」页签：能用它的人都能看 —— 用户有权知道替他干活的 Agent 能碰什么（§8.2）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentIdentityOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/versions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 历史版本，新的在前；不带配置（一份可能几十 KB），看某一版用下面那个接口。 */
        get: {
            parameters: {
                query?: {
                    limit?: number;
                    /** @description 上一页的 next_cursor */
                    cursor?: number | null;
                };
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentVersionListOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/versions/{version}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 某一版的配置（恢复成草稿、对照改了什么）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                    version: number;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentVersionDetailOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/grants": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 谁能用 / 改这个 Agent。能看到它的人都能看；改要 OWNER（用户中心按 operator 再校验一次）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentGrantsOut"];
                    };
                };
            };
        };
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentGrantCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/grants/{acl_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                    acl_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                    acl_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentGrantPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/agents/{agent_id}/bots": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentBotsOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/bots/{channel}/candidates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 归 Agent 平台的机器人，最多 20 个，其余的按名称搜索；taken 是已被其他智能体使用。 */
        get: {
            parameters: {
                query?: {
                    q?: string;
                };
                header?: never;
                path: {
                    agent_id: string;
                    channel: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BotCandidatesOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/bots/{channel}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 选用或更换这个渠道的机器人。机器人在消息服务创建和维护。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                    channel: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentBotIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentBotsOut"];
                    };
                };
            };
        };
        post?: never;
        /** @description 只解除关联，机器人还在消息服务，可以给别的智能体用。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                    channel: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/notifications": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 我的通知，新的在前。 */
        get: {
            parameters: {
                query?: {
                    kind?: components["schemas"]["NotificationKind"] | null;
                    /** @description 只看未读的 */
                    unread?: boolean;
                    page?: number;
                    size?: number;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["NotificationPageOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/notifications/unread": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["UnreadOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/notifications/read": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["NotificationsReadIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/notifications/settings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 我怎么收通知。waiting、ended 是手动对话的提醒：等我处理的、做完了或没做成。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["NotificationSettingsOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["NotificationSettingsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["NotificationSettingsOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scheduled-tasks": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 我的定时任务，新的在前。attention = 等我处理、最近一次没跑成、被系统暂停了的。 */
        get: {
            parameters: {
                query?: {
                    state?: components["schemas"]["TaskFilter"] | null;
                    /** @description 按名称找 */
                    q?: string;
                    page?: number;
                    size?: number;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScheduledTaskPageOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description 带着 id 再建一次，返回已经建好的那个。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ScheduledTaskCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScheduledTaskOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scheduled-tasks/templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 新建时可以选的模板，文字按界面语言给。存下来就是普通任务，以后和模板无关。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TaskTemplateOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scheduled-tasks/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 接下来 5 次是什么时候；和真正触发用同一段计算。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TaskTimeIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TaskTimesOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scheduled-tasks/try": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 现在就跑一次，thread_id 是那段对话。真的会操作网页和文件，只是通知不发出去。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TaskTrialIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TaskFireOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scheduled-tasks/{task_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    task_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScheduledTaskOut"];
                    };
                };
            };
        };
        /** @description 改名以后工作目录不变。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    task_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ScheduledTaskIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScheduledTaskOut"];
                    };
                };
            };
        };
        post?: never;
        /** @description 没跑完的那次一起取消；跑过的对话、通知和工作目录里的文件都留着。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    task_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scheduled-tasks/{task_id}/enable": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    task_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScheduledTaskOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scheduled-tasks/{task_id}/pause": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 以后不再到点运行；正在跑的那次接着跑完。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    task_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScheduledTaskOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scheduled-tasks/{task_id}/copy": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 复制出来的是停用的，有自己的工作目录。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    task_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScheduledTaskOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scheduled-tasks/{task_id}/run": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 现在就跑一次，不影响原来的到点时间；上一次还没结束就报 TASK_STILL_RUNNING。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    task_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TaskFireOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scheduled-tasks/{task_id}/fires": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 运行记录，新的在前。notified = 发过通知的；attention = 等我处理、跳过、没跑成的。 */
        get: {
            parameters: {
                query?: {
                    show?: components["schemas"]["FireFilter"] | null;
                    page?: number;
                    size?: number;
                };
                header?: never;
                path: {
                    task_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TaskFirePageOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scheduled-tasks/{task_id}/notifications": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    page?: number;
                    size?: number;
                };
                header?: never;
                path: {
                    task_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["NotificationPageOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 只列本主体的根会话（权限设计 §7.4）。 */
        get: {
            parameters: {
                query?: {
                    status?: string | null;
                    cursor?: string | null;
                    limit?: number;
                    /** @description 按标题、智能体名、对话内容找 */
                    q?: string | null;
                    /** @description direct = 自己发起的；app = 业务应用（如 TeamFlow）建的；不传 = 全部 */
                    origin?: ("direct" | "app") | null;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ThreadListOut"];
                    };
                };
            };
        };
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ThreadCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ThreadOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 按 id 一次取自己建的几个会话的标题（记忆页的出处）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ThreadBatchIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ThreadBatchOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ThreadOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /**
         * @description 真删：连同整棵子会话树和挂在上面的行（ThreadRepository.delete）。
         *
         *     还有一轮在排队或在跑时 409；挂起中的（等审批、等回答）当场取消后再删。
         */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        /** @description 改标题会把 title_source 置为 manual —— 自动生成不再覆盖它（决策 5）。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ThreadUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ThreadOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/threads/{thread_id}/files": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 会话工作区里的文件 —— 直接列对象存储，包括 acp 子智能体在 Pod 里写的产物。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspaceFilesOut"];
                    };
                };
            };
        };
        /**
         * @description 把请求体原样写成工作目录里的一个文件（覆盖同名）。与 download 对称。
         *
         *     用途：用户给智能体准备输入文件；评测给任务准备初始工作区（doc/agent-eval-design.html）。
         *     ★ 单个文件上限、存储配额与工作空间上传同一套（运行期配置 workspace.*）：工作目录就在工作空间里。
         */
        put: {
            parameters: {
                query: {
                    path: string;
                };
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspacePathOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/files/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 签发文件预览令牌。站点在 GET /v1/previews/{token}/… 下（见 api/v1/previews.py）。
         *
         *     ★ 令牌本身就是访问凭据（预览站点不带 Cookie）：只给会话所有者签发。
         */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PreviewSessionOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/files/download": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 下载工作区里的一个文件（流式，不整个读进内存）。本机 CLI 会话从电脑上现读。 */
        get: {
            parameters: {
                query: {
                    path: string;
                };
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/device-files/changes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 本机 CLI 会话：项目目录里还没提交的改动（git 仓库才有）→ {is_repo, entries}。
         *
         *     「改动」是工作区相对最近一次提交的，包括用户自己改的，不精确对应这个会话做了什么。
         */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChangeList"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/device-files/list": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 本机 CLI 会话：按目录一层层浏览 → {entries: [{name, is_dir, size, modified_at, version}],
         *     truncated}。一层太多时只给前面一部分（truncated）。
         */
        get: {
            parameters: {
                query?: {
                    path?: string;
                };
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DirPage"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/sandbox/exec": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 在会话正在运行的评测档沙箱里执行一条命令，等它结束后返回输出。
         *
         *     用途：评测在 Agent 留下的现场里校验（Terminal-Bench 的 tests/test.sh）。
         *     409 = 没有正在运行的沙箱（不会为它新建）；403 = 不是评测档；503 = 执行途中沙箱没了。
         */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SandboxExecIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SandboxExecOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/context": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 会话的上下文状态：最近一次模型调用的构成与用量、最近一次压缩写的摘要。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ThreadContextOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/compact": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 手动压缩：把前面的对话写成一份摘要，只留最后一轮原样，下一轮生效。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CompactIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CompactedOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 发消息 + 创建 run，立刻返回 run_id；事件走 GET /runs/{id}/events。
         *
         *     同一会话串行。已有运行中的 run 时返回 409；带 interject 的当成中途插话，
         *     等这一步做完交给它，返回的 status 是 waiting。
         *     带 Idempotency-Key 时重复提交返回同一个 run，不会变成两条消息（§11.2）。
         */
        post: {
            parameters: {
                query?: never;
                header?: {
                    "Idempotency-Key"?: string | null;
                };
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RunCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                202: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RunAccepted"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/inputs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 中途插的话里还没交给模型的，和运行没跑完退回来的。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PendingInputList"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/inputs/{input_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** @description 撤回一句插话；已经交给模型的返回 409。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                    input_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        /** @description 改一句还没交给模型的插话；已经交出去的返回 409。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                    input_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["PendingInputChange"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PendingInputOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/threads/{thread_id}/events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 一条会话的 SSE 事件流 —— 该会话下**所有** run 的事件，含子智能体的。
         *
         *     与 `GET /runs/{id}/events` 的三处差别（doc/detail/suspension.html §04）：
         *
         *       · 永不自动结束。终态事件不再是关闭信号 —— 一轮跑完后面还有下一轮。
         *         这是子 run 的过程（含审批弹窗）能被看见的前提。
         *       · id 写 `thread_seq`（会话内单调），不是 run 内的 seq。
         *       · 首连只回放最近 N 条（sse_thread_replay_events）。带游标的重连不受
         *         此限 —— 那时要补的是缺口。
         *
         *     ★ 游标缺省值是 None 而不是 0，两者语义不同：None = 「我没有游标，给我
         *       默认窗口」，0 = 「从头给我」。用 0 当缺省会让每次打开老会话都全量回放。
         */
        get: {
            parameters: {
                query?: {
                    after_seq?: number | null;
                };
                header?: {
                    "Last-Event-ID"?: string | null;
                };
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/viewed": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * @description 页面正显示着这段对话，正在看的人不发「做完了」的提醒。
         *
         *     打开时、一轮结束时各报一次，进行中每 30 秒报一次；页面切到后台就不报。
         */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/messages": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 倒序分页，返回**完整原文**：压缩只改交给模型的那一份，不动原文。 */
        get: {
            parameters: {
                query?: {
                    cursor?: string | null;
                    limit?: number;
                };
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MessageListOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/feedback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 我对这条会话里各条回答的反馈：刷新后按钮仍显示我点过的那个。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["FeedbackListOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/messages/{message_id}/feedback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 有帮助 / 没帮助。再点一次就是改（一个人对一条回答只有一条）。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                    message_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["FeedbackIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["FeedbackOut"];
                    };
                };
            };
        };
        post?: never;
        /** @description 撤回反馈（再点一次已选中的按钮）。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                    message_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    run_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RunOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/trace": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 一轮的归档轨迹（含子 run）—— 历史轮次的工具、委派、审批靠它在对话里重现。
         *
         *     ★ 与会话 SSE 流的分工：SSE 只回放最近一个窗口、只服务进行中的那一轮；
         *       已结束的轮次按需取这里，一轮一次，结果不会再变。
         */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    run_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RunTraceOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 写取消信号；engine 每秒查一次（工具跑着时也查），正在跑的工具随之取消，
         *     然后产出 run.cancelled。
         */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    run_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RunOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/approvals": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 该 run 上还没决策的确认项。
         *
         *     存在的理由是**刷新页面**：审批挂起时用户刷新，实时状态全没了。
         *     SSE 重连虽然会重放 approval.required，但那依赖 Redis 里的事件还在；
         *     这个端点直接查库，是更硬的恢复路径。
         */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    run_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PendingApprovalList"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/decisions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 该 run 上已经有结果的确认项：批准、拒绝还是过期，计划还有批准时选的执行模式。
         *
         *     刷新页面以后，确认卡片靠它写明当时选了什么。
         */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    run_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SettledApprovalList"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/approvals/{approval_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 批准或拒绝一次工具调用、规划模式提交的计划（doc/native-approval-mode-design.html），
         *     或回答智能体提的问题（doc/ask-user-question-design.html）。
         *
         *     拒绝**不终止 run** —— agent 会收到"用户拒绝"（连同用户给的原因）作为工具结果，
         *     可以换个方案继续，而不是整轮白跑。批准计划时要选执行模式（手动 / 自动）。
         */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    run_id: string;
                    approval_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ApprovalDecision"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ApprovalOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/memories/topics": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TopicListOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/memories/topics/{code}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TopicDetailOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /** @description 删除空主题（有条目的先移走或删除）。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        /** @description 修改主题的描述和常驻标记（§7「调整主题」）。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TopicPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TopicOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/memories/entries": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 按主题、来源、状态浏览（§7「查看」）。 */
        get: {
            parameters: {
                query?: {
                    status?: string;
                    topic?: string | null;
                    source?: string | null;
                    q?: string | null;
                    limit?: number;
                    offset?: number;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["EntryListOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description 手动添加（来源记为用户亲自，补记不会改动这类记忆）。主题不存在时按给出的描述新建。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["EntryCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WriteOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/memories/entries/{number}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 一条记忆和它的演变过程（出处、取代链）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    number: number;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["EntryDetailOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /** @description 彻底删除：连同取代链和修订历史，不可恢复（§6.5）。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    number: number;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PurgeOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        /** @description 更正：删除这一条、写入新内容，在一次写入里完成（来源记为用户亲自）。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    number: number;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["EntryUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WriteOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/memories/entries/{number}/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    number: number;
                };
                cookie?: never;
            };
            requestBody?: {
                content: {
                    "application/json": components["schemas"]["EntryRestoreIn"] | null;
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["EntryOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/memories/moves": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MoveIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/memories/revisions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    source?: string | null;
                    limit?: number;
                    offset?: number;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RevisionListOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/memories/revisions/{revision_id}/undo": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 撤销一次写入：撤销新增 = 删除新条目；撤销取代 = 恢复旧条目、删除新条目（§4.7）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    revision_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/memories": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** @description 删除这位用户的全部记忆（整个用户实例，连同用户中心里的授权），不可恢复。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/memories/settings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MemorySettingsOut"];
                    };
                };
            };
        };
        /** @description 暂停优于删除：暂停期间两条写入路径都停止写入，已有记忆照常常驻、照常可以加载。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MemorySettingsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MemorySettingsOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/memories/backfills": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 会话后补记写入了什么（§4.3「上次会话补记了 2 条［查看］」）。unseen=true 只列没看过的。 */
        get: {
            parameters: {
                query?: {
                    unseen?: boolean;
                    limit?: number;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BackfillListOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/memories/backfills/seen": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["BackfillSeenIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BackfillSeenOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/instructions/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InstructionOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["InstructionIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InstructionOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/instructions/tenant": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InstructionOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["InstructionIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InstructionOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/skills": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 技能目录（来自技能应用，经缓存）+ 引用数 + 近 7 天加载次数。编辑器选择器用。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SkillListOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/skills/usage": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    days?: number;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SkillUsageOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/skills/{slug}/references": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 引用该技能的 agent（按当前版本）—— 停用 / 下架前必查。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SkillReferencesOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/mcp/servers": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description ★ 只读快照缓存，不触发发现：管理页不能被一个慢 server 拖住。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["McpServerListOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/mcp/servers/{name}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    name: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["McpServerDetailOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/descriptions/weak": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 哪些技能、哪些服务的描述该改。列表页用，只看测过的，不会开始测试。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WeakDescriptionsOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/descriptions/skills/{slug}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 本人有草稿时是草稿的描述，否则是正在使用的版本的。能修改这个技能的人才能看。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DescriptionOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description 打开页面、上传或者改了描述以后调。测过的直接给结果，没有测过的排上，在后台做。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DescriptionOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/descriptions/services/{name}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 不带测试问题；看某一个工具的用它的 id 取。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    name: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceDescriptionsOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description 已启用的工具和服务说明。没有测过、改过描述的才测。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    name: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceDescriptionsOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/descriptions/{description_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    description_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DescriptionOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/descriptions/{description_id}/questions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 改「应该使用」、加题。以后换了描述接着用这批题；新加的马上试一遍。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    description_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["QuestionsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DescriptionOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/descriptions/{description_id}/suggestion": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 请系统写一段，用同一批题再试一遍。没有比现在好的，suggestion_state 是 no_better。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    description_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DescriptionOut"];
                    };
                };
            };
        };
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    description_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DescriptionOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/directory/users": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description digital=true：连数字员工一起（把知识库共享给某个 Agent 时选它，数字员工设计 §6）。 */
        get: {
            parameters: {
                query?: {
                    q?: string | null;
                    limit?: number;
                    digital?: boolean;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DirectoryUserOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/directory/depts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DirectoryDeptOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/service-models": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceModelOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/service-models/{purpose}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    purpose: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ServiceModelIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceModelOut"];
                    };
                };
            };
        };
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    purpose: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/tenant-settings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantSettingsOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/tenant-settings/general-agent": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 建好、启用、共享给全公司「可使用」；企业还没有首页默认就设为默认。归点按钮的管理员。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["GeneralAgentIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["GeneralAgentOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/credential-owners": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialOwnersOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/credentials": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    owner?: string;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialListOut"];
                    };
                };
            };
        };
        put?: never;
        post: {
            parameters: {
                query?: {
                    owner?: string;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CredentialIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/credentials/inspect-ssh": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SshInspectIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SshInspectOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/credentials/settings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put: {
            parameters: {
                query: {
                    owner: string;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["OwnerSettingIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialOwnerOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/credentials/repo-accounts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    owner?: string;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RepoOverviewOut"];
                    };
                };
            };
        };
        put?: never;
        post: {
            parameters: {
                query: {
                    owner: string;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentRepoAccountIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentRepoAccountOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/credential-sites": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SiteListOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/credential-sites/hosts/{host}/{port}/accept": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 主机身份变了，用户确认是重装、迁移：改用新的。只有用了这台主机的人能点（看得到这条凭据）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    host: string;
                    port: number;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialSiteOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/credentials/{credential_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    credential_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /** @description 登记过代码仓库账号的：按公钥 id 删实例上的公钥；连不上标「待删除」，维护任务再删。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    credential_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    credential_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CredentialPatchIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/credentials/{credential_id}/rotate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 登记过代码仓库账号的：先登记新公钥，再删旧的（凭据库发出的 CredentialRotated）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    credential_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/credentials/{credential_id}/registrations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    credential_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RegisterIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialRegistrationOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/credentials/{credential_id}/registrations/{registration_id}/retry": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    credential_id: string;
                    registration_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialRegistrationOut"] | null;
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/credentials/{credential_id}/registrations/{registration_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** @description 删掉了回 204；coderepo 连不上时回这条登记（待删除），维护任务会再删。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    credential_id: string;
                    registration_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialRegistrationOut"] | null;
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/agents/{agent_id}/credential-summary": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 看得到这个智能体就能看摘要；能不能去设置看是不是所有者。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    agent_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CredentialSummaryOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 占用、配额、单个文件上传上限。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspaceOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace/entries": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 列一层：文件夹（文件数、大小）和文件。hidden = 也列点开头的（会话的内部记录 .atlas）。 */
        get: {
            parameters: {
                query?: {
                    dir?: string;
                    hidden?: boolean;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspaceDirOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 按名称找文件和文件夹（不搜内容）。 */
        get: {
            parameters: {
                query: {
                    q: string;
                    hidden?: boolean;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspaceSearchOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace/files/in": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 这些目录里直接有哪些文件（不含下级目录里的）：上传前判断同名。不存在的目录当成空的。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["WorkspaceDirsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspaceFilePathsOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace/refs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 把这些目录（或它们下面的目录）当工作目录的会话：改名、删除前给用户看。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["WorkspacePathsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspaceRefsOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace/files": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 把请求体原样写成一个文件（覆盖同名；父目录不存在就一并出现）。 */
        put: {
            parameters: {
                query: {
                    path: string;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspacePathOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace/files/download": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query: {
                    path: string;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace/zip": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 把一个文件夹打包成 zip 下载（流式，不含隐藏文件）。path 为空 = 整个工作空间。 */
        get: {
            parameters: {
                query?: {
                    path?: string;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace/folders": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["WorkspaceFolderIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspacePathOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace/move": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 改名 / 移动一个文件或文件夹。有会话以它为工作目录的文件夹不能动（409）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["WorkspaceMoveIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspacePathOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace/delete": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 删一批文件、文件夹（不可恢复）。其中有正在运行的会话的工作目录就一个都不删（409）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["WorkspacePathsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/workspace/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 签发预览令牌，根是这个人的全部文件。站点在 GET /v1/previews/{token}/… 下。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PreviewSessionOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/app-workspaces": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 第一次申请 201，同一个编号再申请 200（拿到的是同一个）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AppWorkspaceIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AppWorkspaceOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/app-workspaces/{space_uuid}/files": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    dir?: string;
                };
                header?: never;
                path: {
                    space_uuid: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspaceDirOut"];
                    };
                };
            };
        };
        /** @description 把请求体原样写成一个文件（覆盖同名）。单个文件的上限和工作空间相同。 */
        put: {
            parameters: {
                query: {
                    path: string;
                };
                header?: never;
                path: {
                    space_uuid: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WorkspacePathOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/app-workspaces/{space_uuid}/files/stat": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    space_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AppWorkspaceStatIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AppWorkspaceStatOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/app-workspaces/{space_uuid}/files/download": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query: {
                    path: string;
                };
                header?: never;
                path: {
                    space_uuid: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/app-workspaces/{space_uuid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** @description 释放过的、没有的也回 204：应用清孤儿时会重试。不需要有人登录，只看调用的应用和租户。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    space_uuid: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/app-workspaces/release": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 一次释放几个（应用删租户时）。规则和单个的一样。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AppWorkspaceReleaseIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/devices/pairing": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PairingCodeOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/devices": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DeviceListOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/devices/choices": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query: {
                    cli_type: string;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DeviceChoiceOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/devices/{device_id}/projects": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description {roots: [{root, exists, entries: [{name, path, is_repo}], truncated}]}。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    device_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ProjectList"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/devices/{device_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    device_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    device_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DeviceRenameIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DeviceOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/devices/{device_id}/default": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    device_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DeviceOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/takeovers/{approval_id}/open": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 可以重复点：同一个接管只开一个窗口。浏览器被闲置回收了，这里重建并导入登录态（要几十秒）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    run_id: string;
                    approval_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TakeoverOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/takeovers/{approval_id}/hand-back": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    run_id: string;
                    approval_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TakeoverNote"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TakeoverOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/takeovers/{approval_id}/decline": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    run_id: string;
                    approval_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TakeoverNote"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TakeoverOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/browser": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BrowserStatusOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/threads/{thread_id}/browser/clipboard": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 人在画面里复制：画面先给浏览器按 Ctrl+C，再取这里。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BrowserClipboard"];
                    };
                };
            };
        };
        /** @description 人在画面里粘贴：画面先调这里，再给浏览器按 Ctrl+V。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["BrowserClipboard"];
                };
            };
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/browser/logins": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 平台保管的登录态（沙箱浏览器）。电脑上的浏览器的登录留在那台电脑上，不在这里。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BrowserLoginList"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/browser/logins/{site}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** @description 只影响以后：库里删掉，正在跑的浏览器里也尽力清掉。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    site: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/tenant-settings/configs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/tenant-settings/configs/{key}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SetIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/tenant-settings/configs/{key}/revisions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigRevisionOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/tenant-settings/configs/{key}/rollback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RollbackIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/tenants/{tenant_uuid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_uuid: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantCreatedOut"];
                    };
                };
            };
        };
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_uuid: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantPurgeOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/tenant-setup": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SetupItemOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/configs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/configs/{key}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SetIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/configs/{key}/revisions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigRevisionOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/configs/{key}/rollback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RollbackIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/jobs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["JobsOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/capacity": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CapacityOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/quotas": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    limit?: number;
                    offset?: number;
                };
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["QuotasOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/quotas/default": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 默认配额是三个系统参数：经应用配置库改（有版本和修订历史）。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["QuotaIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["QuotaOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/quotas/{tenant_uuid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TenantQuotaIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantUsageOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/usage/{tenant_uuid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_uuid: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantUsageOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/sandbox-templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TemplateOut"][];
                    };
                };
            };
        };
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TemplateIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TemplateDetailOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/sandbox-templates/{code}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TemplateDetailOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RevisionIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TemplateDetailOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/sandbox-templates/{code}/publish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TemplateDetailOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/tenant-setup/skills": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SetupSkills"];
                    };
                };
            };
        };
        /** @description 改了只影响以后开通的企业。市场里有没有不核对：开通时装不上的写进结果。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SetupSkillsInput"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SetupSkills"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/tenant-setup/mcp-services": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["McpServicesOut"];
                    };
                };
            };
        };
        /** @description 改了只影响以后开通的企业；已经登记进企业的是企业自己的，不跟着变。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["McpServicesIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["McpServicesOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/tenant-setup/general-agent": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["GeneralAgentTemplateOut"];
                    };
                };
            };
        };
        /** @description 改了只影响以后建的通用助手；已经建好的是企业自己的，不跟着变。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["GeneralAgentTemplateIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["GeneralAgentTemplateOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        AgentArchivedOut: {
            /** @constant */
            archived: true;
            archived_threads: number;
        };
        AgentBatchIn: {
            ids: string[];
        };
        AgentBatchOut: {
            data: components["schemas"]["AgentBriefOut"][];
        };
        AgentBotIn: {
            /** Format: uuid */
            bot_id: string;
        };
        AgentBotOut: {
            /** Format: uuid */
            id: string;
            name: string | null;
            status: string;
            reason: string | null;
            connected: boolean;
            last_in_at: string | null;
        };
        AgentBotsOut: {
            enabled: boolean;
            can_manage: boolean;
            channels: components["schemas"]["AgentChannelOut"][];
        };
        /** @description 按 id 批量取：列表上的摘要，再带上技能名（业务系统的卡片上显示）。 */
        AgentBriefOut: {
            /** Format: uuid */
            id: string;
            slug: string;
            name: string;
            description: string;
            avatar_key: string;
            /** @enum {string} */
            status: "draft" | "enabled" | "archived";
            version: number;
            model: string;
            tool_count: number;
            subagent_count: number;
            /** @enum {string} */
            kind: "native" | "cli";
            placement: ("pod" | "device") | null;
            builtin_tool_count: number;
            skill_count: number;
            mcp_servers: string[];
            subagents: components["schemas"]["SubAgentBriefOut"][];
            /** @enum {string} */
            auth_subject: "user" | "agent";
            digital_employee_uid: string | null;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
            my_level: components["schemas"]["LevelName"] | null;
            mine: boolean;
            owner_name: string | null;
            last_used_at: string | null;
            has_draft: boolean;
            uses_workspace: boolean;
            skills: string[];
        };
        AgentChannelOut: {
            code: string;
            name: string;
            bot: components["schemas"]["AgentBotOut"] | null;
        };
        AgentCreate: {
            slug: string;
            name: string;
            description?: string;
            avatar_key?: string;
            spec: components["schemas"]["AgentSpecInInput"];
            /** @enum {string} */
            auth_subject?: "user" | "agent";
        };
        AgentDetailOut: {
            /** Format: uuid */
            id: string;
            slug: string;
            name: string;
            description: string;
            avatar_key: string;
            /** @enum {string} */
            status: "draft" | "enabled" | "archived";
            version: number;
            model: string;
            tool_count: number;
            subagent_count: number;
            /** @enum {string} */
            kind: "native" | "cli";
            placement: ("pod" | "device") | null;
            builtin_tool_count: number;
            skill_count: number;
            mcp_servers: string[];
            subagents: components["schemas"]["SubAgentBriefOut"][];
            /** @enum {string} */
            auth_subject: "user" | "agent";
            digital_employee_uid: string | null;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
            my_level: components["schemas"]["LevelName"] | null;
            mine: boolean;
            owner_name: string | null;
            last_used_at: string | null;
            has_draft: boolean;
            uses_workspace: boolean;
            spec: {
                [key: string]: unknown;
            };
            draft_spec: {
                [key: string]: unknown;
            } | null;
            draft_updated_at: string | null;
            draft_rev: number;
        };
        /** @description 编辑器自动保存的草稿：只校验结构，引用与引擎规则留到发布时校验。 */
        AgentDraftIn: {
            spec: components["schemas"]["AgentSpecInInput"];
            rev?: number | null;
        };
        AgentDraftOut: {
            rev: number;
        };
        AgentEditorOut: {
            /** Format: uuid */
            user_id: string;
            name: string;
            seen_s: number;
        };
        /** @description 除了自己，还有谁开着这个智能体的编辑器。 */
        AgentEditorsOut: {
            editors: components["schemas"]["AgentEditorOut"][];
        };
        AgentGrantCreate: {
            level: components["schemas"]["GrantLevel"];
            subjects: components["schemas"]["GrantSubjectInput"][];
            include_sub?: boolean;
        };
        AgentGrantPatch: {
            level?: components["schemas"]["GrantLevel"] | null;
            include_sub?: boolean | null;
        };
        AgentGrantsOut: {
            data: components["schemas"]["GrantInfo"][];
            my_level: components["schemas"]["LevelName"];
        };
        /** @description 「身份」页签（数字员工设计 §6.1）：数字员工、权限类型、有效权限摘要。 */
        AgentIdentityOut: {
            /** @enum {string} */
            auth_subject: "user" | "agent";
            digital_employee: components["schemas"]["DigitalEmployeeOut"] | null;
            knowledge: components["schemas"]["KnowledgeAccessOut"][];
            notices: string[];
        };
        AgentListOut: {
            data: components["schemas"]["AgentOut"][];
            next_cursor: string | null;
        };
        AgentOut: {
            /** Format: uuid */
            id: string;
            slug: string;
            name: string;
            description: string;
            avatar_key: string;
            /** @enum {string} */
            status: "draft" | "enabled" | "archived";
            version: number;
            model: string;
            tool_count: number;
            subagent_count: number;
            /** @enum {string} */
            kind: "native" | "cli";
            placement: ("pod" | "device") | null;
            builtin_tool_count: number;
            skill_count: number;
            mcp_servers: string[];
            subagents: components["schemas"]["SubAgentBriefOut"][];
            /** @enum {string} */
            auth_subject: "user" | "agent";
            digital_employee_uid: string | null;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
            my_level: components["schemas"]["LevelName"] | null;
            mine: boolean;
            owner_name: string | null;
            last_used_at: string | null;
            has_draft: boolean;
            uses_workspace: boolean;
        };
        AgentPublishIn: {
            note?: string;
            rev?: number | null;
        };
        AgentRepoAccountIn: {
            instance_id: string;
            username?: string | null;
        };
        /**
         * @description 一键建账号的结果：账号、作为数字员工凭据的那把 SSH 密钥、公钥登记。
         *
         *     登记失败也返回（页面上能重试）。
         */
        AgentRepoAccountOut: {
            account: components["schemas"]["RepoAccountOut"];
            credential: components["schemas"]["CredentialOut"];
            registration: components["schemas"]["CredentialRegistrationOut"];
        };
        /** @description 让这些人都能用这些智能体。 */
        AgentShareUseIn: {
            agent_ids: string[];
            user_ids: string[];
        };
        AgentShareUseOut: {
            granted: number;
        };
        /**
         * @description agent_version.spec 的请求形态。slug / name 由 agent 行提供，不在这里重复。
         *
         *     ★ 快照纪律：新字段必须有默认值 —— agent_version.spec 是历史数据，
         *       加必填会让所有历史快照反序列化失败。守卫见
         *       tests/test_spec_snapshots.py。
         */
        AgentSpecIn: {
            system_prompt: string;
            model: components["schemas"]["ModelSpecIn"];
            tool_names: string[];
            subagents: components["schemas"]["SubAgentSpecIn"][];
            skills: components["schemas"]["SkillRefIn"][];
            limits: components["schemas"]["LimitSpecIn"];
            compaction: components["schemas"]["CompactionSpecIn"];
            /** @enum {string} */
            kind: "native" | "cli";
            cli: components["schemas"]["CliSpecIn"] | null;
            mcp_tool_digests: {
                [key: string]: string;
            };
            /** @enum {string} */
            mcp_drift_policy: "warn" | "block";
            knowledge: components["schemas"]["KnowledgeSpecIn"];
            approval: components["schemas"]["ApprovalSpecIn"];
            sandbox: components["schemas"]["SandboxSpecIn"];
            browser: boolean;
            inspect_screenshot: boolean;
            /** @description 自动选用其他有权用的技能和工具；空 = 按访问资料的身份：使用者的身份开，智能体自己的身份关 */
            auto_select: boolean | null;
            suggested_questions: string[];
            /** @description 完成标准：答完之前按它再查一遍，没做到的接着做；空 = 不查 */
            completion: string;
        };
        /**
         * @description agent_version.spec 的请求形态。slug / name 由 agent 行提供，不在这里重复。
         *
         *     ★ 快照纪律：新字段必须有默认值 —— agent_version.spec 是历史数据，
         *       加必填会让所有历史快照反序列化失败。守卫见
         *       tests/test_spec_snapshots.py。
         */
        AgentSpecInInput: {
            system_prompt?: string;
            model: components["schemas"]["ModelSpecInInput"];
            tool_names?: string[];
            subagents?: components["schemas"]["SubAgentSpecInInput"][];
            skills?: components["schemas"]["SkillRefInInput"][];
            limits?: components["schemas"]["LimitSpecInInput"];
            compaction?: components["schemas"]["CompactionSpecInInput"];
            /** @enum {string} */
            kind?: "native" | "cli";
            cli?: components["schemas"]["CliSpecInInput"] | null;
            mcp_tool_digests?: {
                [key: string]: string;
            };
            /** @enum {string} */
            mcp_drift_policy?: "warn" | "block";
            knowledge?: components["schemas"]["KnowledgeSpecInInput"];
            approval?: components["schemas"]["ApprovalSpecInInput"];
            sandbox?: components["schemas"]["SandboxSpecInInput"];
            browser?: boolean;
            inspect_screenshot?: boolean;
            /** @description 自动选用其他有权用的技能和工具；空 = 按访问资料的身份：使用者的身份开，智能体自己的身份关 */
            auto_select?: boolean | null;
            suggested_questions?: string[];
            /** @description 完成标准：答完之前按它再查一遍，没做到的接着做；空 = 不查 */
            completion?: string;
        };
        AgentStatusUpdate: {
            /** @enum {string} */
            status: "draft" | "enabled" | "archived";
        };
        AgentTemplateOut: {
            id: string;
            name: string;
            description: string;
            avatar_key: string;
            spec: components["schemas"]["AgentSpecIn"];
        };
        /**
         * @description PATCH 语义：保存即产生新版本，不做原地更新（文档 §11.1 / §5.4）。
         *
         *     slug 创建后不可改 —— 它是 API 引用键。
         */
        AgentUpdate: {
            name?: string | null;
            description?: string | null;
            avatar_key?: string | null;
            spec?: components["schemas"]["AgentSpecInInput"] | null;
        };
        AgentVersionDetailOut: {
            /** Format: uuid */
            id: string;
            version: number;
            /** Format: date-time */
            created_at: string;
            note: string;
            spec: {
                [key: string]: unknown;
            };
        };
        AgentVersionListOut: {
            data: components["schemas"]["AgentVersionOut"][];
            next_cursor: number | null;
        };
        /** @description 历史版本列表里的一条：不带配置，看某一版的配置用 AgentVersionDetailOut。 */
        AgentVersionOut: {
            /** Format: uuid */
            id: string;
            version: number;
            /** Format: date-time */
            created_at: string;
            note: string;
        };
        AnswerOut: {
            /** @description 选中了它 */
            used: boolean;
            /** @description 该用时选中、不该用时没选 */
            right: boolean;
            /** @description 选中了哪些，空 = 一个也没选 */
            picked: string[];
        };
        AnyRule: components["schemas"]["EveryInterval"] | components["schemas"]["CalendarTime"] | components["schemas"]["Once"] | components["schemas"]["CronTime"];
        AnyRuleInput: components["schemas"]["EveryIntervalInput"] | components["schemas"]["CalendarTimeInput"] | components["schemas"]["OnceInput"] | components["schemas"]["CronTimeInput"];
        /** @description 业务应用申请一个应用工作空间：编号由应用生成（同一个编号重复申请得到同一个）。 */
        AppWorkspaceIn: {
            /** Format: uuid */
            space_uuid: string;
            title?: string;
        };
        AppWorkspaceOut: {
            /** Format: uuid */
            space_uuid: string;
            app_code: string;
            title: string;
            /** @enum {string} */
            status: "active" | "released";
            created_at: string;
        };
        /** @description 一次释放几个：要逐个删目录，多的由调用方分批。 */
        AppWorkspaceReleaseIn: {
            space_uuids: string[];
        };
        /** @description 提交前查文件在不在：路径相对空间的根。 */
        AppWorkspaceStatIn: {
            paths: string[];
        };
        AppWorkspaceStatOut: {
            missing: string[];
        };
        /** @description §12.2：批准或拒绝。expired 由服务端判定，不接受客户端提交。 */
        ApprovalDecision: {
            /** @enum {string} */
            decision: "approved" | "rejected";
            approval_mode?: ("manual" | "auto") | null;
            feedback?: string | null;
            answers?: components["schemas"]["QuestionAnswerIn"][] | null;
        };
        ApprovalOut: {
            /** Format: uuid */
            approval_id: string;
            /** Format: uuid */
            run_id: string;
            /** @enum {string} */
            decision: "approved" | "rejected" | "expired";
        };
        /**
         * @description 审批模式的默认值与允许范围（doc/native-approval-mode-design.html）。
         *
         *     快照纪律：字段都有默认值 —— 历史快照没有这一段，按「默认自动、允许全部」处理（D8）。
         */
        ApprovalSpecIn: {
            /** @enum {string} */
            default_mode: "plan" | "manual" | "auto";
            allowed_modes: ("plan" | "manual" | "auto")[];
        };
        /**
         * @description 审批模式的默认值与允许范围（doc/native-approval-mode-design.html）。
         *
         *     快照纪律：字段都有默认值 —— 历史快照没有这一段，按「默认自动、允许全部」处理（D8）。
         */
        ApprovalSpecInInput: {
            /** @enum {string} */
            default_mode?: "plan" | "manual" | "auto";
            allowed_modes?: ("plan" | "manual" | "auto")[];
        };
        AuthSubjectUpdate: {
            /** @enum {string} */
            auth_subject: "user" | "agent";
        };
        BackfillListOut: {
            data: components["schemas"]["BackfillOut"][];
        };
        BackfillOut: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            thread_id: string;
            created_at: string;
            seen_at: string | null;
            written: components["schemas"]["BackfillWritten"][];
            split: components["schemas"]["BackfillSplit"][];
        };
        BackfillSeenIn: {
            ids?: string[] | null;
        };
        BackfillSeenOut: {
            updated: number;
        };
        /** @description 补记把一个写满的主题拆成了哪几个。 */
        BackfillSplit: {
            scope: string;
            topic: string;
            into: string[];
        };
        /** @description 补记写进去的一条。 */
        BackfillWritten: {
            scope: string;
            topic: string;
            number: number | null;
            content: string;
            removed: number[];
            revision: string | null;
        };
        BotCandidateOut: {
            /** Format: uuid */
            id: string;
            name: string;
            connected: boolean;
            taken: boolean;
        };
        BotCandidatesOut: {
            items: components["schemas"]["BotCandidateOut"][];
            total: number;
        };
        /** @description 浏览器所在虚拟屏幕的剪贴板：人在画面里粘贴（写）、复制（读）。 */
        BrowserClipboard: {
            text: string;
        };
        BrowserLoginList: {
            items: components["schemas"]["BrowserLoginOut"][];
        };
        /** @description 「我的登录」里的一行：没有内容，只有站点和时间。 */
        BrowserLoginOut: {
            site: string;
            /** Format: date-time */
            captured_at: string;
            captured_from: string | null;
            expires_at: string | null;
            expired: boolean;
        };
        /** @description 这个会话的浏览器在不在跑：在跑才有画面（看画面不为此新建沙箱）。 */
        BrowserStatusOut: {
            running: boolean;
        };
        BuiltinToolOut: {
            name: string;
            display_name: string;
            description: string;
        };
        /** @description 每天、每周、每月的几点几分。weekdays 和 day_of_month 只填一个。 */
        CalendarTime: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "calendar";
            at: components["schemas"]["Clock"][];
            weekdays: components["schemas"]["Weekdays"] | null;
            day_of_month: number | null;
        };
        /** @description 每天、每周、每月的几点几分。weekdays 和 day_of_month 只填一个。 */
        CalendarTimeInput: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "calendar";
            at: components["schemas"]["Clock"][];
            weekdays?: components["schemas"]["Weekdays"] | null;
            day_of_month?: number | null;
        };
        CapacityOut: {
            runs_per_instance: number;
            usage: components["schemas"]["UsageOut"];
        };
        CatalogPreviewIn: {
            sets: components["schemas"]["CatalogPreviewSet"][];
            /** @enum {string} */
            kind?: "native" | "cli";
        };
        /** @description 「可查的知识」这一节的原文：和对话时追加进提示词的是同一段代码生成的。 */
        CatalogPreviewOut: {
            text: string;
            lines: string[];
        };
        CatalogPreviewSet: {
            id: string;
            name: string;
            description?: string;
            datasets?: string[];
        };
        /** @description 一条改动。删除的（D）只有路径，不能预览。 */
        ChangeEntry: {
            path: string;
            status: components["schemas"]["ChangeStatus"];
            size: number | null;
            modified_at: number | null;
            version: string | null;
        };
        /** @description 还没提交的改动（相对最近一次提交），包括电脑主人自己改的，不精确对应这个会话做了什么。 */
        ChangeList: {
            is_repo: boolean;
            entries: components["schemas"]["ChangeEntry"][];
        };
        /** @enum {string} */
        ChangeStatus: "A" | "M" | "D" | "R";
        Channel: string;
        /** @description acp agent 的 CLI 形态。快照纪律：除 cli_type 外都要有默认值。 */
        CliSpecIn: {
            cli_type: string;
            adapter: string;
            image: string;
            /** @enum {string} */
            permission_mode: "manual" | "accept_edits" | "auto" | "plan";
            /** @enum {string} */
            placement: "pod" | "device";
            default_project_dir: string;
            /** @enum {string} */
            model_source: "platform" | "local_login";
        };
        /** @description acp agent 的 CLI 形态。快照纪律：除 cli_type 外都要有默认值。 */
        CliSpecInInput: {
            cli_type: string;
            adapter?: string;
            image?: string;
            /** @enum {string} */
            permission_mode?: "manual" | "accept_edits" | "auto" | "plan";
            /** @enum {string} */
            placement?: "pod" | "device";
            default_project_dir?: string;
            /** @enum {string} */
            model_source?: "platform" | "local_login";
        };
        Clock: string;
        CompactIn: {
            focus?: string;
        };
        CompactedOut: {
            summary: string;
            messages_summarized: number;
            model: string;
        };
        CompactionSpecIn: {
            enabled: boolean;
            trigger_ratio: number;
            target_ratio: number;
            keep_recent_turns: number;
            summarizer_model: string;
            clear_ratio: number;
            keep_recent_tool_results: number;
            restore_files: number;
        };
        CompactionSpecInInput: {
            enabled?: boolean;
            trigger_ratio?: number;
            target_ratio?: number;
            keep_recent_turns?: number;
            summarizer_model?: string;
            clear_ratio?: number;
            keep_recent_tool_results?: number;
            restore_files?: number;
        };
        ConfigOut: {
            key: string;
            type: string;
            /** @description system = 系统参数；tenant = 租户设置 */
            scope: string;
            description: string;
            default: unknown;
            /** @description 库里覆盖的值；null = 用默认值（租户设置：用系统值） */
            value: unknown | null;
            /** @description 租户设置的系统值（看某个租户的值时才有） */
            inherited: unknown | null;
            effective: unknown;
            overridden: boolean;
            restart: boolean;
            /** @description 含有密钥：value、inherited、effective 都是 null，设没设过看 overridden */
            secret: boolean;
            version: number;
            updated_by: string;
            /** Format: date-time */
            updated_at: string;
        };
        ConfigRevisionOut: {
            version: number;
            /** @description null = 默认值；含有密钥的参数一律是 null */
            value: unknown | null;
            /** @description 这一版设了值；false = 用默认值 */
            overridden: boolean;
            note: string;
            changed_by: string;
            /** Format: date-time */
            created_at: string;
        };
        /** @description 上下文里各部分占多少 token（估算）。 */
        ContextComposition: {
            system: number;
            tools: number;
            summary: number;
            conversation: number;
            tool_results: number;
            attachments: number;
        };
        ContextSummaryOut: {
            present: boolean;
            chars: number;
            compact_count: number;
        };
        /** @description 到多少 token 清旧的工具结果、压缩。 */
        ContextThresholds: {
            clear: number;
            compact: number;
        };
        /**
         * @description 添加一条。按类型填：
         *
         *     ssh       sites；粘贴 private_key（+ passphrase）或 generate；可选 register（登记到这些
         *               coderepo 实例上的账号）
         *     token     name、sites、secret；非代码托管网站选 how（bearer | basic + username |
         *               header + header）
         *     password  name、sites（一个）、username、secret
         *     env       name（变量名）、secret（值）、secret_flag（机密）
         *     file      name（~/ 开头的路径）、secret（内容）、note
         */
        CredentialIn: {
            /** @enum {string} */
            kind: "ssh" | "token" | "password" | "env" | "file";
            name?: string | null;
            sites?: components["schemas"]["SiteRefIn"][] | null;
            secret?: string | null;
            private_key?: string | null;
            passphrase?: string | null;
            generate?: boolean;
            username?: string | null;
            how?: components["schemas"]["TokenHow"] | null;
            header?: string | null;
            secret_flag?: boolean | null;
            note?: string | null;
            register?: string[];
        };
        CredentialListOut: {
            owner: components["schemas"]["CredentialOwnerOut"];
            data: components["schemas"]["CredentialOut"][];
            shared: components["schemas"]["SharedCredentialOut"][];
        };
        CredentialOut: {
            /** Format: uuid */
            id: string;
            /** @enum {string} */
            kind: "ssh" | "token" | "password" | "env" | "file";
            name: string;
            enabled: boolean;
            version: number;
            sites: components["schemas"]["CredentialSiteOut"][];
            key_type: string | null;
            fingerprint: string | null;
            public_key: string | null;
            source: components["schemas"]["KeyOrigin"] | null;
            repo: boolean;
            tail: string | null;
            how: components["schemas"]["TokenHow"] | null;
            username: string | null;
            header: string | null;
            secret: boolean | null;
            value: string | null;
            path: string | null;
            lines: number | null;
            note: string | null;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
            last_used_at: string | null;
            registrations: components["schemas"]["CredentialRegistrationOut"][];
        };
        /** @description 一个主体。kind = me | shared | agent；ref 是接口里 owner 参数的写法。 */
        CredentialOwnerOut: {
            /** @enum {string} */
            kind: "me" | "shared" | "agent";
            ref: string;
            name: string;
            count: number;
            can_manage: boolean;
            agent_id: string | null;
            avatar_key: string | null;
            use_shared: boolean | null;
        };
        /** @description 凭据管理的左侧：我、我是所有者的数字员工（以自己的身份运行的）、共享（人人能看，管理员能改）。 */
        CredentialOwnersOut: {
            me: components["schemas"]["CredentialOwnerOut"];
            agents: components["schemas"]["CredentialOwnerOut"][];
            shared: components["schemas"]["CredentialOwnerOut"];
        };
        /** @description 修改：不给的字段不改；secret 不填 = 原文不改。enabled 单独给 = 启用 / 停用。 */
        CredentialPatchIn: {
            enabled?: boolean | null;
            name?: string | null;
            sites?: components["schemas"]["SiteRefIn"][] | null;
            secret?: string | null;
            username?: string | null;
            how?: components["schemas"]["TokenHow"] | null;
            header?: string | null;
            secret_flag?: boolean | null;
            note?: string | null;
        };
        /** @description SSH 密钥登记到了哪个代码仓库账号上（credentials/code-credentials-repo.html）。 */
        CredentialRegistrationOut: {
            /** Format: uuid */
            id: string;
            instance_id: string;
            instance_name: string;
            username: string;
            version: number;
            state: components["schemas"]["RegistrationState"];
            error: string | null;
        };
        /**
         * @description 一个网站。用在凭据上时，SSH 的那几个带主机身份：changed = 身份变了，这一轮暂停它的 SSH。
         *
         *     (source, ref) 是它的标识，原样交回 sites 就是选它。
         */
        CredentialSiteOut: {
            source: components["schemas"]["SiteSourceName"];
            ref: string;
            name: string;
            ssh: string | null;
            hosts: string[];
            code_host: boolean;
            add_key_url: string | null;
            instance_id: string | null;
            can_manage_keys: boolean;
            healthy: boolean;
            changed: boolean;
            fingerprints: string[];
            pending: string[];
        };
        /** @description 智能体编辑页「高级设置 › 访问权限」下的一行摘要。 */
        CredentialSummaryOut: {
            acts_as_itself: boolean;
            count: number;
            use_shared: boolean;
            can_manage: boolean;
            owner_ref: string | null;
        };
        /** @description 五段的 Cron 表达式：分 时 日 月 星期。 */
        CronTime: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "cron";
            expression: string;
        };
        /** @description 五段的 Cron 表达式：分 时 日 月 星期。 */
        CronTimeInput: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "cron";
            expression: string;
        };
        DefaultAgentIn: {
            agent_id?: string | null;
        };
        DefaultAgentOut: {
            agent_id: string | null;
        };
        /** @enum {string} */
        DeliveryReason: "quiet" | "no_bot" | "refused" | "undelivered" | "seen" | "expired";
        /** @enum {string} */
        DeliveryStatus: "pending" | "accepted" | "delivered" | "failed" | "skipped" | "merged";
        /** @enum {string} */
        DescriptionKind: "skill" | "tool" | "service";
        /** @description 一段描述的测试结果。state 为 untested 时还没有排上；questions 只在看单个时给。 */
        DescriptionOut: {
            id: string | null;
            kind: components["schemas"]["DescriptionKind"];
            name: string;
            /** @description 能改的那一段；工具的是企业补充的适用场景 */
            description: string;
            /** @description 挑选时最多读几个字 */
            limit: number;
            state: components["schemas"]["DescriptionState"] | "untested";
            progress: components["schemas"]["DescriptionProgressOut"] | null;
            /** @description 没有测试的原因 */
            problem: components["schemas"]["DescriptionProblemOut"] | null;
            score: components["schemas"]["ScoreOut"] | null;
            suggestion: components["schemas"]["DescriptionSuggestionOut"] | null;
            suggestion_state: components["schemas"]["SuggestionState"];
            questions: components["schemas"]["QuestionOut"][] | null;
        };
        /** @enum {string} */
        DescriptionProblem: "not_configured" | "unavailable";
        DescriptionProblemOut: {
            code: components["schemas"]["DescriptionProblem"];
            message: string;
        };
        DescriptionProgressOut: {
            /** @enum {string} */
            step: "questions" | "testing" | "suggesting";
            done: number;
            total: number;
        };
        /** @enum {string} */
        DescriptionState: "queued" | "running" | "done" | "unavailable";
        DescriptionSuggestionOut: {
            text: string;
            score: components["schemas"]["ScoreOut"];
        };
        /** @description 新建本机 CLI 会话时的一台电脑：只有在线、装了这种 CLI 的能选（selectable）。 */
        DeviceChoiceOut: {
            /** Format: uuid */
            id: string;
            name: string;
            is_default: boolean;
            online: boolean;
            has_cli: boolean;
            selectable: boolean;
            allowed_roots: string[];
        };
        DeviceListOut: {
            data: components["schemas"]["DeviceOut"][];
        };
        DeviceOut: {
            /** Format: uuid */
            id: string;
            name: string;
            is_default: boolean;
            /** @enum {string} */
            status: "online" | "offline";
            os: string | null;
            connector_version: string | null;
            /** Format: date-time */
            paired_at: string;
            last_seen_at: string | null;
            clis: {
                [key: string]: string;
            };
            /** @description 电脑上定的策略（只能在电脑上改）。旧连接器报告的项少一些。 */
            policy: {
                allowed_roots?: string[];
                max_mode?: string;
                max_sessions?: number;
                remote_files?: boolean;
                deny?: string[];
            };
            /** @description 电脑上的浏览器能力。 */
            browser: {
                installed?: boolean;
                version?: string | null;
                missing?: string[];
                running?: boolean;
                remote_view?: boolean;
            };
        };
        DeviceRenameIn: {
            name: string;
        };
        /** @enum {string} */
        DeviceState: "online" | "offline" | "revoked" | "unknown";
        DigitalEmployeeOut: {
            /** Format: uuid */
            id: string;
            account: string | null;
            name: string | null;
            status: components["schemas"]["UserStatus"] | null;
            owner_id: string | null;
        };
        /** @description 目录里的一项；目录没有大小和版本。 */
        DirEntry: {
            name: string;
            is_dir: boolean;
            size: number | null;
            modified_at: number | null;
            version: string | null;
        };
        /** @description 一层目录。以点开头的不列；一层太多时只给前面一部分（truncated）。 */
        DirPage: {
            entries: components["schemas"]["DirEntry"][];
            truncated: boolean;
        };
        DirectoryDeptOut: {
            id: string;
            parent_id: string | null;
            name: string;
        };
        DirectoryUserOut: {
            id: string;
            name: string;
            account: string;
            dept_id: string | null;
            user_type: components["schemas"]["UserType"];
        };
        EntryCreate: {
            topic: string;
            content: string;
            topic_description?: string | null;
            resident?: boolean;
        };
        EntryDetailOut: {
            entry: components["schemas"]["EntryOut"];
            chain: components["schemas"]["EntryOut"][];
        };
        EntryListOut: {
            data: components["schemas"]["EntryOut"][];
            total: number;
        };
        EntryOut: {
            number: number;
            content: string;
            topic: string | null;
            occurred_at: string;
            source: components["schemas"]["MemorySource"] | null;
            origin: {
                [key: string]: unknown;
            } | null;
            status: components["schemas"]["EntryStatus"];
            superseded_by: number | null;
            retired_at: string | null;
            created_at: string | null;
        };
        EntryRestoreIn: {
            topic?: string | null;
        };
        /** @enum {string} */
        EntryStatus: "active" | "deleted";
        /** @description 更正：用新内容取代这一条（来源记为用户亲自，补记不会改动它）。 */
        EntryUpdate: {
            content: string;
            topic?: string | null;
        };
        /** @enum {string} */
        EventType: "run.started" | "run.finished" | "run.failed" | "run.cancelled" | "run.suspended" | "run.resumed" | "thinking.delta" | "thinking.completed" | "message.delta" | "message.completed" | "message.retracted" | "input.taken" | "todos.updated" | "tool.started" | "tool.updated" | "tool.completed" | "tool.failed" | "subagent.started" | "subagent.step" | "subagent.finished" | "file.written" | "file.deleted" | "usage.updated" | "approval.required" | "question.answered" | "takeover.settled" | "context.compacted" | "context.cleared" | "context.usage" | "session.lost" | "stage.started" | "stage.completed" | "agent.mode" | "thread.title_generated" | "skill.loaded" | "skill.skipped" | "mcp.tool_drift" | "mcp.tool_skipped" | "knowledge.skipped" | "memory.skipped" | "model.deprecated";
        /** @description 每隔几分钟一次，从时段开头数起。 */
        EveryInterval: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "interval";
            minutes: number;
            start: components["schemas"]["Clock"];
            end: components["schemas"]["Clock"];
            weekdays: components["schemas"]["Weekdays"];
        };
        /** @description 每隔几分钟一次，从时段开头数起。 */
        EveryIntervalInput: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "interval";
            minutes: number;
            start?: components["schemas"]["Clock"];
            end?: components["schemas"]["Clock"];
            weekdays?: components["schemas"]["Weekdays"];
        };
        FeedbackIn: {
            /** @enum {string} */
            rating: "up" | "down";
            reasons?: ("inaccurate" | "misunderstood" | "verbose" | "wrong_action" | "other")[];
            comment?: string;
        };
        FeedbackListOut: {
            data: components["schemas"]["FeedbackOut"][];
        };
        FeedbackOut: {
            /** Format: uuid */
            message_id: string;
            /** @enum {string} */
            rating: "up" | "down";
            reasons: string[];
            comment: string;
        };
        /** @enum {string} */
        FireFilter: "notified" | "attention";
        /** @enum {string} */
        FireReason: "busy" | "waiting" | "no_access" | "device_offline" | "agent_gone" | "device_gone" | "bad_settings" | "system_busy" | "run_failed";
        /** @enum {string} */
        FireStatus: "pending" | "running" | "waiting" | "done" | "failed" | "not_started" | "skipped" | "cancelled";
        /** @enum {string} */
        FireTrigger: "due" | "manual" | "try";
        GeneralAgentIn: {
            model: string;
        };
        GeneralAgentOut: {
            /** Format: uuid */
            agent_id: string;
            name: string;
            created: boolean;
            shared_to_all: boolean;
            made_default: boolean;
            model_ready: boolean;
        };
        /**
         * @description 通用助手的配置。没改过用这里的默认值（原来前端模板里「通用助手」那份）。
         *
         *     ★ 不含知识集这类各企业不一样的东西：知识库只有「使用者能读的全部」开或关。
         *     ★ 技能、MCP 工具默认空：带哪些由运营在Atlas 运营的「新企业初始化」里配，不写在代码里。
         */
        GeneralAgentTemplate: {
            name: string;
            description: string;
            avatar_key: string;
            system_prompt: string;
            tool_names: string[];
            mcp_tools: string[];
            skills: string[];
            browser: boolean;
            knowledge_all_readable: boolean;
            /** @enum {string} */
            approval_mode: "plan" | "manual" | "auto";
            suggested_questions: string[];
            model_preference: string[];
        };
        GeneralAgentTemplateIn: {
            template: components["schemas"]["GeneralAgentTemplateInput"] | null;
        };
        /**
         * @description 通用助手的配置。没改过用这里的默认值（原来前端模板里「通用助手」那份）。
         *
         *     ★ 不含知识集这类各企业不一样的东西：知识库只有「使用者能读的全部」开或关。
         *     ★ 技能、MCP 工具默认空：带哪些由运营在Atlas 运营的「新企业初始化」里配，不写在代码里。
         */
        GeneralAgentTemplateInput: {
            name?: string;
            description?: string;
            avatar_key?: string;
            system_prompt?: string;
            tool_names?: string[];
            mcp_tools?: string[];
            skills?: string[];
            browser?: boolean;
            knowledge_all_readable?: boolean;
            /** @enum {string} */
            approval_mode?: "plan" | "manual" | "auto";
            suggested_questions?: string[];
            model_preference?: string[];
        };
        GeneralAgentTemplateOut: {
            template: components["schemas"]["GeneralAgentTemplate"];
            customized: boolean;
            builtin: components["schemas"]["GeneralAgentTemplate"];
            tools: components["schemas"]["BuiltinToolOut"][];
        };
        /** @description 一条数据上已有的一条授权。 */
        GrantInfo: {
            id: string;
            permission: components["schemas"]["GrantLevel"];
            subject: components["schemas"]["GrantSubject"];
            include_sub: boolean;
            source: components["schemas"]["GrantOrigin"];
            granted_at: string;
        };
        /** @enum {string} */
        GrantLevel: "READ" | "WRITE" | "OWNER";
        /** @enum {string} */
        GrantOrigin: "api" | "manual";
        /** @description 授给谁：人（含数字员工）或部门。 */
        GrantSubject: {
            type: components["schemas"]["SubjectType"];
            id: string;
            name: string;
            account?: string;
            status?: components["schemas"]["UserStatus"];
            user_type?: components["schemas"]["UserType"];
        };
        GrantSubjectInput: {
            /** @enum {string} */
            type: "user" | "dept";
            id: string;
        };
        InstanceJobOut: {
            type: string;
            description: string;
            /**
             * @description instance = 每个实例各跑一份
             * @constant
             */
            scope: "instance";
            /** @description 两轮之间隔多久（秒） */
            every: number;
            /** @description 每轮在 every 上随机加减的秒数 */
            jitter: number;
            running: boolean;
            /** @description 下一轮大约什么时候开始；正在跑时为空 */
            next_fire_at: string | null;
            runs: number;
            failures: number;
            /** @description 连续失败次数，成功一次就清零 */
            consecutive_failures: number;
            last_started_at: string | null;
            last_finished_at: string | null;
            last_duration_s: number | null;
            last_error: string | null;
        };
        InstanceOut: {
            instance: string;
            /**
             * Format: date-time
             * @description 下面的数是什么时候的
             */
            reported_at: string;
            jobs: components["schemas"]["InstanceJobOut"][];
        };
        InstructionIn: {
            content?: string;
        };
        InstructionOut: {
            scope: components["schemas"]["InstructionScope"];
            content: string;
            updated_at: string | null;
            updated_by: string | null;
            max_chars: number;
        };
        /** @enum {string} */
        InstructionScope: "tenant" | "user";
        Instructions: string;
        JobsOut: {
            /** @description 回应这个请求的实例 */
            instance: string;
            /** @description 回应这个请求的实例上的情况 */
            jobs: components["schemas"]["InstanceJobOut"][];
            /** @description 全部实例，含回应这个请求的 */
            instances: components["schemas"]["InstanceOut"][];
        };
        /** @enum {string} */
        KeyOrigin: "import" | "generate";
        /** @description 选定的一个知识集。 */
        KnowledgeAccessOut: {
            id: string;
            name: string | null;
            readable: boolean | null;
        };
        KnowledgeBaseBrief: {
            id: string;
            name: string;
            description: string | null;
            document_count: number;
        };
        /** @description 权限主体能用的知识集（其中至少有一个库能读）—— 运行时知识库按同一个主体判。 */
        KnowledgeListResponse: {
            data: components["schemas"]["KnowledgeSetInfo"][];
            subject: components["schemas"]["KnowledgeSubjectOut"];
        };
        /** @description 一个可选的知识集：名称、介绍由维护人在知识库里写；datasets 只列权限主体能读的库。 */
        KnowledgeSetInfo: {
            id: string;
            name: string;
            description: string;
            top_k: number;
            datasets: components["schemas"]["KnowledgeBaseBrief"][];
        };
        /**
         * @description 智能体能查的知识：选定的几个知识集（set_ids），或使用者能读的全部知识集。
         *
         *     ★ 知识集归知识库服务（名称、介绍、里面的库由维护人定），这里只记选了哪些。
         *     ★ 快照纪律：旧快照有两种 ——
         *       · 知识集之前：{dataset_ids, mode, scope, top_k, score_threshold, rerank}
         *       · 知识集在智能体里定义时：{sets: [{name, description, dataset_ids, scope, …}]}
         *       旧字段只读入、不写出（exclude）。知识库迁移 k0008 给每个库建了一个**同 id** 的知识集，
         *       所以旧的库 id 原样就是知识集 id；旧配置里有「使用者能读的全部」的，读成全部知识集。
         */
        KnowledgeSpecIn: {
            /** @enum {string} */
            scope: "selected" | "all_readable";
            set_ids: string[];
        };
        /**
         * @description 智能体能查的知识：选定的几个知识集（set_ids），或使用者能读的全部知识集。
         *
         *     ★ 知识集归知识库服务（名称、介绍、里面的库由维护人定），这里只记选了哪些。
         *     ★ 快照纪律：旧快照有两种 ——
         *       · 知识集之前：{dataset_ids, mode, scope, top_k, score_threshold, rerank}
         *       · 知识集在智能体里定义时：{sets: [{name, description, dataset_ids, scope, …}]}
         *       旧字段只读入、不写出（exclude）。知识库迁移 k0008 给每个库建了一个**同 id** 的知识集，
         *       所以旧的库 id 原样就是知识集 id；旧配置里有「使用者能读的全部」的，读成全部知识集。
         */
        KnowledgeSpecInInput: {
            /** @enum {string} */
            scope?: "selected" | "all_readable";
            set_ids?: string[];
        };
        /** @description 编辑器里可选的知识集按谁的权限列出（同 MCP 方案设计 §9.2）。 */
        KnowledgeSubjectOut: {
            /** @enum {string} */
            kind: "user" | "agent";
            uid: string | null;
            notes: string[];
        };
        /** @enum {string} */
        LevelName: "NONE" | "READ" | "WRITE" | "OWNER";
        LimitSpecIn: {
            max_steps: number;
            timeout_s: number;
            max_total_tokens: number;
            tool_concurrency: number;
        };
        LimitSpecInInput: {
            max_steps?: number;
            timeout_s?: number;
            max_total_tokens?: number;
            tool_concurrency?: number;
        };
        /**
         * @description 上游凭据（和 MCP 网关登记文件的 credential 一样）。secret 读出来时不给，只给 secret_tail。
         *
         *     ★ 上游密钥是机密：存进系统参数的是交 KMS 加密后的密文（sealed，密钥 atlas.setup-secret），
         *       不存明文；登记到 MCP 网关时才解开（SetupStore.registrations）。sealed、tail 只由 SetupStore
         *       写，页面传来的不认。
         */
        McpCredential: {
            /** @enum {string} */
            type: "none" | "apikey" | "bearer" | "header" | "basic" | "oauth2" | "metadata" | "mtls";
            key: string | null;
            where: string | null;
            user: string | null;
            token_url: string | null;
            scope: string | null;
            cert: string | null;
            secret: string | null;
            sealed: string | null;
            tail: string | null;
        };
        /**
         * @description 上游凭据（和 MCP 网关登记文件的 credential 一样）。secret 读出来时不给，只给 secret_tail。
         *
         *     ★ 上游密钥是机密：存进系统参数的是交 KMS 加密后的密文（sealed，密钥 atlas.setup-secret），
         *       不存明文；登记到 MCP 网关时才解开（SetupStore.registrations）。sealed、tail 只由 SetupStore
         *       写，页面传来的不认。
         */
        McpCredentialInput: {
            /** @enum {string} */
            type?: "none" | "apikey" | "bearer" | "header" | "basic" | "oauth2" | "metadata" | "mtls";
            key?: string | null;
            where?: string | null;
            user?: string | null;
            token_url?: string | null;
            scope?: string | null;
            cert?: string | null;
            secret?: string | null;
            sealed?: string | null;
            tail?: string | null;
        };
        /** @description 哪个智能体（或它的哪个子智能体）用了这个服务的哪些工具。 */
        McpReferenceOut: {
            /** Format: uuid */
            agent_id: string;
            agent_slug: string;
            agent_name: string;
            agent_version: number;
            subagent: string | null;
            tools: string[];
        };
        McpServerDetailOut: {
            name: string;
            url: string;
            transport: string;
            credential_scope: string;
            headers: {
                [key: string]: string;
            };
            call_timeout_s: number | null;
            enabled: boolean;
            review_required: boolean;
            status: components["schemas"]["McpServerState"];
            error: string | null;
            tools_count: number;
            invalid_tools: number;
            pending_review: number;
            content_hash: string | null;
            fetched_at: string | null;
            changed_at: string | null;
            references: number;
            tools: components["schemas"]["McpToolOut"][];
            removed_tools: string[];
            referenced_by: components["schemas"]["McpReferenceOut"][];
        };
        McpServerListOut: {
            registry: string;
            data: components["schemas"]["McpServerSummary"][];
        };
        /** @enum {string} */
        McpServerState: "ok" | "changed" | "stale" | "error" | "disabled";
        McpServerSummary: {
            name: string;
            url: string;
            transport: string;
            credential_scope: string;
            headers: {
                [key: string]: string;
            };
            call_timeout_s: number | null;
            enabled: boolean;
            review_required: boolean;
            status: components["schemas"]["McpServerState"];
            error: string | null;
            tools_count: number;
            invalid_tools: number;
            pending_review: number;
            content_hash: string | null;
            fetched_at: string | null;
            changed_at: string | null;
            references: number;
        };
        /**
         * @description 新企业要登记的一个 MCP 服务：MCP 网关登记文件的格式（deploy/server/mcp-*.yaml）。
         *
         *     可见性默认公开（企业里的智能体都能用，通用助手建的时候也能带上）；私有的要企业里的所有者
         *     再分配给智能体的 Key。
         */
        McpServiceSpec: {
            /** @enum {string} */
            kind: "mcp" | "rest" | "grpc";
            name: string;
            display_name?: string;
            description?: string;
            /** @enum {string} */
            visibility?: "public" | "private";
            pass_identity?: boolean;
            connection: {
                [key: string]: unknown;
            };
            credential?: components["schemas"]["McpCredentialInput"];
            selected?: string[];
            tools?: components["schemas"]["McpToolSpecInput"][];
        };
        /** @description 读出来给运营中心看的：密钥不回，只给末 4 位。 */
        McpServiceView: {
            /** @enum {string} */
            kind: "mcp" | "rest" | "grpc";
            name: string;
            display_name: string;
            description: string;
            /** @enum {string} */
            visibility: "public" | "private";
            pass_identity: boolean;
            connection: {
                [key: string]: unknown;
            };
            credential: components["schemas"]["McpCredential"];
            selected: string[];
            tools: components["schemas"]["McpToolSpec"][];
            secret_tail: string;
        };
        McpServicesIn: {
            services?: components["schemas"]["McpServiceSpec"][];
        };
        McpServicesOut: {
            services: components["schemas"]["McpServiceView"][];
        };
        /** @description 编辑器里 MCP 工具按谁的权限列出：这个智能体的 MCP Key。只在经 MCP 网关时给出。 */
        McpSubjectOut: {
            /** @enum {string} */
            kind: "user" | "agent";
            key_id: string | null;
            /** @enum {string} */
            key_status: "active" | "blocked" | "none";
            hidden_servers: number;
            notes: string[];
        };
        /** @enum {string} */
        McpToolChange: "added" | "description" | "schema";
        McpToolOut: {
            name: string;
            id: string;
            model_name: string | null;
            description: string;
            digest: string;
            issues: string[];
            /** @enum {string} */
            review_status: "ok" | "invalid" | "pending_review" | "rejected";
            change: components["schemas"]["McpToolChange"] | null;
            previous_description: string | null;
        };
        McpToolSpec: {
            name: string;
            description: string;
            /** @enum {string} */
            effect: "read" | "write" | "destructive";
            mapping: {
                [key: string]: unknown;
            };
        };
        McpToolSpecInput: {
            name: string;
            description?: string;
            /** @enum {string} */
            effect?: "read" | "write" | "destructive";
            mapping: {
                [key: string]: unknown;
            };
        };
        MeOut: {
            id: string;
            name: string;
            account: string | null;
            email: string | null;
            dept: string | null;
            operations: string[];
            data_levels: {
                [key: string]: string;
            };
        };
        MemorySettingsIn: {
            paused: boolean;
        };
        MemorySettingsOut: {
            paused: boolean;
            enabled: boolean;
        };
        /** @enum {string} */
        MemorySource: "user" | "agent" | "backfill";
        /** @description 倒序分页：最新的在前，前端向上滚动加载更旧的。 */
        MessageListOut: {
            data: components["schemas"]["MessageOut"][];
            next_cursor: string | null;
        };
        MessageOut: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            thread_id: string;
            run_id: string | null;
            /** @enum {string} */
            role: "user" | "assistant";
            content: {
                [key: string]: unknown;
            }[];
            /** Format: date-time */
            created_at: string;
        };
        ModelInfo: {
            model: string;
            display_name: string;
            context_window: number;
            max_output_tokens: number;
            params: components["schemas"]["ModelParamInfo"][];
            supports_cache: boolean;
            min_cacheable_tokens: number;
            supports_vision: boolean;
            /** @description 模型平台此刻有能用的线路；false 时调用会报错，选择器置灰不可选 */
            is_available: boolean;
            selectable: boolean;
        };
        /**
         * @description 编辑器里的模型从哪来（模型管理方案设计 7.2）。只在经模型管理平台时给出。
         *
         *     status  none            新建的智能体（还没保存）：列出平台上登记的全部模型
         *             pending_models  客户端 Key 还没分配模型：同上，保存后要等管理员分配才能运行
         *             active          列出 Key 的可用模型
         *             blocked         Key 被停用；no_models 分配的模型都不可用了
         */
        ModelKeyOut: {
            /** @enum {string} */
            status: "none" | "pending_models" | "active" | "blocked" | "no_models";
            notes: string[];
        };
        ModelListResponse: {
            data: components["schemas"]["ModelInfo"][];
            /** @description false 表示取不到模型列表（模型管理平台不可用） */
            gateway_reachable: boolean;
            key: components["schemas"]["ModelKeyOut"] | null;
        };
        /** @description 模型平台上这个模型登记的一个参数：编辑器按它显示要填的项（登记了什么才能填什么）。 */
        ModelParamInfo: {
            key: string;
            type: components["schemas"]["ParamType"];
            label: string;
            description: string;
            custom: boolean;
            choices: components["schemas"]["ParamValue"][] | null;
            choice_labels: {
                [key: string]: string;
            } | null;
            minimum: number | null;
            maximum: number | null;
            default: components["schemas"]["ParamValue"] | null;
        };
        ModelSpecIn: {
            model: string;
            params: {
                [key: string]: components["schemas"]["ParamValue"];
            };
            max_output_tokens: number;
            prompt_cache: boolean;
        };
        ModelSpecInInput: {
            model: string;
            params?: {
                [key: string]: components["schemas"]["ParamValue"];
            };
            max_output_tokens?: number;
            prompt_cache?: boolean;
        };
        MoveIn: {
            entries: number[];
            to_topic: string;
        };
        /** @description 有结果、等本人处理时一定通知；另外两种可以选。站内一定有，channels 只列别的渠道。 */
        NoticeRules: {
            channels: components["schemas"]["Channel"][];
            on_failed: boolean;
            every_run: boolean;
        };
        /** @description 有结果、等本人处理时一定通知；另外两种可以选。站内一定有，channels 只列别的渠道。 */
        NoticeRulesInput: {
            channels?: components["schemas"]["Channel"][];
            on_failed?: boolean;
            every_run?: boolean;
        };
        NotificationDeliveryOut: {
            channel: string;
            status: components["schemas"]["DeliveryStatus"];
            reason: components["schemas"]["DeliveryReason"] | null;
            problem: string | null;
        };
        NotificationItemOut: {
            title: string;
            body: string;
            key: string;
        };
        /** @enum {string} */
        NotificationKind: "result" | "waiting" | "failed" | "paused";
        NotificationOut: {
            /** Format: uuid */
            id: string;
            kind: components["schemas"]["NotificationKind"];
            title: string;
            items: components["schemas"]["NotificationItemOut"][];
            /** @description 点开去哪一页；空 = 那段对话 */
            link: string | null;
            thread_id: string | null;
            /** Format: date-time */
            sent_at: string;
            read: boolean;
            /** @description 已处理、已恢复的时间 */
            settled_at: string | null;
            deliveries: components["schemas"]["NotificationDeliveryOut"][];
        };
        NotificationPageOut: {
            data: components["schemas"]["NotificationOut"][];
            total: number;
        };
        NotificationSettingsIn: {
            waiting: boolean;
            ended: boolean;
            /** @description 新任务默认勾的渠道；空 = 没设过 */
            default_channels?: components["schemas"]["Channel"][] | null;
            quiet_hours?: components["schemas"]["QuietHours"] | null;
        };
        NotificationSettingsOut: {
            waiting: boolean;
            ended: boolean;
            /** @description 新任务默认勾的渠道；空 = 没设过 */
            default_channels: components["schemas"]["Channel"][] | null;
            quiet_hours: components["schemas"]["QuietHours"] | null;
            /** @description 接入了消息服务 */
            enabled: boolean;
        };
        NotificationsReadIn: {
            /** @description 空 = 全部标成已读 */
            ids?: string[] | null;
        };
        /** @description 某一天某一刻，只跑一次。at 是任务时区的当地时间。 */
        Once: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "once";
            at: string;
        };
        /** @description 某一天某一刻，只跑一次。at 是任务时区的当地时间。 */
        OnceInput: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "once";
            at: string;
        };
        /** @description null = 不限。 */
        OwnQuotaOut: {
            running_runs: number | null;
            sandboxes: number | null;
            storage_bytes: number | null;
            is_default: boolean;
        };
        OwnerSettingIn: {
            use_shared: boolean;
        };
        PairingCodeOut: {
            code: string;
            /** Format: date-time */
            expires_at: string;
        };
        /** @enum {string} */
        ParamType: "enum" | "int" | "float" | "bool" | "string";
        ParamValue: string | number | boolean;
        /** @enum {string} */
        PauseReason: "owner" | "once_done" | "agent_gone" | "device_gone";
        /** @description 挂起中的确认。刷新页面后前端靠它把弹窗恢复出来。 */
        PendingApproval: {
            /** Format: uuid */
            id: string;
            tool_name: string;
            args: {
                [key: string]: unknown;
            };
            /** @enum {string} */
            kind: "tool" | "plan" | "question" | "takeover";
            reason: string | null;
            execution_modes: ("plan" | "manual" | "auto")[] | null;
            /** Format: date-time */
            created_at: string;
        };
        PendingApprovalList: {
            data: components["schemas"]["PendingApproval"][];
        };
        PendingInputChange: {
            content: {
                [key: string]: unknown;
            }[];
        };
        PendingInputList: {
            data: components["schemas"]["PendingInputOut"][];
        };
        /** @description 运行中途插的一句话。waiting 还没交给模型；returned 运行没跑完，退回来由用户决定发不发。 */
        PendingInputOut: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            run_id: string;
            content: {
                [key: string]: unknown;
            }[];
            /** @enum {string} */
            status: "waiting" | "returned";
            /** Format: date-time */
            created_at: string;
        };
        /** @description 0 = 不限。 */
        PerPersonOut: {
            running_runs: number;
            sandboxes: number;
            storage_bytes: number;
        };
        /** @description 文件预览站点的入口。base_url 以 / 结尾，文件地址 = base_url + 逐段编码的路径。 */
        PreviewSessionOut: {
            base_url: string;
            /** Format: date-time */
            expires_at: string;
        };
        /** @description 可选的已有项目：允许目录下一层的子目录名和是不是 git 仓库，不往下展开、不读内容。 */
        ProjectChoice: {
            name: string;
            path: string;
            is_repo: boolean;
        };
        ProjectList: {
            roots: components["schemas"]["ProjectRoot"][];
        };
        /** @description 本机允许的一个目录，和它下面能选的项目。 */
        ProjectRoot: {
            root: string;
            exists: boolean;
            entries: components["schemas"]["ProjectChoice"][];
            truncated: boolean;
        };
        PurgeOut: {
            purged: number[];
        };
        /** @description ask_user_question 一题的答案。两项都空 = 这题跳过，交给智能体定。 */
        QuestionAnswerIn: {
            selected?: string[];
            other?: string | null;
        };
        /** @description 带 id 是改「应该使用」，不带是加一题。 */
        QuestionIn: {
            id?: string | null;
            text?: string;
            should_use?: boolean;
        };
        QuestionOut: {
            /** Format: uuid */
            id: string;
            text: string;
            should_use: boolean;
            /** @description 现在的描述试出来的；空 = 还没试 */
            current: components["schemas"]["AnswerOut"] | null;
            /** @description 建议的描述试出来的 */
            suggested: components["schemas"]["AnswerOut"] | null;
        };
        QuestionsIn: {
            questions: components["schemas"]["QuestionIn"][];
        };
        /** @description 免打扰时段，按本人的时区；start 比 end 晚 = 跨过零点。 */
        QuietHours: {
            start: components["schemas"]["_Clock"];
            end: components["schemas"]["_Clock"];
        };
        /** @description null = 不限。 */
        QuotaIn: {
            running_runs?: number | null;
            sandboxes?: number | null;
            storage_bytes?: number | null;
        };
        QuotaOut: {
            running_runs: number | null;
            sandboxes: number | null;
            storage_bytes: number | null;
        };
        QuotasOut: {
            default: components["schemas"]["QuotaOut"];
            tenants: components["schemas"]["TenantQuotaOut"][];
            total: number;
        };
        /** @description 消息里引用的一项：哪个系统的哪一项。只说明「是哪个」，内容由智能体用到时再读。 */
        Reference: {
            /** @description 哪个系统，例如 wiki */
            system: string;
            /** @description 这一项在那个系统里的编号 */
            item: string;
            /** @description 给人看的名称 */
            name: string;
            /** @description 在哪：项目、目录 */
            place?: string;
            /** @description 本站里的地址 */
            href?: string;
            /** @description 选中的内容 */
            quote?: string;
        };
        RegisterIn: {
            instance_id: string;
        };
        /** @enum {string} */
        RegistrationState: "registered" | "failed" | "delete_pending";
        RepoAccountOut: {
            instance_id: string;
            instance_name: string;
            username: string;
            state: components["schemas"]["RepoAccountState"];
            created_by_platform: boolean;
            external: boolean | null;
        };
        /** @enum {string} */
        RepoAccountState: "linked" | "invited";
        /** @description coderepo 接入的一个实例。 */
        RepoInstanceOut: {
            id: string;
            name: string;
            kind: string;
            base_url: string;
            ssh_endpoint: string | null;
            can_create: boolean;
            can_manage_keys: boolean;
            healthy: boolean;
        };
        /** @description 凭据管理页顶部：这个主体在各实例上的账号。enabled 为假 = 没接入代码仓库，页面不显示。 */
        RepoOverviewOut: {
            enabled: boolean;
            instances: components["schemas"]["RepoInstanceOut"][];
            accounts: components["schemas"]["RepoAccountOut"][];
            error: string | null;
        };
        RevisionIn: {
            yaml: string;
            description?: string | null;
        };
        RevisionListOut: {
            data: components["schemas"]["RevisionOut"][];
            total: number;
        };
        RevisionOut: {
            id: string;
            /** @enum {string} */
            kind: "write" | "undo" | "restore" | "move" | "split";
            topic: string | null;
            removed: number[];
            added: number[];
            occurred_at: string;
            source: components["schemas"]["MemorySource"] | null;
            origin: {
                [key: string]: unknown;
            } | null;
            undoes: string | null;
            undone_by: string | null;
            created_at: string;
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        RunAccepted: {
            /** Format: uuid */
            run_id: string;
            /** Format: uuid */
            message_id: string;
            /** @description waiting 是插话：排在这次运行里，message_id 是这句插话的编号 */
            status: ("queued" | "running" | "succeeded" | "failed" | "cancelled" | "interrupted" | "suspended") | "waiting";
        };
        /** @description 发消息 + 创建 run（文档 §11.2）。 */
        RunCreate: {
            /** @description Anthropic content blocks，如 [{'type':'text','text':'...'}] */
            content: {
                [key: string]: unknown;
            }[];
            /** @description 引用了哪些；存在消息的 content 里，类型是 reference */
            references?: components["schemas"]["Reference"][];
            approval_mode?: ("plan" | "manual" | "auto") | null;
            model?: string | null;
            /** @description 正在跑的时候算插话：做完手上这一批就交给模型。不写就返回「正在跑」 */
            interject?: boolean;
        };
        RunOut: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            thread_id: string;
            parent_run_id: string | null;
            /** @enum {string} */
            status: "queued" | "running" | "succeeded" | "failed" | "cancelled" | "interrupted" | "suspended";
            awaiting_user: boolean;
            error_kind: string | null;
            error_message: string | null;
            last_seq: number;
            input_tokens: number;
            output_tokens: number;
            cache_read_tokens: number;
            thinking_tokens: number;
            total_tokens: number;
            step_count: number;
            started_at: string | null;
            finished_at: string | null;
            /** Format: date-time */
            created_at: string;
        };
        /**
         * @description 一轮的归档轨迹（含子 run），按 thread_seq 正序。
         *
         *     ★ 不含 message.delta（归档时就滤掉了），正文由 message.completed 一次给全。
         *     ★ 空列表 = 归档已被清理，前端退回只显示消息正文。
         */
        RunTraceOut: {
            data: components["schemas"]["TraceEvent"][];
        };
        /** @description 在会话正在运行的评测档沙箱里执行一条命令（评测原地校验用）。 */
        SandboxExecIn: {
            command: string;
            cwd?: string | null;
            timeout_s?: number | null;
            files?: components["schemas"]["SandboxFileIn"][];
        };
        SandboxExecOut: {
            exit_code: number | null;
            output: string;
            truncated: boolean;
        };
        SandboxFileIn: {
            path: string;
            content_b64: string;
        };
        /** @description native 的 Shell 沙箱（见 domain/spec.py::SandboxSpec）。快照纪律：字段都有默认值。 */
        SandboxSpecIn: {
            image: string;
            /** @enum {string} */
            profile: "strict" | "bench";
        };
        /** @description native 的 Shell 沙箱（见 domain/spec.py::SandboxSpec）。快照纪律：字段都有默认值。 */
        SandboxSpecInInput: {
            image?: string;
            /** @enum {string} */
            profile?: "strict" | "bench";
        };
        ScheduledTaskCreate: {
            name: components["schemas"]["TaskName"];
            /** Format: uuid */
            agent_id: string;
            /** @description 本机 CLI 智能体在哪台电脑上跑；空 = 默认的那台 */
            device_id?: string | null;
            instructions: components["schemas"]["Instructions"];
            /** @description 空 = 跟智能体走 */
            model?: string | null;
            /** @description 空 = 跟智能体走 */
            approval_mode?: ("plan" | "manual" | "auto") | null;
            time: components["schemas"]["AnyRuleInput"];
            /** @description 空 = 本人的时区 */
            timezone?: components["schemas"]["Timezone"] | null;
            notice?: components["schemas"]["NoticeRulesInput"];
            /** @description 对话里的草稿自带编号：同一份草稿只会建出一个任务 */
            id?: string | null;
            enabled?: boolean;
        };
        ScheduledTaskIn: {
            name: components["schemas"]["TaskName"];
            /** Format: uuid */
            agent_id: string;
            /** @description 本机 CLI 智能体在哪台电脑上跑；空 = 默认的那台 */
            device_id?: string | null;
            instructions: components["schemas"]["Instructions"];
            /** @description 空 = 跟智能体走 */
            model?: string | null;
            /** @description 空 = 跟智能体走 */
            approval_mode?: ("plan" | "manual" | "auto") | null;
            time: components["schemas"]["AnyRuleInput"];
            /** @description 空 = 本人的时区 */
            timezone?: components["schemas"]["Timezone"] | null;
            notice?: components["schemas"]["NoticeRulesInput"];
        };
        ScheduledTaskOut: {
            /** Format: uuid */
            id: string;
            name: string;
            agent: components["schemas"]["TaskAgentOut"];
            device: components["schemas"]["TaskDeviceOut"] | null;
            workspace_dir: string;
            instructions: string;
            model: string | null;
            approval_mode: ("plan" | "manual" | "auto") | null;
            time: components["schemas"]["AnyRule"];
            timezone: string;
            notice: components["schemas"]["NoticeRules"];
            enabled: boolean;
            paused_because: components["schemas"]["PauseReason"] | null;
            next_at: string | null;
            /** @description 没完的那次；都完了就是最近一次 */
            last: components["schemas"]["TaskFireOut"] | null;
            /** Format: date-time */
            created_at: string;
        };
        ScheduledTaskPageOut: {
            data: components["schemas"]["ScheduledTaskOut"][];
            total: number;
        };
        ScoreOut: {
            total: number;
            wrong: number;
            /** @description 答对九成以上 */
            good: boolean;
        };
        ServiceDescriptionsOut: {
            /** @description 启用 2～10 个工具的服务才测它的说明 */
            service: components["schemas"]["DescriptionOut"] | null;
            tools: components["schemas"]["DescriptionOut"][];
        };
        ServiceModelIn: {
            client_type: string;
            client_code: string;
            model: string;
        };
        ServiceModelOut: {
            purpose: string;
            name: string;
            without: string;
            default_client_type: string;
            default_client_code: string;
            client_type: string | null;
            client_code: string | null;
            model: string | null;
            ready: boolean;
            problem: string | null;
        };
        SetIn: {
            value?: unknown | null;
            expected_version: number;
            note?: string;
        };
        SettledApproval: {
            /** Format: uuid */
            approval_id: string;
            /** @enum {string} */
            decision: "approved" | "rejected" | "expired";
            approval_mode: ("plan" | "manual" | "auto") | null;
        };
        SettledApprovalList: {
            data: components["schemas"]["SettledApproval"][];
        };
        SetupItemOut: {
            code: string;
            name: string;
            description: string;
            default_on: boolean;
        };
        SetupOutcomeOut: {
            item: string;
            status: components["schemas"]["SetupStatus"];
            note: string;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
        };
        SetupSkills: {
            skills: string[];
        };
        SetupSkillsInput: {
            skills?: string[];
        };
        /** @enum {string} */
        SetupStatus: "DONE" | "SKIPPED" | "ALREADY";
        /** @description 「我的凭据」下面只读列出的共享凭据：被主体自己同一个位置的那条覆盖了就划掉。 */
        SharedCredentialOut: {
            /** Format: uuid */
            id: string;
            /** @enum {string} */
            kind: "ssh" | "token" | "password" | "env" | "file";
            name: string;
            enabled: boolean;
            version: number;
            sites: components["schemas"]["CredentialSiteOut"][];
            key_type: string | null;
            fingerprint: string | null;
            public_key: string | null;
            source: components["schemas"]["KeyOrigin"] | null;
            repo: boolean;
            tail: string | null;
            how: components["schemas"]["TokenHow"] | null;
            username: string | null;
            header: string | null;
            secret: boolean | null;
            value: string | null;
            path: string | null;
            lines: number | null;
            note: string | null;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
            last_used_at: string | null;
            registrations: components["schemas"]["CredentialRegistrationOut"][];
            overridden_by: string | null;
            partial: boolean;
        };
        SiteListOut: {
            data: components["schemas"]["CredentialSiteOut"][];
            error: string | null;
        };
        /** @description 凭据用于哪个网站：来源 + 来源里的编号（常见站点的名字 / coderepo 实例 id / 主机[:端口]）。 */
        SiteRefIn: {
            source: components["schemas"]["SiteSourceName"];
            ref: string;
        };
        /** @enum {string} */
        SiteSourceName: "builtin" | "coderepo" | "custom";
        SkillListItem: {
            slug: string;
            /** @enum {string} */
            source: "builtin" | "tenant" | "imported" | "market";
            latest: number | null;
            description: string | null;
            has_scripts: boolean | null;
            versions: components["schemas"]["SkillVersionBrief"][];
            references: number;
            loads_7d: number;
            /** @description 选了它会一起装上几个工具 */
            tools: number;
            /** @description 这些工具的说明有多少 token（估算） */
            tool_tokens: number;
        };
        SkillListOut: {
            directory_configured: boolean;
            data: components["schemas"]["SkillListItem"][];
        };
        /**
         * @description agent 引用一个技能。
         *
         *     ★ version=None 只在**请求体**里合法，表示"用当前版本"。服务层在落库
         *       前解析成具体版本号 —— 于是存进 agent_version.spec 的永远是确定版本，
         *       历史 run 可精确复现，技能升级不会悄悄改变已有配置的含义。
         *
         *     ★ 快照纪律（tests/test_spec_snapshots.py）：必填集合只有 slug，
         *       version 必须有默认值。
         */
        SkillRefIn: {
            slug: string;
            version: number | null;
        };
        /**
         * @description agent 引用一个技能。
         *
         *     ★ version=None 只在**请求体**里合法，表示"用当前版本"。服务层在落库
         *       前解析成具体版本号 —— 于是存进 agent_version.spec 的永远是确定版本，
         *       历史 run 可精确复现，技能升级不会悄悄改变已有配置的含义。
         *
         *     ★ 快照纪律（tests/test_spec_snapshots.py）：必填集合只有 slug，
         *       version 必须有默认值。
         */
        SkillRefInInput: {
            slug: string;
            version?: number | null;
        };
        SkillReference: {
            /** Format: uuid */
            agent_id: string;
            agent_slug: string;
            agent_name: string;
            agent_version: number;
            subagent: string | null;
            skill_version: number;
            active_threads: number;
        };
        SkillReferencesOut: {
            data: components["schemas"]["SkillReference"][];
        };
        SkillUsageItem: {
            slug: string;
            version: number;
            /** Format: uuid */
            agent_id: string;
            loads: number;
            completed_runs: number;
        };
        SkillUsageOut: {
            days: number;
            data: components["schemas"]["SkillUsageItem"][];
        };
        SkillVersionBrief: {
            version: number;
            /** @enum {string} */
            status: "published" | "disabled" | "revoked";
        };
        /** @description 保存智能体时服务端会核对的上限：编辑器照它提示，不自己写一份。 */
        SpecLimitsOut: {
            /** @description 一个智能体最多选几个技能 */
            fixed_skills_max: number;
            /** @description 最多几个工具：单独选的和技能自带的合在一起算 */
            fixed_tools_max: number;
            /** @description 这些工具的说明合计最长多少 token */
            fixed_tokens_max: number;
            max_knowledge_sets: number;
            max_suggested_questions: number;
            suggested_question_chars: number;
            completion_chars: number;
        };
        SshInspectIn: {
            private_key: string;
            passphrase?: string | null;
        };
        SshInspectOut: {
            key_type: string;
            fingerprint: string;
            comment: string;
            public_key: string;
        };
        /** @description 委派给谁：卡片上显示「→ claude-code · Auto」。 */
        SubAgentBriefOut: {
            name: string;
            /** @enum {string} */
            kind: "native" | "cli";
            permission_mode: ("manual" | "accept_edits" | "auto" | "plan") | null;
            placement: ("pod" | "device") | null;
        };
        SubAgentSpecIn: {
            name: string;
            description: string;
            system_prompt: string;
            model: components["schemas"]["ModelSpecIn"];
            tool_names: string[];
            skills: components["schemas"]["SkillRefIn"][];
            /** @enum {string} */
            session_mode: "persistent" | "ephemeral";
            compaction: components["schemas"]["CompactionSpecIn"] | null;
            /** @enum {string} */
            kind: "native" | "cli";
            cli: components["schemas"]["CliSpecIn"] | null;
            mcp_tool_digests: {
                [key: string]: string;
            };
            /** @enum {string} */
            mcp_drift_policy: "warn" | "block";
            source_agent_id: string | null;
        };
        SubAgentSpecInInput: {
            name: string;
            description?: string;
            system_prompt?: string;
            model: components["schemas"]["ModelSpecInInput"];
            tool_names?: string[];
            skills?: components["schemas"]["SkillRefInInput"][];
            /** @enum {string} */
            session_mode?: "persistent" | "ephemeral";
            compaction?: components["schemas"]["CompactionSpecInInput"] | null;
            /** @enum {string} */
            kind?: "native" | "cli";
            cli?: components["schemas"]["CliSpecInInput"] | null;
            mcp_tool_digests?: {
                [key: string]: string;
            };
            /** @enum {string} */
            mcp_drift_policy?: "warn" | "block";
            source_agent_id?: string | null;
        };
        /** @enum {string} */
        SubjectType: "USER" | "DEPT";
        /** @enum {string} */
        SuggestionState: "none" | "wanted" | "ready" | "no_better" | "dismissed";
        TakeoverLoginOut: {
            saved: boolean;
            sites: string[];
        };
        /** @description 交还、不处理时人写的一句说明（交给模型）。 */
        TakeoverNote: {
            note?: string | null;
        };
        TakeoverOut: {
            /** Format: uuid */
            approval_id: string;
            /** Format: uuid */
            run_id: string;
            /** Format: uuid */
            thread_id: string;
            /** @enum {string} */
            status: "opened" | "approved" | "rejected";
            login: components["schemas"]["TakeoverLoginOut"] | null;
        };
        TaskAgentOut: {
            /** Format: uuid */
            id: string;
            name: string;
            avatar_key: string;
            /** @enum {string} */
            status: "draft" | "enabled" | "archived";
        };
        TaskDeviceOut: {
            /** Format: uuid */
            id: string;
            name: string;
            revoked: boolean;
        };
        /** @enum {string} */
        TaskFilter: "enabled" | "paused" | "attention";
        /** @description 触发记录：到点一次一条。 */
        TaskFireOut: {
            /** Format: uuid */
            id: string;
            trigger: components["schemas"]["FireTrigger"];
            /** Format: date-time */
            due_at: string;
            /** @description 停机错过、合进这一次的有几次 */
            merged: number;
            status: components["schemas"]["FireStatus"];
            reason: components["schemas"]["FireReason"] | null;
            thread_id: string | null;
            run_id: string | null;
            notified: number;
            finished_at: string | null;
            /** @description 跑了多久 */
            seconds: number | null;
            tokens: number | null;
            /** @description 最后一段回答的开头，或没跑成的原因 */
            said: string | null;
        };
        TaskFirePageOut: {
            data: components["schemas"]["TaskFireOut"][];
            total: number;
        };
        TaskName: string;
        TaskTemplateOut: {
            id: string;
            group: string;
            name: string;
            description: string;
            task_name: string;
            instructions: string;
            time: components["schemas"]["AnyRule"];
            notice: components["schemas"]["NoticeRules"];
            /** @description 会以本人的名义往外发消息，新建时要提醒 */
            acts_for_me: boolean;
        };
        TaskTimeIn: {
            time: components["schemas"]["AnyRuleInput"];
            timezone?: components["schemas"]["Timezone"] | null;
        };
        /** @description 接下来几次。wrong 不为空 = 这个时间用不了，说明为什么。 */
        TaskTimesOut: {
            next: string[];
            timezone: string;
            wrong: string | null;
        };
        /** @description 按还没保存的设置跑一次。通知只显示在对话里，不发出去。 */
        TaskTrialIn: {
            name: components["schemas"]["TaskName"];
            /** Format: uuid */
            agent_id: string;
            /** @description 本机 CLI 智能体在哪台电脑上跑；空 = 默认的那台 */
            device_id?: string | null;
            instructions: components["schemas"]["Instructions"];
            /** @description 空 = 跟智能体走 */
            model?: string | null;
            /** @description 空 = 跟智能体走 */
            approval_mode?: ("plan" | "manual" | "auto") | null;
            time: components["schemas"]["AnyRuleInput"];
            /** @description 空 = 本人的时区 */
            timezone?: components["schemas"]["Timezone"] | null;
            notice?: components["schemas"]["NoticeRulesInput"];
            /** @description 正在编辑的任务：用它的工作目录；新建时空着 */
            task_id?: string | null;
        };
        TemplateDetailOut: {
            /** Format: uuid */
            template_uuid: string;
            code: string;
            description: string;
            server: string;
            version: number;
            published_version: number | null;
            published_at: string | null;
            /** Format: uuid */
            updated_by: string;
            yaml: string;
            published_sha: string | null;
            drifted: boolean | null;
        };
        TemplateIn: {
            code: string;
            description?: string;
            server: string;
            yaml: string;
        };
        TemplateOut: {
            /** Format: uuid */
            template_uuid: string;
            code: string;
            description: string;
            server: string;
            version: number;
            published_version: number | null;
            published_at: string | null;
            /** Format: uuid */
            updated_by: string;
        };
        TenantCreatedOut: {
            tenant_uuid: string;
            setup: components["schemas"]["SetupOutcomeOut"][];
        };
        TenantPurgeOut: {
            deleted: {
                [key: string]: number;
            };
            remaining: boolean;
        };
        TenantQuotaIn: {
            running_runs?: number | null;
            sandboxes?: number | null;
            storage_bytes?: number | null;
            use_default?: boolean;
        };
        TenantQuotaOut: {
            running_runs: number | null;
            sandboxes: number | null;
            storage_bytes: number | null;
            /** Format: uuid */
            tenant_uuid: string;
            is_default: boolean;
            usage: components["schemas"]["UsageOut"];
            updated_by: string | null;
            updated_at: string | null;
        };
        TenantSettingsOut: {
            default_agent: string | null;
            per_person: components["schemas"]["PerPersonOut"];
            quota: components["schemas"]["OwnQuotaOut"];
            usage: components["schemas"]["UsageOut"];
            can_manage: boolean;
        };
        TenantUsageOut: {
            /** Format: uuid */
            tenant_uuid: string;
            quota: components["schemas"]["QuotaOut"];
            is_default: boolean;
            usage: components["schemas"]["UsageOut"];
        };
        /** @description 审批模式（doc/native-approval-mode-design.html）：输入框旁的选择器据此渲染。 */
        ThreadApprovalOut: {
            /** @enum {string} */
            mode: "plan" | "manual" | "auto";
            /** @enum {string} */
            default_mode: "plan" | "manual" | "auto";
            allowed_modes: ("plan" | "manual" | "auto")[];
        };
        ThreadBatchIn: {
            ids: string[];
        };
        ThreadBatchOut: {
            data: components["schemas"]["ThreadBriefOut"][];
        };
        /** @description 给「出处」这类链接用：叫什么、点过去是哪个（子会话点到它的父会话）。 */
        ThreadBriefOut: {
            /** Format: uuid */
            id: string;
            title: string;
            parent_thread_id: string | null;
        };
        ThreadContextOut: {
            usage: {
                tokens: number;
                basis: components["schemas"]["UsageBasis"];
                context_window: number;
                effective_window: number;
                window_assumed?: boolean;
                input_tokens?: number;
                output_tokens?: number;
                thresholds?: components["schemas"]["ContextThresholds"];
                composition?: components["schemas"]["ContextComposition"];
            } | null;
            usage_at: string | null;
            summary: components["schemas"]["ContextSummaryOut"];
        };
        ThreadCreate: {
            /** Format: uuid */
            agent_id: string;
            title?: string;
            memory?: ("on" | "off") | null;
            workspace_dir?: string | null;
            app_workspace?: string | null;
            platform_services?: string[];
            device_id?: string | null;
            project_dir?: string | null;
        };
        /** @description 本机 CLI 会话跑在哪：对话头部显示「设备名 · 本机路径」和在线状态。 */
        ThreadDeviceOut: {
            /** Format: uuid */
            id: string;
            name: string;
            project_dir: string;
            status: components["schemas"]["DeviceState"];
        };
        ThreadListOut: {
            data: components["schemas"]["ThreadOut"][];
            next_cursor: string | null;
        };
        /** @description 主模型（输入框旁的模型选择器据此渲染）。可选的模型按智能体的 Key 列出（GET /v1/models）。 */
        ThreadModelOut: {
            model: string;
            default_model: string;
            switchable: boolean;
        };
        ThreadOut: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            agent_id: string;
            agent_slug: string;
            agent_name: string;
            agent_avatar_key: string;
            /** @enum {string} */
            agent_status: "draft" | "enabled" | "archived";
            title: string;
            /** @enum {string} */
            title_source: "pending" | "generated" | "fallback" | "manual";
            /** @enum {string} */
            status: "active" | "archived" | "ephemeral" | "preview";
            parent_thread_id: string | null;
            subagent_name: string | null;
            /** @enum {string} */
            memory: "on" | "off";
            approval_mode: ("plan" | "manual" | "auto") | null;
            approval: components["schemas"]["ThreadApprovalOut"] | null;
            model: string | null;
            model_choice: components["schemas"]["ThreadModelOut"] | null;
            /** @description 智能体现在启用的技能；列表里不带 */
            skills: string[];
            /** @description 以数字员工为权限的智能体是哪个数字员工；空 = 按使用者本人；列表里不带 */
            acts_as: string | null;
            source_app: string | null;
            workspace_dir: string;
            device: components["schemas"]["ThreadDeviceOut"] | null;
            /** @description 哪个定时任务开的；空 = 普通对话；列表里不带 */
            scheduled_task: components["schemas"]["ThreadTaskOut"] | null;
            subagent_thread_count: number;
            active_run_id: string | null;
            last_run: components["schemas"]["ThreadRunState"] | null;
            message_count: number;
            compact_count: number;
            latest_state: {
                [key: string]: unknown;
            };
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
        };
        /** @description 会话最近一个 run 的状态 —— 列表上的「运行中 / 待审批 / 等待子智能体 / 失败」。 */
        ThreadRunState: {
            /** Format: uuid */
            id: string;
            /** @enum {string} */
            status: "queued" | "running" | "succeeded" | "failed" | "cancelled" | "interrupted" | "suspended";
            waiting: ("subagent" | "approval")[];
            needs_approval: boolean;
        };
        /** @description 开这段对话的定时任务。name 为空 = 任务已经删了。 */
        ThreadTaskOut: {
            /** Format: uuid */
            id: string;
            name: string | null;
        };
        /** @description 重命名会把 title_source 置为 manual —— 之后永不被自动生成覆盖（决策 5）。 */
        ThreadUpdate: {
            title?: string | null;
            status?: ("active" | "archived") | null;
        };
        Timezone: string;
        /** @enum {string} */
        TokenHow: "bearer" | "basic" | "header";
        ToolInfo: {
            name: string;
            /** @enum {string} */
            kind: "builtin" | "mcp";
            display_name: string;
            description: string;
            available: boolean;
            icon: string;
            note: string | null;
            model_tool_names: string[];
            server: string | null;
            digest: string | null;
            review_status: ("ok" | "invalid" | "pending_review" | "rejected") | null;
            /** @description 它的说明有多少 token（估算） */
            tokens: number | null;
        };
        ToolListResponse: {
            data: components["schemas"]["ToolInfo"][];
            mcp_subject: components["schemas"]["McpSubjectOut"] | null;
        };
        /** @description 对话里怎么给人看一次工具调用（engine 的 tool_registry.StepView）。 */
        ToolStepOut: {
            icon: string;
            label: string;
            target: string[];
        };
        /** @description 平台自己的工具（模型侧名）→ 怎么显示。不在里面的（MCP、CLI 自己的工具）原样显示。 */
        ToolStepsResponse: {
            steps: {
                [key: string]: components["schemas"]["ToolStepOut"];
            };
        };
        TopicDetailOut: {
            topic: components["schemas"]["TopicOut"];
            entries: components["schemas"]["EntryOut"][];
        };
        TopicListOut: {
            data: components["schemas"]["TopicOut"][];
            topic_max_chars: number;
        };
        TopicOut: {
            scope: string;
            code: string;
            description: string;
            resident: boolean;
            version: number;
            entry_count: number;
            char_count: number;
            over_limit: boolean;
        };
        TopicPatch: {
            description?: string | null;
            resident?: boolean | null;
        };
        TraceEvent: {
            /** @description run 内单调递增 */
            seq: number;
            /** @description thread 内单调递增，thread 流的游标 */
            thread_seq: number;
            /** Format: uuid */
            run_id: string;
            /** Format: date-time */
            ts: string;
            type: components["schemas"]["EventType"];
            /** @description 0=主 agent，1=子 agent，前端缩进用 */
            depth: number;
            data: {
                [key: string]: unknown;
            };
        };
        UnreadOut: {
            unread: number;
            /** @description 停下来等我处理的定时任务有几个 */
            tasks_waiting: number;
        };
        /** @enum {string} */
        UsageBasis: "usage" | "estimate" | "cli";
        UsageOut: {
            running_runs: number;
            sandboxes: number;
            storage_bytes: number;
        };
        /** @enum {string} */
        UserStatus: "active" | "disabled";
        /** @enum {string} */
        UserType: "human" | "digital";
        /** @description 测试结果不好、又写出了更好的。没有测过的不在里面。 */
        WeakDescriptionsOut: {
            skills: string[];
            /** @description 服务标识 → 几处，工具和服务说明各算一处 */
            services: {
                [key: string]: number;
            };
        };
        /** @enum {integer} */
        Weekday: 1 | 2 | 3 | 4 | 5 | 6 | 7;
        Weekdays: components["schemas"]["Weekday"][];
        WorkspaceDirOut: {
            dir: string;
            dirs: components["schemas"]["WorkspaceFolder"][];
            files: components["schemas"]["WorkspaceEntryFile"][];
            truncated: boolean;
        };
        /** @description 一批目录，空串是根。更多的由调用方分批。 */
        WorkspaceDirsIn: {
            dirs: string[];
        };
        WorkspaceEntryFile: {
            name: string;
            path: string;
            size: number;
            modified_at: string | null;
            etag: string | null;
        };
        WorkspaceFile: {
            path: string;
            size: number;
            modified_at: string | null;
            etag: string | null;
        };
        WorkspaceFilePathsOut: {
            paths: string[];
        };
        /** @description 会话工作区里的文件（右侧「文件」面板）。子会话看的是父会话的工作区（共享）。 */
        WorkspaceFilesOut: {
            configured: boolean;
            data: components["schemas"]["WorkspaceFile"][];
            truncated: boolean;
        };
        WorkspaceFolder: {
            name: string;
            path: string;
            files: number;
            size: number;
            modified_at: string | null;
        };
        WorkspaceFolderIn: {
            path: string;
        };
        WorkspaceMoveIn: {
            src: string;
            dst: string;
        };
        /** @description 概况：占用、配额、单个文件上传上限（运行期配置 workspace.*）。 */
        WorkspaceOut: {
            configured: boolean;
            used_bytes: number;
            files: number;
            quota_bytes: number;
            upload_max_bytes: number;
        };
        WorkspacePathOut: {
            path: string;
            size: number | null;
        };
        /** @description 一批文件、文件夹。更多的由调用方分批。 */
        WorkspacePathsIn: {
            paths: string[];
        };
        WorkspaceRefThread: {
            /** Format: uuid */
            id: string;
            title: string;
            workspace_dir: string;
            running: boolean;
        };
        /** @description 把这个路径（或它下面的目录）当工作目录的会话（根会话）。 */
        WorkspaceRefsOut: {
            threads: components["schemas"]["WorkspaceRefThread"][];
        };
        WorkspaceSearchFolder: {
            name: string;
            path: string;
        };
        WorkspaceSearchOut: {
            dirs: components["schemas"]["WorkspaceSearchFolder"][];
            files: components["schemas"]["WorkspaceEntryFile"][];
            truncated: boolean;
        };
        WriteOut: {
            number: number | null;
            revision: string | null;
            removed: number[];
        };
        _Clock: string;
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AgentArchivedOut = components['schemas']['AgentArchivedOut'];
export type AgentBatchIn = components['schemas']['AgentBatchIn'];
export type AgentBatchOut = components['schemas']['AgentBatchOut'];
export type AgentBotIn = components['schemas']['AgentBotIn'];
export type AgentBotOut = components['schemas']['AgentBotOut'];
export type AgentBotsOut = components['schemas']['AgentBotsOut'];
export type AgentBriefOut = components['schemas']['AgentBriefOut'];
export type AgentChannelOut = components['schemas']['AgentChannelOut'];
export type AgentCreate = components['schemas']['AgentCreate'];
export type AgentDetailOut = components['schemas']['AgentDetailOut'];
export type AgentDraftIn = components['schemas']['AgentDraftIn'];
export type AgentDraftOut = components['schemas']['AgentDraftOut'];
export type AgentEditorOut = components['schemas']['AgentEditorOut'];
export type AgentEditorsOut = components['schemas']['AgentEditorsOut'];
export type AgentGrantCreate = components['schemas']['AgentGrantCreate'];
export type AgentGrantPatch = components['schemas']['AgentGrantPatch'];
export type AgentGrantsOut = components['schemas']['AgentGrantsOut'];
export type AgentIdentityOut = components['schemas']['AgentIdentityOut'];
export type AgentListOut = components['schemas']['AgentListOut'];
export type AgentOut = components['schemas']['AgentOut'];
export type AgentPublishIn = components['schemas']['AgentPublishIn'];
export type AgentRepoAccountIn = components['schemas']['AgentRepoAccountIn'];
export type AgentRepoAccountOut = components['schemas']['AgentRepoAccountOut'];
export type AgentShareUseIn = components['schemas']['AgentShareUseIn'];
export type AgentShareUseOut = components['schemas']['AgentShareUseOut'];
export type AgentSpecIn = components['schemas']['AgentSpecIn'];
export type AgentSpecInInput = components['schemas']['AgentSpecInInput'];
export type AgentStatusUpdate = components['schemas']['AgentStatusUpdate'];
export type AgentTemplateOut = components['schemas']['AgentTemplateOut'];
export type AgentUpdate = components['schemas']['AgentUpdate'];
export type AgentVersionDetailOut = components['schemas']['AgentVersionDetailOut'];
export type AgentVersionListOut = components['schemas']['AgentVersionListOut'];
export type AgentVersionOut = components['schemas']['AgentVersionOut'];
export type AnswerOut = components['schemas']['AnswerOut'];
export type AnyRule = components['schemas']['AnyRule'];
export type AnyRuleInput = components['schemas']['AnyRuleInput'];
export type AppWorkspaceIn = components['schemas']['AppWorkspaceIn'];
export type AppWorkspaceOut = components['schemas']['AppWorkspaceOut'];
export type AppWorkspaceReleaseIn = components['schemas']['AppWorkspaceReleaseIn'];
export type AppWorkspaceStatIn = components['schemas']['AppWorkspaceStatIn'];
export type AppWorkspaceStatOut = components['schemas']['AppWorkspaceStatOut'];
export type ApprovalDecision = components['schemas']['ApprovalDecision'];
export type ApprovalOut = components['schemas']['ApprovalOut'];
export type ApprovalSpecIn = components['schemas']['ApprovalSpecIn'];
export type ApprovalSpecInInput = components['schemas']['ApprovalSpecInInput'];
export type AuthSubjectUpdate = components['schemas']['AuthSubjectUpdate'];
export type BackfillListOut = components['schemas']['BackfillListOut'];
export type BackfillOut = components['schemas']['BackfillOut'];
export type BackfillSeenIn = components['schemas']['BackfillSeenIn'];
export type BackfillSeenOut = components['schemas']['BackfillSeenOut'];
export type BackfillSplit = components['schemas']['BackfillSplit'];
export type BackfillWritten = components['schemas']['BackfillWritten'];
export type BotCandidateOut = components['schemas']['BotCandidateOut'];
export type BotCandidatesOut = components['schemas']['BotCandidatesOut'];
export type BrowserClipboard = components['schemas']['BrowserClipboard'];
export type BrowserLoginList = components['schemas']['BrowserLoginList'];
export type BrowserLoginOut = components['schemas']['BrowserLoginOut'];
export type BrowserStatusOut = components['schemas']['BrowserStatusOut'];
export type BuiltinToolOut = components['schemas']['BuiltinToolOut'];
export type CalendarTime = components['schemas']['CalendarTime'];
export type CalendarTimeInput = components['schemas']['CalendarTimeInput'];
export type CapacityOut = components['schemas']['CapacityOut'];
export type CatalogPreviewIn = components['schemas']['CatalogPreviewIn'];
export type CatalogPreviewOut = components['schemas']['CatalogPreviewOut'];
export type CatalogPreviewSet = components['schemas']['CatalogPreviewSet'];
export type ChangeEntry = components['schemas']['ChangeEntry'];
export type ChangeList = components['schemas']['ChangeList'];
export type ChangeStatus = components['schemas']['ChangeStatus'];
export type Channel = components['schemas']['Channel'];
export type CliSpecIn = components['schemas']['CliSpecIn'];
export type CliSpecInInput = components['schemas']['CliSpecInInput'];
export type Clock = components['schemas']['Clock'];
export type CompactIn = components['schemas']['CompactIn'];
export type CompactedOut = components['schemas']['CompactedOut'];
export type CompactionSpecIn = components['schemas']['CompactionSpecIn'];
export type CompactionSpecInInput = components['schemas']['CompactionSpecInInput'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type ContextComposition = components['schemas']['ContextComposition'];
export type ContextSummaryOut = components['schemas']['ContextSummaryOut'];
export type ContextThresholds = components['schemas']['ContextThresholds'];
export type CredentialIn = components['schemas']['CredentialIn'];
export type CredentialListOut = components['schemas']['CredentialListOut'];
export type CredentialOut = components['schemas']['CredentialOut'];
export type CredentialOwnerOut = components['schemas']['CredentialOwnerOut'];
export type CredentialOwnersOut = components['schemas']['CredentialOwnersOut'];
export type CredentialPatchIn = components['schemas']['CredentialPatchIn'];
export type CredentialRegistrationOut = components['schemas']['CredentialRegistrationOut'];
export type CredentialSiteOut = components['schemas']['CredentialSiteOut'];
export type CredentialSummaryOut = components['schemas']['CredentialSummaryOut'];
export type CronTime = components['schemas']['CronTime'];
export type CronTimeInput = components['schemas']['CronTimeInput'];
export type DefaultAgentIn = components['schemas']['DefaultAgentIn'];
export type DefaultAgentOut = components['schemas']['DefaultAgentOut'];
export type DeliveryReason = components['schemas']['DeliveryReason'];
export type DeliveryStatus = components['schemas']['DeliveryStatus'];
export type DescriptionKind = components['schemas']['DescriptionKind'];
export type DescriptionOut = components['schemas']['DescriptionOut'];
export type DescriptionProblem = components['schemas']['DescriptionProblem'];
export type DescriptionProblemOut = components['schemas']['DescriptionProblemOut'];
export type DescriptionProgressOut = components['schemas']['DescriptionProgressOut'];
export type DescriptionState = components['schemas']['DescriptionState'];
export type DescriptionSuggestionOut = components['schemas']['DescriptionSuggestionOut'];
export type DeviceChoiceOut = components['schemas']['DeviceChoiceOut'];
export type DeviceListOut = components['schemas']['DeviceListOut'];
export type DeviceOut = components['schemas']['DeviceOut'];
export type DeviceRenameIn = components['schemas']['DeviceRenameIn'];
export type DeviceState = components['schemas']['DeviceState'];
export type DigitalEmployeeOut = components['schemas']['DigitalEmployeeOut'];
export type DirEntry = components['schemas']['DirEntry'];
export type DirPage = components['schemas']['DirPage'];
export type DirectoryDeptOut = components['schemas']['DirectoryDeptOut'];
export type DirectoryUserOut = components['schemas']['DirectoryUserOut'];
export type EntryCreate = components['schemas']['EntryCreate'];
export type EntryDetailOut = components['schemas']['EntryDetailOut'];
export type EntryListOut = components['schemas']['EntryListOut'];
export type EntryOut = components['schemas']['EntryOut'];
export type EntryRestoreIn = components['schemas']['EntryRestoreIn'];
export type EntryStatus = components['schemas']['EntryStatus'];
export type EntryUpdate = components['schemas']['EntryUpdate'];
export type EventType = components['schemas']['EventType'];
export type EveryInterval = components['schemas']['EveryInterval'];
export type EveryIntervalInput = components['schemas']['EveryIntervalInput'];
export type FeedbackIn = components['schemas']['FeedbackIn'];
export type FeedbackListOut = components['schemas']['FeedbackListOut'];
export type FeedbackOut = components['schemas']['FeedbackOut'];
export type FireFilter = components['schemas']['FireFilter'];
export type FireReason = components['schemas']['FireReason'];
export type FireStatus = components['schemas']['FireStatus'];
export type FireTrigger = components['schemas']['FireTrigger'];
export type GeneralAgentIn = components['schemas']['GeneralAgentIn'];
export type GeneralAgentOut = components['schemas']['GeneralAgentOut'];
export type GeneralAgentTemplate = components['schemas']['GeneralAgentTemplate'];
export type GeneralAgentTemplateIn = components['schemas']['GeneralAgentTemplateIn'];
export type GeneralAgentTemplateInput = components['schemas']['GeneralAgentTemplateInput'];
export type GeneralAgentTemplateOut = components['schemas']['GeneralAgentTemplateOut'];
export type GrantInfo = components['schemas']['GrantInfo'];
export type GrantLevel = components['schemas']['GrantLevel'];
export type GrantOrigin = components['schemas']['GrantOrigin'];
export type GrantSubject = components['schemas']['GrantSubject'];
export type GrantSubjectInput = components['schemas']['GrantSubjectInput'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type InstructionIn = components['schemas']['InstructionIn'];
export type InstructionOut = components['schemas']['InstructionOut'];
export type InstructionScope = components['schemas']['InstructionScope'];
export type Instructions = components['schemas']['Instructions'];
export type JobsOut = components['schemas']['JobsOut'];
export type KeyOrigin = components['schemas']['KeyOrigin'];
export type KnowledgeAccessOut = components['schemas']['KnowledgeAccessOut'];
export type KnowledgeBaseBrief = components['schemas']['KnowledgeBaseBrief'];
export type KnowledgeListResponse = components['schemas']['KnowledgeListResponse'];
export type KnowledgeSetInfo = components['schemas']['KnowledgeSetInfo'];
export type KnowledgeSpecIn = components['schemas']['KnowledgeSpecIn'];
export type KnowledgeSpecInInput = components['schemas']['KnowledgeSpecInInput'];
export type KnowledgeSubjectOut = components['schemas']['KnowledgeSubjectOut'];
export type LevelName = components['schemas']['LevelName'];
export type LimitSpecIn = components['schemas']['LimitSpecIn'];
export type LimitSpecInInput = components['schemas']['LimitSpecInInput'];
export type McpCredential = components['schemas']['McpCredential'];
export type McpCredentialInput = components['schemas']['McpCredentialInput'];
export type McpReferenceOut = components['schemas']['McpReferenceOut'];
export type McpServerDetailOut = components['schemas']['McpServerDetailOut'];
export type McpServerListOut = components['schemas']['McpServerListOut'];
export type McpServerState = components['schemas']['McpServerState'];
export type McpServerSummary = components['schemas']['McpServerSummary'];
export type McpServiceSpec = components['schemas']['McpServiceSpec'];
export type McpServiceView = components['schemas']['McpServiceView'];
export type McpServicesIn = components['schemas']['McpServicesIn'];
export type McpServicesOut = components['schemas']['McpServicesOut'];
export type McpSubjectOut = components['schemas']['McpSubjectOut'];
export type McpToolChange = components['schemas']['McpToolChange'];
export type McpToolOut = components['schemas']['McpToolOut'];
export type McpToolSpec = components['schemas']['McpToolSpec'];
export type McpToolSpecInput = components['schemas']['McpToolSpecInput'];
export type MeOut = components['schemas']['MeOut'];
export type MemorySettingsIn = components['schemas']['MemorySettingsIn'];
export type MemorySettingsOut = components['schemas']['MemorySettingsOut'];
export type MemorySource = components['schemas']['MemorySource'];
export type MessageListOut = components['schemas']['MessageListOut'];
export type MessageOut = components['schemas']['MessageOut'];
export type ModelInfo = components['schemas']['ModelInfo'];
export type ModelKeyOut = components['schemas']['ModelKeyOut'];
export type ModelListResponse = components['schemas']['ModelListResponse'];
export type ModelParamInfo = components['schemas']['ModelParamInfo'];
export type ModelSpecIn = components['schemas']['ModelSpecIn'];
export type ModelSpecInInput = components['schemas']['ModelSpecInInput'];
export type MoveIn = components['schemas']['MoveIn'];
export type NoticeRules = components['schemas']['NoticeRules'];
export type NoticeRulesInput = components['schemas']['NoticeRulesInput'];
export type NotificationDeliveryOut = components['schemas']['NotificationDeliveryOut'];
export type NotificationItemOut = components['schemas']['NotificationItemOut'];
export type NotificationKind = components['schemas']['NotificationKind'];
export type NotificationOut = components['schemas']['NotificationOut'];
export type NotificationPageOut = components['schemas']['NotificationPageOut'];
export type NotificationSettingsIn = components['schemas']['NotificationSettingsIn'];
export type NotificationSettingsOut = components['schemas']['NotificationSettingsOut'];
export type NotificationsReadIn = components['schemas']['NotificationsReadIn'];
export type Once = components['schemas']['Once'];
export type OnceInput = components['schemas']['OnceInput'];
export type OwnQuotaOut = components['schemas']['OwnQuotaOut'];
export type OwnerSettingIn = components['schemas']['OwnerSettingIn'];
export type PairingCodeOut = components['schemas']['PairingCodeOut'];
export type ParamType = components['schemas']['ParamType'];
export type ParamValue = components['schemas']['ParamValue'];
export type PauseReason = components['schemas']['PauseReason'];
export type PendingApproval = components['schemas']['PendingApproval'];
export type PendingApprovalList = components['schemas']['PendingApprovalList'];
export type PendingInputChange = components['schemas']['PendingInputChange'];
export type PendingInputList = components['schemas']['PendingInputList'];
export type PendingInputOut = components['schemas']['PendingInputOut'];
export type PerPersonOut = components['schemas']['PerPersonOut'];
export type PreviewSessionOut = components['schemas']['PreviewSessionOut'];
export type ProjectChoice = components['schemas']['ProjectChoice'];
export type ProjectList = components['schemas']['ProjectList'];
export type ProjectRoot = components['schemas']['ProjectRoot'];
export type PurgeOut = components['schemas']['PurgeOut'];
export type QuestionAnswerIn = components['schemas']['QuestionAnswerIn'];
export type QuestionIn = components['schemas']['QuestionIn'];
export type QuestionOut = components['schemas']['QuestionOut'];
export type QuestionsIn = components['schemas']['QuestionsIn'];
export type QuietHours = components['schemas']['QuietHours'];
export type QuotaIn = components['schemas']['QuotaIn'];
export type QuotaOut = components['schemas']['QuotaOut'];
export type QuotasOut = components['schemas']['QuotasOut'];
export type Reference = components['schemas']['Reference'];
export type RegisterIn = components['schemas']['RegisterIn'];
export type RegistrationState = components['schemas']['RegistrationState'];
export type RepoAccountOut = components['schemas']['RepoAccountOut'];
export type RepoAccountState = components['schemas']['RepoAccountState'];
export type RepoInstanceOut = components['schemas']['RepoInstanceOut'];
export type RepoOverviewOut = components['schemas']['RepoOverviewOut'];
export type RevisionIn = components['schemas']['RevisionIn'];
export type RevisionListOut = components['schemas']['RevisionListOut'];
export type RevisionOut = components['schemas']['RevisionOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RunAccepted = components['schemas']['RunAccepted'];
export type RunCreate = components['schemas']['RunCreate'];
export type RunOut = components['schemas']['RunOut'];
export type RunTraceOut = components['schemas']['RunTraceOut'];
export type SandboxExecIn = components['schemas']['SandboxExecIn'];
export type SandboxExecOut = components['schemas']['SandboxExecOut'];
export type SandboxFileIn = components['schemas']['SandboxFileIn'];
export type SandboxSpecIn = components['schemas']['SandboxSpecIn'];
export type SandboxSpecInInput = components['schemas']['SandboxSpecInInput'];
export type ScheduledTaskCreate = components['schemas']['ScheduledTaskCreate'];
export type ScheduledTaskIn = components['schemas']['ScheduledTaskIn'];
export type ScheduledTaskOut = components['schemas']['ScheduledTaskOut'];
export type ScheduledTaskPageOut = components['schemas']['ScheduledTaskPageOut'];
export type ScoreOut = components['schemas']['ScoreOut'];
export type ServiceDescriptionsOut = components['schemas']['ServiceDescriptionsOut'];
export type ServiceModelIn = components['schemas']['ServiceModelIn'];
export type ServiceModelOut = components['schemas']['ServiceModelOut'];
export type SetIn = components['schemas']['SetIn'];
export type SettledApproval = components['schemas']['SettledApproval'];
export type SettledApprovalList = components['schemas']['SettledApprovalList'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupSkills = components['schemas']['SetupSkills'];
export type SetupSkillsInput = components['schemas']['SetupSkillsInput'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SharedCredentialOut = components['schemas']['SharedCredentialOut'];
export type SiteListOut = components['schemas']['SiteListOut'];
export type SiteRefIn = components['schemas']['SiteRefIn'];
export type SiteSourceName = components['schemas']['SiteSourceName'];
export type SkillListItem = components['schemas']['SkillListItem'];
export type SkillListOut = components['schemas']['SkillListOut'];
export type SkillRefIn = components['schemas']['SkillRefIn'];
export type SkillRefInInput = components['schemas']['SkillRefInInput'];
export type SkillReference = components['schemas']['SkillReference'];
export type SkillReferencesOut = components['schemas']['SkillReferencesOut'];
export type SkillUsageItem = components['schemas']['SkillUsageItem'];
export type SkillUsageOut = components['schemas']['SkillUsageOut'];
export type SkillVersionBrief = components['schemas']['SkillVersionBrief'];
export type SpecLimitsOut = components['schemas']['SpecLimitsOut'];
export type SshInspectIn = components['schemas']['SshInspectIn'];
export type SshInspectOut = components['schemas']['SshInspectOut'];
export type SubAgentBriefOut = components['schemas']['SubAgentBriefOut'];
export type SubAgentSpecIn = components['schemas']['SubAgentSpecIn'];
export type SubAgentSpecInInput = components['schemas']['SubAgentSpecInInput'];
export type SubjectType = components['schemas']['SubjectType'];
export type SuggestionState = components['schemas']['SuggestionState'];
export type TakeoverLoginOut = components['schemas']['TakeoverLoginOut'];
export type TakeoverNote = components['schemas']['TakeoverNote'];
export type TakeoverOut = components['schemas']['TakeoverOut'];
export type TaskAgentOut = components['schemas']['TaskAgentOut'];
export type TaskDeviceOut = components['schemas']['TaskDeviceOut'];
export type TaskFilter = components['schemas']['TaskFilter'];
export type TaskFireOut = components['schemas']['TaskFireOut'];
export type TaskFirePageOut = components['schemas']['TaskFirePageOut'];
export type TaskName = components['schemas']['TaskName'];
export type TaskTemplateOut = components['schemas']['TaskTemplateOut'];
export type TaskTimeIn = components['schemas']['TaskTimeIn'];
export type TaskTimesOut = components['schemas']['TaskTimesOut'];
export type TaskTrialIn = components['schemas']['TaskTrialIn'];
export type TemplateDetailOut = components['schemas']['TemplateDetailOut'];
export type TemplateIn = components['schemas']['TemplateIn'];
export type TemplateOut = components['schemas']['TemplateOut'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type TenantQuotaIn = components['schemas']['TenantQuotaIn'];
export type TenantQuotaOut = components['schemas']['TenantQuotaOut'];
export type TenantSettingsOut = components['schemas']['TenantSettingsOut'];
export type TenantUsageOut = components['schemas']['TenantUsageOut'];
export type ThreadApprovalOut = components['schemas']['ThreadApprovalOut'];
export type ThreadBatchIn = components['schemas']['ThreadBatchIn'];
export type ThreadBatchOut = components['schemas']['ThreadBatchOut'];
export type ThreadBriefOut = components['schemas']['ThreadBriefOut'];
export type ThreadContextOut = components['schemas']['ThreadContextOut'];
export type ThreadCreate = components['schemas']['ThreadCreate'];
export type ThreadDeviceOut = components['schemas']['ThreadDeviceOut'];
export type ThreadListOut = components['schemas']['ThreadListOut'];
export type ThreadModelOut = components['schemas']['ThreadModelOut'];
export type ThreadOut = components['schemas']['ThreadOut'];
export type ThreadRunState = components['schemas']['ThreadRunState'];
export type ThreadTaskOut = components['schemas']['ThreadTaskOut'];
export type ThreadUpdate = components['schemas']['ThreadUpdate'];
export type Timezone = components['schemas']['Timezone'];
export type TokenHow = components['schemas']['TokenHow'];
export type ToolInfo = components['schemas']['ToolInfo'];
export type ToolListResponse = components['schemas']['ToolListResponse'];
export type ToolStepOut = components['schemas']['ToolStepOut'];
export type ToolStepsResponse = components['schemas']['ToolStepsResponse'];
export type TopicDetailOut = components['schemas']['TopicDetailOut'];
export type TopicListOut = components['schemas']['TopicListOut'];
export type TopicOut = components['schemas']['TopicOut'];
export type TopicPatch = components['schemas']['TopicPatch'];
export type TraceEvent = components['schemas']['TraceEvent'];
export type UnreadOut = components['schemas']['UnreadOut'];
export type UsageBasis = components['schemas']['UsageBasis'];
export type UsageOut = components['schemas']['UsageOut'];
export type UserStatus = components['schemas']['UserStatus'];
export type UserType = components['schemas']['UserType'];
export type WeakDescriptionsOut = components['schemas']['WeakDescriptionsOut'];
export type Weekday = components['schemas']['Weekday'];
export type Weekdays = components['schemas']['Weekdays'];
export type WorkspaceDirOut = components['schemas']['WorkspaceDirOut'];
export type WorkspaceDirsIn = components['schemas']['WorkspaceDirsIn'];
export type WorkspaceEntryFile = components['schemas']['WorkspaceEntryFile'];
export type WorkspaceFile = components['schemas']['WorkspaceFile'];
export type WorkspaceFilePathsOut = components['schemas']['WorkspaceFilePathsOut'];
export type WorkspaceFilesOut = components['schemas']['WorkspaceFilesOut'];
export type WorkspaceFolder = components['schemas']['WorkspaceFolder'];
export type WorkspaceFolderIn = components['schemas']['WorkspaceFolderIn'];
export type WorkspaceMoveIn = components['schemas']['WorkspaceMoveIn'];
export type WorkspaceOut = components['schemas']['WorkspaceOut'];
export type WorkspacePathOut = components['schemas']['WorkspacePathOut'];
export type WorkspacePathsIn = components['schemas']['WorkspacePathsIn'];
export type WorkspaceRefThread = components['schemas']['WorkspaceRefThread'];
export type WorkspaceRefsOut = components['schemas']['WorkspaceRefsOut'];
export type WorkspaceSearchFolder = components['schemas']['WorkspaceSearchFolder'];
export type WorkspaceSearchOut = components['schemas']['WorkspaceSearchOut'];
export type WriteOut = components['schemas']['WriteOut'];
export type _Clock = components['schemas']['_Clock'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
