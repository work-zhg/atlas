// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write mcpgateway

export interface paths {
    "/api/v1/me": {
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
    "/api/v1/services": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 已启用的全企业都看得到，不能使用的也列出来；草稿、停用的只有管理员和负责人看得到。 */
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
                        "application/json": components["schemas"]["ServiceOut"][];
                    };
                };
            };
        };
        put?: never;
        /**
         * @description 接入的第一步：连接成功就存成草稿，里面是读取到的全部工具。
         *
         *     连不上返回 CONNECT_FAILED，details 里是原因、怎么处理；需要凭据的带着是哪种，填好再来一次。
         */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ConnectIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceDetailOut"];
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
    "/api/v1/services/{name}": {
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
                        "application/json": components["schemas"]["ServiceDetailOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /** @description 只能删除草稿：启用过的服务停用就行，设置都还在。 */
        delete: {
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
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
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
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ServicePatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceDetailOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/services/{name}/connection": {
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
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MoveIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceDetailOut"];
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
    "/api/v1/services/{name}/credential": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 先用新的凭据连一次，连接成功才替换；连接失败的服务跟着恢复。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CredentialIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceDetailOut"];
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
    "/api/v1/services/{name}/enable": {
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
                        "application/json": components["schemas"]["ServiceDetailOut"];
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
    "/api/v1/services/{name}/disable": {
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
                        "application/json": components["schemas"]["ServiceDetailOut"];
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
    "/api/v1/services/{name}/refresh": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 立即从 MCP 服务同步一次工具。连不上时沿用原来的，原因在 failing 里。 */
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
                        "application/json": components["schemas"]["ServiceDetailOut"];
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
    "/api/v1/services/{name}/test": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 按保存的地址和凭据连接一次。成功时连接失败的状态跟着清掉，失败返回 CONNECT_FAILED。 */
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
                        "application/json": components["schemas"]["ServiceDetailOut"];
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
    "/api/v1/services/{name}/acknowledge": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 「知道了」：同步带来的变化不再提示。 */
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
                        "application/json": components["schemas"]["ServiceDetailOut"];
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
    "/api/v1/services/{name}/rediscover": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 重新读取接口文档或 gRPC 服务，列出全部接口，exists 为真的已经添加过。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RediscoverIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DiscoveredOut"];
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
    "/api/v1/services/{name}/import": {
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
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ImportIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceDetailOut"];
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
    "/api/v1/services/{name}/tools": {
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
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ToolIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ToolOut"];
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
    "/api/v1/services/{name}/descriptions": {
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
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DescribeIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceDetailOut"];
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
    "/api/v1/services/{name}/tools/status": {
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
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ToolSwitchIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceDetailOut"];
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
    "/api/v1/services/{name}/tools/{tool}": {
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
                    name: string;
                    tool: string;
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
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    name: string;
                    tool: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ToolPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ToolOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/services/{name}/tools/{tool}/call": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 试用：不需要 Key，草稿、没有启用的工具也能试。会真的执行，每次都留下记录。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    name: string;
                    tool: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TryIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TryOut"];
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
    "/api/v1/services/{name}/scope": {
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
                        "application/json": components["schemas"]["ScopeOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["EveryoneIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScopeOut"];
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
    "/api/v1/services/{name}/scope/members": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 添加智能体和成员，或者改他们能用的工具，立即生效。成员没有 API Key 也能添加。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MembersIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScopeOut"];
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
    "/api/v1/services/{name}/scope/members/{kind}/{member}": {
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
                    name: string;
                    kind: components["schemas"]["MemberKind"];
                    member: string;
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
                        "application/json": components["schemas"]["ScopeOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/services/{name}/owners": {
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
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["OwnerIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScopeOut"];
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
    "/api/v1/services/{name}/owners/{user_id}": {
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
                    name: string;
                    user_id: string;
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
                        "application/json": components["schemas"]["ScopeOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/agents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 可以添加进可用范围的智能体，自己看不到的也在里面。按名称排序，最多 50 个。 */
        get: {
            parameters: {
                query?: {
                    q?: string;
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
                        "application/json": components["schemas"]["AgentRefOut"][];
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
    "/api/v1/users": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query: {
                    q: string;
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
                        "application/json": components["schemas"]["PersonOut"][];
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
    "/api/v1/keys/me": {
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
                        "application/json": components["schemas"]["KeyOut"] | null;
                    };
                };
            };
        };
        put?: never;
        /** @description 每人一把。原文只在这次返回；之前已经授权过的服务，建好就能用。 */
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
                        "application/json": components["schemas"]["KeySecretOut"];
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
    "/api/v1/keys/me/reset": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 旧的立即失效，能用的服务不变。 */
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
                        "application/json": components["schemas"]["KeySecretOut"];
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
    "/api/v1/keys/me/block": {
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
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyOut"];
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
    "/api/v1/keys/me/unblock": {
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
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyOut"];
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
    "/api/v1/keys": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 全部成员的 Key，新建的在前，自己的排在最前。智能体的 Key 由系统自己管理，不在这里。 */
        get: {
            parameters: {
                query?: {
                    status?: components["schemas"]["KeyStatus"] | null;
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
                        "application/json": components["schemas"]["KeyPageOut"];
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
    "/api/v1/keys/{key_id}/block": {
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
                    key_id: string;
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
                        "application/json": components["schemas"]["KeyOut"];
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
    "/api/v1/keys/{key_id}/unblock": {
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
                    key_id: string;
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
                        "application/json": components["schemas"]["KeyOut"];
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
    "/internal/metadata": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    /** @description 逗号分隔，平台服务也查；缺省 = 本租户的全部服务 */
                    names?: string | null;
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
                        "application/json": components["schemas"]["MetadataOut"];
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
    "/internal/client-keys": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query: {
                    client_type: string;
                    client_code: string;
                };
                header?: {
                    "X-Caller-App"?: string;
                };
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
                        "application/json": components["schemas"]["InternalClientKeyOut"];
                    };
                };
            };
        };
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: {
                    "X-Caller-App"?: string;
                };
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["InternalClientKeyIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InternalClientKeyOut"];
                    };
                };
            };
        };
        delete: {
            parameters: {
                query: {
                    client_type: string;
                    client_code: string;
                };
                header?: {
                    "X-Caller-App"?: string;
                };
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
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch: {
            parameters: {
                query?: never;
                header?: {
                    "X-Caller-App"?: string;
                };
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["InternalClientKeyIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InternalClientKeyOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/internal/client-keys/holders": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * @description 给已有的 Key 补上绑定。只补空着的：已经绑了别人的不改，在 bound_to_other 里报回来；
         *     还没有 Key 的在 without_key 里。
         */
        put: {
            parameters: {
                query?: never;
                header?: {
                    "X-Caller-App"?: string;
                };
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ClientHoldersIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ClientHoldersOut"];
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
    "/internal/services/{name}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * @description 开通新租户时替租户登记一个服务（登记文件的格式），owner 成为所有者。已有同名的（租户自己的
         *     或平台服务）就跳过，不改它：开通可以重做。
         */
        put: {
            parameters: {
                query?: never;
                header?: {
                    "X-Caller-App"?: string;
                };
                path: {
                    name: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ProvisionIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ProvisionOut"];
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
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        AgentRefOut: {
            id: string;
            name: string;
        };
        /** @description {客户端编码: 绑定的用户中心身份}，一次最多 500 个。 */
        ClientHoldersIn: {
            client_type: string;
            holders: {
                [key: string]: string;
            };
        };
        ClientHoldersOut: {
            bound: number;
            without_key: string[];
            bound_to_other: string[];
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
        /**
         * @description 要接入的服务在哪。只填地址，别的由系统识别。
         *
         *     address：MCP 地址、接口文档地址、gRPC 的 host:port。
         *     base_url：HTTP 接口的调用地址，接口文档里没有写时才要填。
         *     file：接口文档或 gRPC 描述文件的内容（base64），代替从地址上读。
         *     credential：空是没有给，服务要求时返回 CONNECT_FAILED，details.auth 是要哪种。
         */
        ConnectIn: {
            kind: components["schemas"]["ServiceKind"];
            address?: string;
            base_url?: string;
            file?: string | null;
            credential?: components["schemas"]["CredentialIn"] | null;
        };
        /**
         * @description 连不上一个服务的原因。页面按它说明是哪里的问题、找谁处理。
         * @enum {string}
         */
        ConnectProblem: "host_unknown" | "not_allowed" | "unreachable" | "login_required" | "credential_rejected" | "not_mcp" | "not_api_document" | "bad_descriptor" | "base_url_missing" | "no_reflection" | "service_error";
        CredentialIn: {
            type?: components["schemas"]["CredentialType"];
            key?: string | null;
            where?: string | null;
            user?: string | null;
            token_url?: string | null;
            scope?: string | null;
            cert?: string | null;
            secret?: string | null;
        };
        CredentialOut: {
            type: components["schemas"]["CredentialType"];
            key: string | null;
            where: string | null;
            user: string | null;
            token_url: string | null;
            scope: string | null;
            cert: string | null;
            hint: string | null;
        };
        /** @enum {string} */
        CredentialType: "none" | "apikey" | "bearer" | "header" | "basic" | "oauth2" | "metadata" | "mtls";
        /** @description 一次保存几处描述，没有给的不动。description 是服务说明，scenes 是 {工具名: 适用场景}。 */
        DescribeIn: {
            description?: string | null;
            scenes?: {
                [key: string]: string;
            };
        };
        DiscoveredOut: {
            kind: components["schemas"]["ServiceKind"];
            tools: components["schemas"]["DiscoveredToolOut"][];
            services: string[];
        };
        /** @description 发现结果的一项（登记前、重新导入时给管理员挑）。 */
        DiscoveredToolOut: {
            key: string;
            name: string;
            description: string;
            effect: components["schemas"]["Effect"];
            input_schema: {
                [key: string]: unknown;
            };
            label: string;
            stream: components["schemas"]["GrpcStream"] | null;
            unsupported: string | null;
            issues: string[];
            exists: boolean;
        };
        /** @enum {string} */
        Effect: "read" | "write" | "destructive";
        /** @description 改成全企业时，已经添加的智能体和成员保留，改回来还在。 */
        EveryoneIn: {
            everyone: boolean;
        };
        /** @description 连接失败。凭据被拒绝一次就算，连不上连续三次才算；恢复以后自动清掉。 */
        FailingOut: {
            problem: components["schemas"]["ConnectProblem"];
            text: string;
            /** Format: date-time */
            since: string;
        };
        /** @enum {string} */
        GrpcStream: "unary" | "server" | "client" | "bidi";
        ImportIn: {
            selected: string[];
            file?: string | null;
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
        /** @description holder_uid：这把 Key 绑定谁，智能体的数字员工。还没有 Key 时必须给；已经绑定的不能换。 */
        InternalClientKeyIn: {
            client_type: string;
            client_code: string;
            name?: string;
            holder_uid?: string | null;
        };
        /** @description key_uid 是这把 Key 自己的编号。 */
        InternalClientKeyOut: {
            client_type: string;
            client_code: string;
            name: string;
            status: components["schemas"]["KeyStatus"];
            key: string | null;
            /** Format: uuid */
            key_uid: string;
            servers: components["schemas"]["UsableServiceOut"][];
        };
        JobsOut: {
            /** @description 回应这个请求的实例 */
            instance: string;
            /** @description 回应这个请求的实例上的情况 */
            jobs: components["schemas"]["InstanceJobOut"][];
            /** @description 全部实例，含回应这个请求的 */
            instances: components["schemas"]["InstanceOut"][];
        };
        /**
         * @description 成员自己的 API Key，只给 Claude Code 这样的外部工具用。
         *
         *     holder_active 为假：账号已停用，Key 用不了；为空：暂时问不到用户中心。
         */
        KeyOut: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            user_uid: string;
            name: string;
            masked: string;
            status: components["schemas"]["KeyStatus"];
            holder_active: boolean | null;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            rotated_at: string;
        };
        KeyPageOut: {
            data: components["schemas"]["KeyOut"][];
            total: number;
        };
        KeySecretOut: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            user_uid: string;
            name: string;
            masked: string;
            status: components["schemas"]["KeyStatus"];
            holder_active: boolean | null;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            rotated_at: string;
            secret: string;
        };
        /**
         * @description 停用后网关拒绝这把 Key 的所有调用，授权保留，启用后恢复。
         * @enum {string}
         */
        KeyStatus: "active" | "blocked";
        /** @description 只给 MCP 管理员和负责人看的部分。 */
        ManageOut: {
            connection: {
                [key: string]: unknown;
            };
            credential: components["schemas"]["CredentialOut"];
            pass_identity: boolean;
            people: number;
            news: components["schemas"]["NewsOut"];
        };
        /** @description 当前用户在 MCP 页面上能做什么。 */
        MeOut: {
            uid: string;
            can_manage: boolean;
            has_key: boolean;
            public_url: string | null;
        };
        /**
         * @description id：智能体编号，或者用户中心的用户编号。tools 为空值是全部工具，以后新增并启用的也能使用。
         *
         *     holder_uid：智能体的数字员工，智能体还没有 Key 时用它补建一把，要有「管理 MCP」权限。
         */
        MemberIn: {
            kind: components["schemas"]["MemberKind"];
            id: string;
            name?: string;
            tools?: string[] | null;
            holder_uid?: string | null;
        };
        /**
         * @description 谁：agent 是智能体，id 是智能体编号；person 是成员，id 是用户中心的用户编号。
         * @enum {string}
         */
        MemberKind: "agent" | "person";
        MemberOut: {
            kind: components["schemas"]["MemberKind"];
            id: string;
            name: string;
            tools: string[] | null;
        };
        /** @description 添加几个，或者改它们能用的工具；没有列出来的不动。 */
        MembersIn: {
            members: components["schemas"]["MemberIn"][];
        };
        MetadataOut: {
            services: components["schemas"]["MetadataServiceOut"][];
        };
        MetadataServiceOut: {
            name: string;
            display_name: string;
            description: string;
            kind: components["schemas"]["ServiceKind"];
            visibility: components["schemas"]["Visibility"];
            enabled: boolean;
            platform: boolean;
            review_required: boolean;
            call_timeout_s: number | null;
            fetched_at: string | null;
            fetch_error: string | null;
            changed_at: string | null;
            content_hash: string;
            tools: components["schemas"]["MetadataToolOut"][];
            removed_tools: string[];
        };
        MetadataToolOut: {
            name: string;
            model_name: string | null;
            description: string;
            input_schema: {
                [key: string]: unknown;
            };
            annotations: {
                [key: string]: unknown;
            } | null;
            read_only: boolean;
            effect: components["schemas"]["Effect"];
            digest: string;
            issues: string[];
            /** @enum {string} */
            status: "ok" | "invalid";
            changed_at: string | null;
            previous: {
                [key: string]: unknown;
            } | null;
        };
        /** @description 换地址。沿用现在的凭据，连接成功才替换。 */
        MoveIn: {
            address?: string;
            base_url?: string;
            file?: string | null;
        };
        /** @description 当前用户在这个服务上：是不是负责人；用自己的 API Key 能用到什么。 */
        MyAccessOut: {
            owner: boolean;
            scope: components["schemas"]["MyScope"];
            tools: string[];
        };
        /** @enum {string} */
        MyScope: "public" | "all" | "tools" | "none";
        /**
         * @description 同步带来的、管理员还没有确认过的变化，各有几个工具。
         *
         *     added_off：新增的里面没有启用的；stopped：变成会删除数据，被自动停用的。
         */
        NewsOut: {
            added: number;
            added_off: number;
            changed: number;
            stopped: number;
            removed: number;
        };
        OwnerIn: {
            /** Format: uuid */
            user_id: string;
        };
        OwnerOut: {
            user_id: string;
            name: string;
        };
        PersonOut: {
            id: string;
            name: string;
            account: string;
        };
        /** @description 开通新租户时应用替租户登记服务：owner 成为服务的所有者（一般是企业的首个管理员）。 */
        ProvisionIn: {
            /** Format: uuid */
            owner_uid: string;
            service: components["schemas"]["ServiceSpecIn"];
        };
        ProvisionOut: {
            name: string;
            created: boolean;
        };
        RediscoverIn: {
            file?: string | null;
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        RpcErrorOut: {
            code: number;
            message: string;
            data: {
                [key: string]: unknown;
            };
        };
        /** @description 可用范围：全企业，或者指定的智能体和成员。can_edit 为假时只能看。 */
        ScopeOut: {
            everyone: boolean;
            members: components["schemas"]["MemberOut"][];
            owners: components["schemas"]["OwnerOut"][];
            can_edit: boolean;
        };
        /** @description removed_tools：服务去掉的、还没有确认过的工具；skipped：不支持转换的接口。 */
        ServiceDetailOut: {
            name: string;
            display_name: string;
            description: string;
            kind: components["schemas"]["ServiceKind"];
            status: components["schemas"]["ServiceStatus"];
            platform: boolean;
            everyone: boolean;
            agents: string[];
            owners: components["schemas"]["OwnerOut"][];
            failing: components["schemas"]["FailingOut"] | null;
            fetched_at: string | null;
            tool_count: number;
            active_tool_count: number;
            my: components["schemas"]["MyAccessOut"];
            manage: components["schemas"]["ManageOut"] | null;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
            tools: components["schemas"]["ToolOut"][];
            removed_tools: string[];
            skipped: string[];
            can_manage: boolean;
            can_assign: boolean;
        };
        /** @enum {string} */
        ServiceKind: "mcp" | "rest" | "grpc";
        /**
         * @description agents：能使用它的智能体编号，everyone 为真时所有智能体和成员都能使用。
         *
         *     manage 为空：当前用户不是管理员也不是负责人。
         */
        ServiceOut: {
            name: string;
            display_name: string;
            description: string;
            kind: components["schemas"]["ServiceKind"];
            status: components["schemas"]["ServiceStatus"];
            platform: boolean;
            everyone: boolean;
            agents: string[];
            owners: components["schemas"]["OwnerOut"][];
            failing: components["schemas"]["FailingOut"] | null;
            fetched_at: string | null;
            tool_count: number;
            active_tool_count: number;
            my: components["schemas"]["MyAccessOut"];
            manage: components["schemas"]["ManageOut"] | null;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
        };
        /** @description name 是服务标识，只有草稿能改：启用以后它写在别的工具的配置里。 */
        ServicePatch: {
            name?: string | null;
            display_name?: string | null;
            description?: string | null;
            pass_identity?: boolean | null;
        };
        /** @description 登记文件（deploy/server/mcp-*.yaml 的格式）：服务的字段 + 要挑的工具。 */
        ServiceSpecIn: {
            kind: components["schemas"]["ServiceKind"];
            name: string;
            display_name?: string;
            description?: string;
            visibility?: components["schemas"]["Visibility"];
            pass_identity?: boolean;
            connection: {
                [key: string]: unknown;
            };
            credential?: components["schemas"]["CredentialIn"];
            selected?: string[];
            tools?: components["schemas"]["ToolSpecIn"][];
        };
        /** @enum {string} */
        ServiceStatus: "draft" | "enabled" | "disabled";
        SetIn: {
            value?: unknown | null;
            expected_version: number;
            note?: string;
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
        /** @enum {string} */
        SetupStatus: "DONE" | "SKIPPED" | "ALREADY";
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
        ToolIn: {
            name: string;
            description: string;
            effect?: components["schemas"]["Effect"];
            mapping: {
                [key: string]: unknown;
            };
        };
        /** @enum {string} */
        ToolNews: "added" | "changed" | "stopped" | "removed";
        /**
         * @description 描述分两段：scene 是企业补充的适用场景，description 是服务自己的说明，合起来给智能体看。
         *
         *     mapping：对应的接口，不是管理员时为空。
         */
        ToolOut: {
            name: string;
            scene: string;
            description: string;
            input_schema: {
                [key: string]: unknown;
            };
            effect: components["schemas"]["Effect"];
            status: components["schemas"]["ToolStatus"];
            callable: boolean;
            issues: string[];
            news: components["schemas"]["ToolNews"] | null;
            changed_at: string | null;
            mapping: {
                [key: string]: unknown;
            } | null;
        };
        ToolPatch: {
            description?: string | null;
            effect?: components["schemas"]["Effect"] | null;
            mapping?: {
                [key: string]: unknown;
            } | null;
        };
        /** @description 登记文件里的一个工具（REST / gRPC 转换）。 */
        ToolSpecIn: {
            name: string;
            description?: string;
            effect?: components["schemas"]["Effect"];
            mapping: {
                [key: string]: unknown;
            };
        };
        /** @enum {string} */
        ToolStatus: "active" | "disabled";
        ToolSwitchIn: {
            tools: string[];
            active: boolean;
        };
        TryIn: {
            arguments?: {
                [key: string]: unknown;
            };
        };
        /** @description 试用：result 和 error 二选一。 */
        TryOut: {
            result: {
                [key: string]: unknown;
            } | null;
            error: components["schemas"]["RpcErrorOut"] | null;
            elapsed_ms: number;
            trace_id: string | null;
        };
        UsableServiceOut: {
            name: string;
            tools: string[];
        };
        /** @enum {string} */
        Visibility: "public" | "private";
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AgentRefOut = components['schemas']['AgentRefOut'];
export type ClientHoldersIn = components['schemas']['ClientHoldersIn'];
export type ClientHoldersOut = components['schemas']['ClientHoldersOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type ConnectIn = components['schemas']['ConnectIn'];
export type ConnectProblem = components['schemas']['ConnectProblem'];
export type CredentialIn = components['schemas']['CredentialIn'];
export type CredentialOut = components['schemas']['CredentialOut'];
export type CredentialType = components['schemas']['CredentialType'];
export type DescribeIn = components['schemas']['DescribeIn'];
export type DiscoveredOut = components['schemas']['DiscoveredOut'];
export type DiscoveredToolOut = components['schemas']['DiscoveredToolOut'];
export type Effect = components['schemas']['Effect'];
export type EveryoneIn = components['schemas']['EveryoneIn'];
export type FailingOut = components['schemas']['FailingOut'];
export type GrpcStream = components['schemas']['GrpcStream'];
export type ImportIn = components['schemas']['ImportIn'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type InternalClientKeyIn = components['schemas']['InternalClientKeyIn'];
export type InternalClientKeyOut = components['schemas']['InternalClientKeyOut'];
export type JobsOut = components['schemas']['JobsOut'];
export type KeyOut = components['schemas']['KeyOut'];
export type KeyPageOut = components['schemas']['KeyPageOut'];
export type KeySecretOut = components['schemas']['KeySecretOut'];
export type KeyStatus = components['schemas']['KeyStatus'];
export type ManageOut = components['schemas']['ManageOut'];
export type MeOut = components['schemas']['MeOut'];
export type MemberIn = components['schemas']['MemberIn'];
export type MemberKind = components['schemas']['MemberKind'];
export type MemberOut = components['schemas']['MemberOut'];
export type MembersIn = components['schemas']['MembersIn'];
export type MetadataOut = components['schemas']['MetadataOut'];
export type MetadataServiceOut = components['schemas']['MetadataServiceOut'];
export type MetadataToolOut = components['schemas']['MetadataToolOut'];
export type MoveIn = components['schemas']['MoveIn'];
export type MyAccessOut = components['schemas']['MyAccessOut'];
export type MyScope = components['schemas']['MyScope'];
export type NewsOut = components['schemas']['NewsOut'];
export type OwnerIn = components['schemas']['OwnerIn'];
export type OwnerOut = components['schemas']['OwnerOut'];
export type PersonOut = components['schemas']['PersonOut'];
export type ProvisionIn = components['schemas']['ProvisionIn'];
export type ProvisionOut = components['schemas']['ProvisionOut'];
export type RediscoverIn = components['schemas']['RediscoverIn'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RpcErrorOut = components['schemas']['RpcErrorOut'];
export type ScopeOut = components['schemas']['ScopeOut'];
export type ServiceDetailOut = components['schemas']['ServiceDetailOut'];
export type ServiceKind = components['schemas']['ServiceKind'];
export type ServiceOut = components['schemas']['ServiceOut'];
export type ServicePatch = components['schemas']['ServicePatch'];
export type ServiceSpecIn = components['schemas']['ServiceSpecIn'];
export type ServiceStatus = components['schemas']['ServiceStatus'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type ToolIn = components['schemas']['ToolIn'];
export type ToolNews = components['schemas']['ToolNews'];
export type ToolOut = components['schemas']['ToolOut'];
export type ToolPatch = components['schemas']['ToolPatch'];
export type ToolSpecIn = components['schemas']['ToolSpecIn'];
export type ToolStatus = components['schemas']['ToolStatus'];
export type ToolSwitchIn = components['schemas']['ToolSwitchIn'];
export type TryIn = components['schemas']['TryIn'];
export type TryOut = components['schemas']['TryOut'];
export type UsableServiceOut = components['schemas']['UsableServiceOut'];
export type Visibility = components['schemas']['Visibility'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
