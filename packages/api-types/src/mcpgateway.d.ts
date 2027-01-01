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
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ServiceIn"];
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
    "/api/v1/service-tools": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description {服务名: 工具}：我看得到的私有服务。给一把 Key 配多个服务时选工具用，一次给全。 */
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
                        "application/json": {
                            [key: string]: components["schemas"]["ToolBriefOut"][];
                        };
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
    "/api/v1/discover": {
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
                    "application/json": components["schemas"]["DiscoverIn"];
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
        delete?: never;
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
                    "application/json": components["schemas"]["ConnectionIn"];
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
        /** @description 测试连接：按保存的连接和凭据发现一次工具（不写库）。 */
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
                        "application/json": components["schemas"]["TestOut"];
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
                        "application/json": string[];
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
    "/api/v1/services/{name}/tools/{tool}/enable": {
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
    "/api/v1/services/{name}/tools/{tool}/disable": {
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
    "/api/v1/services/{name}/tools/{tool}/call": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 试调：和真实调用一样认 Key、看范围、校验参数、调上游。会真的执行有副作用的工具。
         *
         *     管理员能拿任意一把 Key 试，但试的不是自己的 Key 时，不告诉上游是谁在调用：不能借别人的身份。
         */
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
    "/api/v1/services/{name}/grants": {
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
                        "application/json": components["schemas"]["ServerGrantsOut"];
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
    "/api/v1/services/{name}/grants/{key_id}": {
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
                    key_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["GrantIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServerGrantsOut"];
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
                    name: string;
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
                        "application/json": components["schemas"]["ServerGrantsOut"];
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
                        "application/json": components["schemas"]["ServerGrantsOut"];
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
                        "application/json": components["schemas"]["ServerGrantsOut"];
                    };
                };
            };
        };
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
    "/api/v1/key-options": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 下拉框里选 Key：匹配的前 limit 把。更多的靠输入关键字缩小，不翻页。 */
        get: {
            parameters: {
                query?: {
                    key_type?: components["schemas"]["KeyType"] | null;
                    status?: components["schemas"]["KeyStatus"] | null;
                    q?: string | null;
                    /** @description 只要这些客户端编码的：查谁已经有 Key */
                    client_code?: string[];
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
                        "application/json": components["schemas"]["KeyRefOut"][];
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
    "/api/v1/keys/me/reset": {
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
        /** @description 新申请的在前，自己的用户 Key 排在最前。 */
        get: {
            parameters: {
                query?: {
                    key_type?: components["schemas"]["KeyType"] | null;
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
    "/api/v1/client-types": {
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
                        "application/json": components["schemas"]["ClientTypeOut"][];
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
    "/api/v1/client-keys": {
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
                    "application/json": components["schemas"]["ClientKeyIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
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
    "/api/v1/keys/{key_id}/reset": {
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
    "/api/v1/keys/{key_id}": {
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
    "/api/v1/keys/{key_id}/grants": {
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
                        "application/json": components["schemas"]["ServiceScopeOut"][];
                    };
                };
            };
        };
        /** @description 分配权限：只改列出来的服务；每个都要是自己能授权的。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["KeyGrantsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ServiceScopeOut"][];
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
        /** @description holder_uid：这把 Key 绑定谁，智能体的数字员工。 */
        ClientKeyIn: {
            client_type: string;
            client_code: string;
            name?: string;
            /** Format: uuid */
            holder_uid: string;
        };
        ClientTypeOut: {
            code: string;
            apps: string[];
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
        ConnectionIn: {
            connection: {
                [key: string]: unknown;
            };
            pass_identity?: boolean;
        };
        /** @description 上游凭据。secret 留空 = 沿用原来的（类型没变时）。 */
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
        DiscoverIn: {
            kind: components["schemas"]["ServiceKind"];
            connection: {
                [key: string]: unknown;
            };
            credential?: components["schemas"]["CredentialIn"];
            descriptor?: string | null;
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
        GrantIn: {
            scope: components["schemas"]["GrantScope"];
            tools?: string[];
        };
        /**
         * @description 一把 Key 在一个服务上只有一种范围。公开服务不需要授权。
         * @enum {string}
         */
        GrantScope: "all" | "tools" | "none";
        /** @enum {string} */
        GrantedScope: "all" | "tools";
        /** @enum {string} */
        GrpcStream: "unary" | "server" | "client" | "bidi";
        ImportIn: {
            selected: string[];
            descriptor?: string | null;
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
        KeyGrantOut: {
            key: components["schemas"]["KeyRefOut"];
            scope: components["schemas"]["GrantedScope"];
            tools: string[];
        };
        /** @description 一次给一把 Key 配多个服务。只改列出来的服务；自己不是所有者的服务不能列。 */
        KeyGrantsIn: {
            grants: components["schemas"]["ServiceGrantIn"][];
        };
        /**
         * @description holder_uid 是这把 Key 绑定的用户中心身份。
         *
         *     holder_active 为 false：绑定的账号已停用，Key 用不了；
         *     为空：没有绑定，或者暂时问不到用户中心。
         */
        KeyOut: {
            /** Format: uuid */
            id: string;
            key_type: components["schemas"]["KeyType"];
            user_uid: string | null;
            client_type: string | null;
            client_code: string | null;
            name: string;
            holder_uid: string | null;
            holder_active: boolean | null;
            masked: string;
            status: components["schemas"]["KeyStatus"];
            created_by: string;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            rotated_at: string;
            grants: components["schemas"]["ServiceScopeOut"][];
        };
        KeyPageOut: {
            data: components["schemas"]["KeyOut"][];
            total: number;
        };
        KeyRefOut: {
            /** Format: uuid */
            id: string;
            key_type: components["schemas"]["KeyType"];
            name: string;
            status: components["schemas"]["KeyStatus"];
            holder_uid: string | null;
            client_code: string | null;
        };
        KeySecretOut: {
            /** Format: uuid */
            id: string;
            key_type: components["schemas"]["KeyType"];
            user_uid: string | null;
            client_type: string | null;
            client_code: string | null;
            name: string;
            holder_uid: string | null;
            holder_active: boolean | null;
            masked: string;
            status: components["schemas"]["KeyStatus"];
            created_by: string;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            rotated_at: string;
            grants: components["schemas"]["ServiceScopeOut"][];
            secret: string;
        };
        /**
         * @description 停用后网关拒绝这把 Key 的所有调用，授权保留，启用后恢复。
         * @enum {string}
         */
        KeyStatus: "active" | "blocked";
        /** @enum {string} */
        KeyType: "user" | "client";
        /** @description 当前用户在 MCP 页面上能做什么。 */
        MeOut: {
            uid: string;
            can_manage: boolean;
            owned_services: string[];
            owns_all: boolean;
            has_key: boolean;
            public_url: string | null;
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
        /** @description 当前用户在这个服务上：是不是所有者；他的用户 Key 能用到什么。 */
        MyAccessOut: {
            owner: boolean;
            scope: components["schemas"]["MyScope"];
            tools: string[];
        };
        /** @enum {string} */
        MyScope: "public" | "all" | "tools" | "none" | "no_key";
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
            descriptor?: string | null;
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
        ServerGrantsOut: {
            owners: components["schemas"]["OwnerOut"][];
            keys: components["schemas"]["KeyGrantOut"][];
        };
        ServiceDetailOut: {
            name: string;
            display_name: string;
            description: string;
            kind: components["schemas"]["ServiceKind"];
            visibility: components["schemas"]["Visibility"];
            enabled: boolean;
            connection: {
                [key: string]: unknown;
            };
            credential: components["schemas"]["CredentialOut"];
            pass_identity: boolean;
            created_by: string;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
            fetched_at: string | null;
            fetch_error: string | null;
            changed_at: string | null;
            tool_count: number;
            active_tool_count: number;
            my: components["schemas"]["MyAccessOut"];
            platform: boolean;
            tools: components["schemas"]["ToolOut"][];
            removed_tools: string[];
            can_manage: boolean;
            can_assign: boolean;
        };
        ServiceGrantIn: {
            scope: components["schemas"]["GrantScope"];
            tools?: string[];
            service: string;
        };
        ServiceIn: {
            kind: components["schemas"]["ServiceKind"];
            connection: {
                [key: string]: unknown;
            };
            credential?: components["schemas"]["CredentialIn"];
            descriptor?: string | null;
            name: string;
            display_name?: string;
            description?: string;
            visibility?: components["schemas"]["Visibility"];
            pass_identity?: boolean;
            selected?: string[];
        };
        /** @enum {string} */
        ServiceKind: "mcp" | "rest" | "grpc";
        ServiceOut: {
            name: string;
            display_name: string;
            description: string;
            kind: components["schemas"]["ServiceKind"];
            visibility: components["schemas"]["Visibility"];
            enabled: boolean;
            connection: {
                [key: string]: unknown;
            };
            credential: components["schemas"]["CredentialOut"];
            pass_identity: boolean;
            created_by: string;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
            fetched_at: string | null;
            fetch_error: string | null;
            changed_at: string | null;
            tool_count: number;
            active_tool_count: number;
            my: components["schemas"]["MyAccessOut"];
            platform: boolean;
        };
        ServicePatch: {
            display_name?: string | null;
            description?: string | null;
            visibility?: components["schemas"]["Visibility"] | null;
        };
        ServiceScopeOut: {
            service: string;
            display_name: string;
            scope: components["schemas"]["GrantedScope"];
            tools: string[];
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
        TestOut: {
            ok: boolean;
            detail: string;
        };
        /** @description 授权时选工具用。 */
        ToolBriefOut: {
            name: string;
            description: string;
            effect: components["schemas"]["Effect"];
            status: components["schemas"]["ToolStatus"];
        };
        ToolIn: {
            name: string;
            description: string;
            effect?: components["schemas"]["Effect"];
            mapping: {
                [key: string]: unknown;
            };
        };
        ToolOut: {
            name: string;
            model_name: string | null;
            description: string;
            input_schema: {
                [key: string]: unknown;
            };
            annotations: {
                [key: string]: unknown;
            } | null;
            effect: components["schemas"]["Effect"];
            mapping: {
                [key: string]: unknown;
            } | null;
            status: components["schemas"]["ToolStatus"];
            issues: string[];
            digest: string;
            changed_at: string | null;
            previous: {
                [key: string]: unknown;
            } | null;
            callable: boolean;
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
        TryIn: {
            /** Format: uuid */
            key_id: string;
            arguments?: {
                [key: string]: unknown;
            };
        };
        /** @description 试调：result 和 error 二选一。 */
        TryOut: {
            result: {
                [key: string]: unknown;
            } | null;
            error: components["schemas"]["RpcErrorOut"] | null;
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
export type ClientHoldersIn = components['schemas']['ClientHoldersIn'];
export type ClientHoldersOut = components['schemas']['ClientHoldersOut'];
export type ClientKeyIn = components['schemas']['ClientKeyIn'];
export type ClientTypeOut = components['schemas']['ClientTypeOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type ConnectionIn = components['schemas']['ConnectionIn'];
export type CredentialIn = components['schemas']['CredentialIn'];
export type CredentialOut = components['schemas']['CredentialOut'];
export type CredentialType = components['schemas']['CredentialType'];
export type DiscoverIn = components['schemas']['DiscoverIn'];
export type DiscoveredOut = components['schemas']['DiscoveredOut'];
export type DiscoveredToolOut = components['schemas']['DiscoveredToolOut'];
export type Effect = components['schemas']['Effect'];
export type GrantIn = components['schemas']['GrantIn'];
export type GrantScope = components['schemas']['GrantScope'];
export type GrantedScope = components['schemas']['GrantedScope'];
export type GrpcStream = components['schemas']['GrpcStream'];
export type ImportIn = components['schemas']['ImportIn'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type InternalClientKeyIn = components['schemas']['InternalClientKeyIn'];
export type InternalClientKeyOut = components['schemas']['InternalClientKeyOut'];
export type JobsOut = components['schemas']['JobsOut'];
export type KeyGrantOut = components['schemas']['KeyGrantOut'];
export type KeyGrantsIn = components['schemas']['KeyGrantsIn'];
export type KeyOut = components['schemas']['KeyOut'];
export type KeyPageOut = components['schemas']['KeyPageOut'];
export type KeyRefOut = components['schemas']['KeyRefOut'];
export type KeySecretOut = components['schemas']['KeySecretOut'];
export type KeyStatus = components['schemas']['KeyStatus'];
export type KeyType = components['schemas']['KeyType'];
export type MeOut = components['schemas']['MeOut'];
export type MetadataOut = components['schemas']['MetadataOut'];
export type MetadataServiceOut = components['schemas']['MetadataServiceOut'];
export type MetadataToolOut = components['schemas']['MetadataToolOut'];
export type MyAccessOut = components['schemas']['MyAccessOut'];
export type MyScope = components['schemas']['MyScope'];
export type OwnerIn = components['schemas']['OwnerIn'];
export type OwnerOut = components['schemas']['OwnerOut'];
export type PersonOut = components['schemas']['PersonOut'];
export type ProvisionIn = components['schemas']['ProvisionIn'];
export type ProvisionOut = components['schemas']['ProvisionOut'];
export type RediscoverIn = components['schemas']['RediscoverIn'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RpcErrorOut = components['schemas']['RpcErrorOut'];
export type ServerGrantsOut = components['schemas']['ServerGrantsOut'];
export type ServiceDetailOut = components['schemas']['ServiceDetailOut'];
export type ServiceGrantIn = components['schemas']['ServiceGrantIn'];
export type ServiceIn = components['schemas']['ServiceIn'];
export type ServiceKind = components['schemas']['ServiceKind'];
export type ServiceOut = components['schemas']['ServiceOut'];
export type ServicePatch = components['schemas']['ServicePatch'];
export type ServiceScopeOut = components['schemas']['ServiceScopeOut'];
export type ServiceSpecIn = components['schemas']['ServiceSpecIn'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type TestOut = components['schemas']['TestOut'];
export type ToolBriefOut = components['schemas']['ToolBriefOut'];
export type ToolIn = components['schemas']['ToolIn'];
export type ToolOut = components['schemas']['ToolOut'];
export type ToolPatch = components['schemas']['ToolPatch'];
export type ToolSpecIn = components['schemas']['ToolSpecIn'];
export type ToolStatus = components['schemas']['ToolStatus'];
export type TryIn = components['schemas']['TryIn'];
export type TryOut = components['schemas']['TryOut'];
export type UsableServiceOut = components['schemas']['UsableServiceOut'];
export type Visibility = components['schemas']['Visibility'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
