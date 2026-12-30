// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write monitoring

export interface paths {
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
    "/ops/v1/monitoring/configs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    search?: string;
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
                        "application/json": components["schemas"]["ConfigsOut"];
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
                    "application/json": components["schemas"]["DefinitionInput"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigCreatedOut"];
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
    "/ops/v1/monitoring/configs/{config_uuid}": {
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
                    config_uuid: string;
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
                        "application/json": components["schemas"]["AlertConfigOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    config_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DefinitionInput"];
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
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    config_uuid: string;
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
    "/ops/v1/monitoring/configs/{config_uuid}/versions": {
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
                path: {
                    config_uuid: string;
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
                        "application/json": components["schemas"]["VersionsOut"];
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
    "/ops/v1/monitoring/base-rules": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 系统告警规则：在代码仓库里、随部署更新，这里问 Prometheus 正在算哪几条。 */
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
                        "application/json": components["schemas"]["BaseRulesOut"];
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
    "/ops/v1/monitoring/preview": {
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
                    "application/json": components["schemas"]["PreviewIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PreviewOut"];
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
    "/ops/v1/monitoring/check": {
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
                    "application/json": components["schemas"]["CheckIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CheckOut"];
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
    "/ops/v1/monitoring/configs/{config_uuid}/draft": {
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
                    config_uuid: string;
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
    "/ops/v1/monitoring/configs/{config_uuid}/publish": {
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
                    config_uuid: string;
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
                        "application/json": components["schemas"]["ReleaseOut"];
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
    "/ops/v1/monitoring/configs/{config_uuid}/rollback": {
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
                    config_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ToVersionIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ReleaseOut"];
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
    "/ops/v1/monitoring/configs/{config_uuid}/enable": {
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
                    config_uuid: string;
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
                        "application/json": components["schemas"]["ReleaseOut"];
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
    "/ops/v1/monitoring/configs/{config_uuid}/disable": {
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
                    config_uuid: string;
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
                        "application/json": components["schemas"]["ReleaseOut"];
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
    "/ops/v1/monitoring/alerts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 未恢复的不分页：每个对象至少占一条时间序列，总数有上限。 */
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
                        "application/json": components["schemas"]["AlertsOut"];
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
    "/ops/v1/monitoring/alerts/history": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    search?: string;
                    days?: number;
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
                        "application/json": components["schemas"]["AlertsOut"];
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
    "/ops/v1/monitoring/alerts/unsilence": {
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
                    "application/json": components["schemas"]["UnsilenceIn"];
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
    "/ops/v1/monitoring/messages": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    search?: string;
                    status?: components["schemas"]["MessageStatus"][];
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
                        "application/json": components["schemas"]["MessagesOut"];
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
    "/ops/v1/monitoring/messages/{message_uuid}/retry": {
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
                    message_uuid: string;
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
    "/ops/v1/monitoring/alerts/silence": {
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
                    "application/json": components["schemas"]["SilenceIn"];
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
    "/ops/v1/monitoring/channels": {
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
                        "application/json": components["schemas"]["ChannelsOut"];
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
                    "application/json": components["schemas"]["ChannelBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChannelOut"];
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
    "/ops/v1/monitoring/channels/{channel_uuid}": {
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
                    channel_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ChannelBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChannelOut"];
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
                    channel_uuid: string;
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
    "/ops/v1/monitoring/channels/{channel_uuid}/test": {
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
                    channel_uuid: string;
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
                        "application/json": components["schemas"]["ChannelTestOut"];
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
    "/ops/v1/monitoring/channels/bots": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 消息服务里分给监控告警的机器人，最多 20 个，其余的按名称搜索。
         *
         *     kind=bot 是群机器人，person 是能按人发的机器人；open=false 是没有接入消息服务。
         */
        get: {
            parameters: {
                query: {
                    kind: components["schemas"]["ChannelKind"];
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
                        "application/json": components["schemas"]["BotsOut"];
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
    "/ops/v1/monitoring/people": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 按姓名、账号找平台自己企业里的员工，最多 20 个。 */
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
                        "application/json": components["schemas"]["PeopleOut"];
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
    "/ops/v1/monitoring/business/usage": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 各企业业务告警的用量和最近一次算没算成；只有数量，没有规则叫什么、数是多少。
         *
         *     notices 是最近一小时发了几条。
         */
        get: {
            parameters: {
                query?: {
                    search?: string;
                    failing?: boolean;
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
                        "application/json": components["schemas"]["UsageOut"];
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
    "/internal/alerts": {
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
                header?: {
                    authorization?: string;
                };
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["HookIn"];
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
    "/ops/v1/alert-catalogs/{provider}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 有哪些数可以用来告警。整份换掉，重复推一样的没有影响。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    provider: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["Catalog"];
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
    "/ops/v1/tenants/{tenant_uuid}/alert-sources/{provider}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 登记这家企业告警用的只读账号；连得上才算登记成功。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_uuid: string;
                    provider: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AlertSourceIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AlertSourceOut"];
                    };
                };
            };
        };
        post?: never;
        /** @description 收回账号：之后不再查数，规则和记录留着。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_uuid: string;
                    provider: string;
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
    "/v1/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 我能看、能管哪几类；一类都没有、也不能管渠道的，就是没有访问权限。
         *
         *     ready=false 是本企业还没有接上分析库。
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
    "/v1/catalog": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 能选的指标（只有看得到的类别）、各种上限、数据截至哪天。 */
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
                        "application/json": components["schemas"]["CatalogOut"];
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
    "/v1/options": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 筛选时能选的对象，最近两个月有过数的，最多 50 个，其余的按名字搜索。 */
        get: {
            parameters: {
                query: {
                    metric: string;
                    dimension: string;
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
                        "application/json": components["schemas"]["OptionsOut"];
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
    "/v1/rules": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 只列看得到的类别。unreachable 是选的渠道都删了或者停用了，没有人会收到通知。 */
        get: {
            parameters: {
                query?: {
                    search?: string;
                    category?: string;
                    state?: components["schemas"]["RuleState"] | null;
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
                        "application/json": components["schemas"]["RulesOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description publish=true 时直接发布，马上用现有的数算一次。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RuleIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RuleSavedOut"];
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
    "/v1/rules/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 只用本企业的数。chosen 是看哪个对象的走势，不写就看排在最前的。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RulePreviewIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RulePreviewOut"];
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
    "/v1/rules/{rule_uuid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 没有这条规则、是别家的、类别没有权限看，都回答不存在。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    rule_uuid: string;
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
                        "application/json": components["schemas"]["RuleOut"];
                    };
                };
            };
        };
        /** @description revision 是打开时读到的；中间被别人改过，回 409 RULE_CHANGED，不覆盖。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    rule_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RuleSaveIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RuleSavedOut"];
                    };
                };
            };
        };
        post?: never;
        /** @description 未恢复的告警一起关闭；告警记录留着。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    rule_uuid: string;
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
    "/v1/rules/{rule_uuid}/enable": {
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
                    rule_uuid: string;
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
    "/v1/rules/{rule_uuid}/disable": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 未恢复的告警一起关闭，不发恢复通知。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    rule_uuid: string;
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
    "/v1/rules/{rule_uuid}/copy": {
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
                    rule_uuid: string;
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
                        "application/json": components["schemas"]["RuleSavedOut"];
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
    "/v1/rules/{rule_uuid}/versions": {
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
                path: {
                    rule_uuid: string;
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
                        "application/json": components["schemas"]["RuleVersionsOut"];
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
    "/v1/rules/{rule_uuid}/rollback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 按那一版的内容再发布一版。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    rule_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RuleRollbackIn"];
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
    "/v1/alerts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 默认列未恢复的，严重的在前；ended=true 列已恢复的。 */
        get: {
            parameters: {
                query?: {
                    ended?: boolean;
                    search?: string;
                    category?: string;
                    level?: components["schemas"]["Level"] | null;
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
                        "application/json": components["schemas"]["BizAlertsOut"];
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
    "/v1/alerts/{alert_uuid}": {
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
                    alert_uuid: string;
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
                        "application/json": components["schemas"]["BizAlertOut"];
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
    "/v1/alerts/{alert_uuid}/trend": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 这个对象的走势。已恢复的、规则已经删了的没有，data 是 null。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    alert_uuid: string;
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
                        "application/json": components["schemas"]["AlertTrendOut"];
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
    "/v1/alerts/{alert_uuid}/notices": {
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
                path: {
                    alert_uuid: string;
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
                        "application/json": components["schemas"]["NoticesOut"];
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
    "/v1/alerts/{alert_uuid}/silence": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 到 until 那天结束以前不发消息；从警告变成严重时仍然会通知。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    alert_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AlertSilenceIn"];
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
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    alert_uuid: string;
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
    "/v1/notices/{notice_uuid}/resend": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 只能重发失败的。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    notice_uuid: string;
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
    "/v1/channels": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 不分页：一家企业的渠道数有上限。 */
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
                        "application/json": components["schemas"]["BizChannelsOut"];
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
                    "application/json": components["schemas"]["BizChannelIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BizChannelSavedOut"];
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
    "/v1/channels/choices": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 规则里能选的通知对象，只有名字；看得到规则的人都能调。 */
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
                        "application/json": components["schemas"]["ChannelChoicesOut"];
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
    "/v1/channels/{channel_uuid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 类型建好以后不能改。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    channel_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["BizChannelIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BizChannelSavedOut"];
                    };
                };
            };
        };
        post?: never;
        /** @description 还有规则在用也能删，那些规则不再向它发通知。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    channel_uuid: string;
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
    "/v1/channels/{channel_uuid}/test": {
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
                    channel_uuid: string;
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
                        "application/json": components["schemas"]["BizChannelTestOut"];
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
    "/v1/bots": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 本企业在消息服务里建好的机器人，最多 20 个，其余的按名称搜索。
         *
         *     kind=bot 是群机器人，person 是能按人发的；open=false 是没有接入消息服务。
         */
        get: {
            parameters: {
                query: {
                    kind: components["schemas"]["ChannelKind"];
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
                        "application/json": components["schemas"]["GroupBotsOut"];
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
    "/v1/people": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 按姓名、账号搜本企业的员工，最多 20 个；没写关键词时不列。 */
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
                        "application/json": components["schemas"]["MembersOut"];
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
    "/v1/outlines/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 按关键词找我能看的规则，并列出通知渠道和我能管哪几类；几个词要同时出现。 */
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
                        "application/json": components["schemas"]["FoundOut"];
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
    "/v1/outlines/metrics": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 能盯哪些数、数据截至哪天；写了 metric 和 by，再列出有哪些对象，最多 50 个。 */
        get: {
            parameters: {
                query?: {
                    metric?: string;
                    by?: string;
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
                        "application/json": components["schemas"]["MetricsOut"];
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
    "/v1/outlines/rule": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 读一条规则，rule 是规则的名称或页面的链接；同时用现有的数算一遍。 */
        get: {
            parameters: {
                query: {
                    rule: string;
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
                        "application/json": components["schemas"]["RuleOutlineOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** @description 改草稿，只写要改的。rev 和现在的不一样就不保存，返回最新的内容。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RuleEditIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RuleChangedOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/outlines/trial": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 不保存，用现有的数算一遍：现在是多少，每个阈值过去会怎样。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RuleTrialIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TrialOut"];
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
    "/v1/outlines/rules": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 新建规则，存成草稿，不通知任何人。同样的草稿刚才已经建好了，返回那一条。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RuleNew"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RuleCreatedOut"];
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
    "/v1/outlines/rule/publish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 发布草稿，马上用现有的数算一次。只发布 rev 那一版；不能发布时写明原因。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RuleReleaseIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RulePublishedOut"];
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
    "/v1/outlines/rule/switch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 启用或停用。启用的是最后发布的那一版，不是草稿；停用会关闭未恢复的告警。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RuleSwitchIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RuleSwitchedOut"];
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
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        AlertConfigOut: {
            /** Format: uuid */
            config_uuid: string;
            name: string;
            state: components["schemas"]["ConfigState"];
            live_version: number | null;
            live: components["schemas"]["Definition"] | null;
            draft: components["schemas"]["Definition"] | null;
            updated_by: string;
            updated_at: string;
            release: components["schemas"]["ReleaseOut"] | null;
        };
        /** @enum {string} */
        AlertKind: "base" | "business";
        AlertOut: {
            /** Format: uuid */
            alert_uuid: string;
            kind: components["schemas"]["AlertKind"];
            name: string;
            object: string;
            config_uuid: string | null;
            rule: string;
            condition: string;
            summary: string;
            service: string;
            values: string[];
            started_at: string;
            ended_at: string | null;
            silence: components["schemas"]["SilenceOut"] | null;
            told: components["schemas"]["ToldOut"][];
        };
        AlertSilenceIn: {
            /** Format: date */
            until: string;
            reason: string;
        };
        AlertSourceIn: {
            host: string;
            port: number;
            database: string;
            account: string;
            /** Format: password */
            password: string;
        };
        AlertSourceOut: {
            /** Format: uuid */
            uuid: string;
        };
        /** @enum {string} */
        AlertState: "firing" | "silenced" | "ended";
        AlertTrendOut: {
            data: components["schemas"]["TrendOut"] | null;
        };
        AlertsOut: {
            data: components["schemas"]["AlertOut"][];
            total: number;
        };
        /**
         * @description 一个阈值过去会怎样。
         *
         *     now 是现在有几个达到（不分组时是 0 或 1）；last_month 是分组时上月整月有几个达到。
         *     盯本月时，this_month_on、last_month_on 是哪一天达到，null 是没有达到；
         *     盯昨天时，days_in_30 是近 30 天有几天达到。分组时这三项说的是 history.of 那一个。
         */
        BarOut: {
            condition: string;
            now: number;
            last_month?: number;
            this_month_on?: string | null;
            last_month_on?: string | null;
            days_in_30?: number;
        };
        BaseRuleOut: {
            name: string;
            level: string;
            summary: string;
            query: string;
            hold_seconds: number;
            firing: boolean;
        };
        BaseRulesOut: {
            data: components["schemas"]["BaseRuleOut"][];
            total: number;
        };
        BizAlertOut: {
            /** Format: uuid */
            alert_uuid: string;
            /** Format: uuid */
            rule_uuid: string;
            name: string;
            object: string;
            category: components["schemas"]["CategoryOut"];
            level: components["schemas"]["Level"];
            value: string;
            condition: string;
            state: components["schemas"]["AlertState"];
            started_at: string;
            ended_at: string | null;
            end_reason: components["schemas"]["EndReason"] | null;
            data_date: string;
            silence: components["schemas"]["SilenceOut"] | null;
            metric: string;
            span: components["schemas"]["Span"];
            silences: components["schemas"]["SilenceChoiceOut"][];
        };
        /** @description value 是现在的数，恢复了的是最后一次触发时的数；object 是空的表示全企业合计。 */
        BizAlertRow: {
            /** Format: uuid */
            alert_uuid: string;
            /** Format: uuid */
            rule_uuid: string;
            name: string;
            object: string;
            category: components["schemas"]["CategoryOut"];
            level: components["schemas"]["Level"];
            value: string;
            condition: string;
            state: components["schemas"]["AlertState"];
            started_at: string;
            ended_at: string | null;
            end_reason: components["schemas"]["EndReason"] | null;
            data_date: string;
            silence: components["schemas"]["SilenceOut"] | null;
        };
        BizAlertsOut: {
            data: components["schemas"]["BizAlertRow"][];
            total: number;
        };
        BizChannelIn: {
            name: string;
            kind: components["schemas"]["ChannelKind"];
            /** Format: uuid */
            bot_uuid: string;
            people?: string[];
            locale?: string | null;
        };
        /** @description rules 是有几条规则在用。bot 是 null 时没有问到消息服务，不表示机器人没了。 */
        BizChannelOut: {
            /** Format: uuid */
            channel_uuid: string;
            name: string;
            kind: components["schemas"]["ChannelKind"];
            bot: components["schemas"]["UsedBotOut"] | null;
            people: components["schemas"]["MemberOut"][];
            locale: string;
            rules: number;
            last_sent_at: string | null;
            error: string | null;
        };
        BizChannelSavedOut: {
            /** Format: uuid */
            channel_uuid: string;
        };
        BizChannelTestOut: {
            error: string | null;
        };
        BizChannelsOut: {
            data: components["schemas"]["BizChannelOut"][];
            total: number;
        };
        /**
         * @description 哪一家的群机器人：地址在哪个域名下、消息长什么样都不同。
         * @enum {string}
         */
        BotFormat: "feishu" | "dingtalk" | "wecom";
        BotOut: {
            /** Format: uuid */
            uuid: string;
            name: string;
            channel_name: string;
        };
        BotsOut: {
            open: boolean;
            data: components["schemas"]["BotOut"][];
            total: number;
        };
        Breakdown: {
            key: string;
            title: {
                [key: string]: string;
            };
            id: string;
            name: string;
        };
        Catalog: {
            timezone: string;
            categories: components["schemas"]["Category"][];
            tables: components["schemas"]["Table"][];
        };
        CatalogOut: {
            metrics: components["schemas"]["MetricOut"][];
            limits: components["schemas"]["LimitsOut"];
            notify_hours: string;
            data: components["schemas"]["DataOut"];
        };
        Category: {
            key: string;
            title: {
                [key: string]: string;
            };
        };
        /** @description 一类告警：can_edit 是用户能不能建、改、发布这一类的规则，false 是只能看。 */
        CategoryFoundOut: {
            name: string;
            can_edit: boolean;
        };
        CategoryOut: {
            key: string;
            title: string;
            manage: boolean;
        };
        Cell: string | number;
        ChannelBody: {
            name: string;
            kind: components["schemas"]["ChannelKind"];
            addresses?: string[];
            bot_uuid?: string | null;
            people?: string[];
            system_alerts?: components["schemas"]["SystemAlerts"];
            locale?: string | null;
        };
        ChannelBotOut: {
            /** Format: uuid */
            uuid: string;
            status: string;
            name: string | null;
            channel_name: string | null;
            reason: string | null;
        };
        ChannelChoiceOut: {
            /** Format: uuid */
            channel_uuid: string;
            name: string;
            kind: components["schemas"]["ChannelKind"];
            usable: boolean;
        };
        ChannelChoicesOut: {
            data: components["schemas"]["ChannelChoiceOut"][];
        };
        /** @description 一个通知渠道。kind 是 bot 群机器人、person 发给个人；only_me 是只发给用户本人。 */
        ChannelFoundOut: {
            name: string;
            kind: components["schemas"]["ChannelKind"];
            usable: boolean;
            only_me: boolean;
        };
        /** @enum {string} */
        ChannelKind: "bot" | "mail" | "person";
        ChannelOut: {
            /** Format: uuid */
            channel_uuid: string;
            name: string;
            kind: components["schemas"]["ChannelKind"];
            bot_format: components["schemas"]["BotFormat"] | null;
            url_hint: string;
            addresses: string[];
            bot: components["schemas"]["ChannelBotOut"] | null;
            people: components["schemas"]["PersonOut"][];
            system_alerts: components["schemas"]["SystemAlerts"];
            locale: string;
            fixed: boolean;
            last_sent_at: string | null;
            failures: number;
            last_error: string | null;
        };
        ChannelTestOut: {
            error: string | null;
        };
        Channels: components["schemas"]["ChannelOut"][];
        ChannelsOut: {
            data: components["schemas"]["Channels"];
            total: number;
        };
        CheckIn: {
            expression: string;
            values: components["schemas"]["ValueInput"][];
        };
        /** @description 条件翻成的中文；写错了 text 是空的，error 说错在哪。 */
        CheckOut: {
            text: string;
            error: string | null;
        };
        /** @enum {string} */
        Clearable: "group" | "only";
        CompanyUsageOut: {
            /** Format: uuid */
            tenant_uuid: string;
            name: string;
            rules: number;
            running: number;
            firing: number;
            channels: number;
            notices: number;
            evaluated_at: string | null;
            data_until: string | null;
            failures: number;
            error: string | null;
        };
        ConditionOut: {
            level: components["schemas"]["Level"];
            text: string;
        };
        ConfigCreatedOut: {
            /** Format: uuid */
            config_uuid: string;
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
        ConfigRow: {
            /** Format: uuid */
            config_uuid: string;
            name: string;
            state: components["schemas"]["ConfigState"];
            dirty: boolean;
            dimensions: string[];
            values: string[];
            rules: string[];
            channels: string[];
            firing: number;
            updated_at: string;
            release: components["schemas"]["ReleaseOut"] | null;
        };
        /** @enum {string} */
        ConfigState: "draft" | "on" | "off";
        ConfigsOut: {
            data: components["schemas"]["ConfigRow"][];
            total: number;
        };
        /** @description 数据截至哪天；late 是到点了还没有更新的那一天。 */
        DataOut: {
            until: string | null;
            late: string | null;
        };
        Definition: {
            name: string;
            query: string;
            dimensions: components["schemas"]["Dimension"][];
            values: components["schemas"]["Value"][];
            rules: components["schemas"]["Rule"][];
            routes: components["schemas"]["Route"][];
        };
        DefinitionInput: {
            name: string;
            query?: string;
            dimensions?: components["schemas"]["DimensionInput"][];
            values?: components["schemas"]["ValueInput"][];
            rules?: components["schemas"]["RuleInput"][];
            routes?: components["schemas"]["RouteInput"][];
        };
        Dimension: {
            column: string;
            name: string;
        };
        DimensionInput: {
            column: string;
            name?: string;
        };
        DimensionOut: {
            key: string;
            title: string;
        };
        /** @enum {string} */
        EndReason: "back" | "new_period" | "changed" | "stopped";
        /** @description now 是不分组时现在的数；objects 是分组时有几个对象，top 是排在最前的几个。 */
        FiguresOut: {
            now?: string | null;
            objects?: number;
            top?: components["schemas"]["ValueOut"][];
            history: components["schemas"]["HistoryOut"];
        };
        FoundMemberOut: {
            uid: string;
            name: string;
            account: string;
        };
        /** @description 查找的结果。more 为 true 是规则没列全，换更具体的关键词再找。 */
        FoundOut: {
            categories: components["schemas"]["CategoryFoundOut"][];
            can_manage_channels: boolean;
            rules: components["schemas"]["RuleFoundOut"][];
            channels: components["schemas"]["ChannelFoundOut"][];
            more?: boolean;
            alerts_link: string | null;
            channels_link: string | null;
        };
        FoundPersonOut: {
            uid: string;
            name: string;
            account: string;
        };
        /** @description 数是 0、但其实发生过的对象：说清楚为什么是 0，去哪里补。 */
        Gap: {
            dimension: string;
            happened: string[];
            note: {
                [key: string]: string;
            };
            link_text: {
                [key: string]: string;
            };
            link: string;
        };
        GapOut: {
            names: string[];
            count: number;
            note: string;
            link_text: string;
            link: string;
        };
        GroupBotOut: {
            /** Format: uuid */
            uuid: string;
            name: string;
            channel_name: string;
        };
        GroupBotsOut: {
            open: boolean;
            data: components["schemas"]["GroupBotOut"][];
            total: number;
        };
        /**
         * @description 过去是什么样。of 是分组时说的哪一个对象。
         *
         *     盯本月时有 last_month（上月整月）；盯昨天时有 usual（近 30 天平时多少）、highest 和 highest_on。
         */
        HistoryOut: {
            of?: string;
            last_month?: string | null;
            usual?: string;
            highest?: string;
            highest_on?: string;
        };
        HookAlertIn: {
            /** @enum {string} */
            status: "firing" | "resolved";
            labels: {
                [key: string]: string;
            };
            annotations?: {
                [key: string]: string;
            };
            /** Format: date-time */
            startsAt: string;
        };
        HookIn: {
            alerts: components["schemas"]["HookAlertIn"][];
        };
        /** @enum {string} */
        Hours: "any" | "day";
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
        JobsOut: {
            /** @description 回应这个请求的实例 */
            instance: string;
            /** @description 回应这个请求的实例上的情况 */
            jobs: components["schemas"]["InstanceJobOut"][];
            /** @description 全部实例，含回应这个请求的 */
            instances: components["schemas"]["InstanceOut"][];
        };
        /** @enum {string} */
        Level: "critical" | "warning";
        /** @description 改一个触发条件，按 level 找到它，只写要改的几项；没有这一级就新加一个。 */
        LevelEditIn: {
            level: components["schemas"]["Level"];
            op?: components["schemas"]["Op"] | null;
            value?: components["schemas"]["Number"] | null;
            add_channels?: components["schemas"]["Said"][];
            remove_channels?: components["schemas"]["Said"][];
        };
        /** @description 一个触发条件：多急、大于还是小于多少、通知谁。 */
        LevelIn: {
            level?: components["schemas"]["Level"];
            op?: components["schemas"]["Op"];
            value: components["schemas"]["Number"];
            channels?: components["schemas"]["Said"][];
        };
        /** @description 一个触发条件。unreachable 是机器人停用了、收不到通知的渠道。 */
        LevelOut: {
            level: components["schemas"]["Level"];
            op: components["schemas"]["Op"];
            value: number | null;
            condition: string;
            channels: string[];
            unreachable?: string[];
        };
        LimitsOut: {
            rules: number;
            max_rules: number;
            max_objects: number;
            max_channels: number;
        };
        MeOut: {
            name: string;
            ready: boolean;
            categories: components["schemas"]["CategoryOut"][];
            channels: boolean;
        };
        MemberOut: {
            uid: string;
            name: string;
        };
        MembersOut: {
            data: components["schemas"]["FoundMemberOut"][];
        };
        MessageOut: {
            /** Format: uuid */
            message_uuid: string;
            title: string;
            body: string;
            channel: string;
            level: components["schemas"]["Level"];
            recovery: boolean;
            objects: number;
            status: components["schemas"]["MessageStatus"];
            attempts: number;
            error: string | null;
            created_at: string;
            sent_at: string | null;
        };
        /** @enum {string} */
        MessageStatus: "waiting" | "sent" | "partial" | "failed";
        MessagesOut: {
            data: components["schemas"]["MessageOut"][];
            total: number;
        };
        /** @description 一个可以盯的数 =（add 的合计 − subtract 的合计）÷ per 的合计 × times。 */
        Metric: {
            key: string;
            category: string;
            title: {
                [key: string]: string;
            };
            unit: {
                [key: string]: string;
            };
            digits?: number;
            add: string[];
            subtract?: string[];
            per?: string[];
            times?: number | string;
            gap?: components["schemas"]["Gap"] | null;
        };
        /** @description 一个能盯的数。splits 是能按什么分开看、按什么筛选。 */
        MetricFoundOut: {
            name: string;
            category: string;
            can_edit: boolean;
            unit: string;
            splits: string[];
        };
        MetricOut: {
            key: string;
            category: string;
            title: string;
            unit: string;
            digits: number;
            dimensions: components["schemas"]["DimensionOut"][];
        };
        /**
         * @description 能盯哪些数。data_until 是数据截至哪天，late 是到点了还没更新的那一天。
         *
         *     objects 是写了 metric 和 by 时，那一种分组里有哪几个。
         */
        MetricsOut: {
            metrics: components["schemas"]["MetricFoundOut"][];
            data_until: string | null;
            late?: string;
            notify_hours: string;
            rules: number;
            max_rules: number;
            max_objects: number;
            objects?: string[];
        };
        Name: string;
        /** @enum {string} */
        NotPublished: "draft_changed" | "has_problems" | "cannot_try" | "switched_off";
        /** @enum {string} */
        NotSaved: "draft_changed" | "name_taken";
        /** @enum {string} */
        NotSwitched: "never_published" | "has_problems";
        NoteOut: {
            level: components["schemas"]["Level"];
            title: string;
            body: string;
            channels: string[];
        };
        /** @enum {string} */
        NoticeKind: "fired" | "level" | "reminder" | "recovered";
        /** @description status=merged 是这一小时的通知到了上限，合进了「另有 N 条告警」。 */
        NoticeOut: {
            /** Format: uuid */
            notice_uuid: string;
            kind: components["schemas"]["NoticeKind"];
            level: components["schemas"]["Level"];
            channel: string;
            at: string;
            status: components["schemas"]["NoticeState"];
            error: string | null;
        };
        /** @enum {string} */
        NoticeState: "waiting" | "sent" | "partial" | "failed" | "merged";
        NoticesOut: {
            data: components["schemas"]["NoticeOut"][];
            total: number;
        };
        Number: number;
        ObjectOut: {
            key: string;
            name: string;
            value: string | null;
            level: components["schemas"]["Level"] | null;
        };
        /** @enum {string} */
        Op: "above" | "below";
        OptionOut: {
            key: string;
            name: string;
        };
        OptionsOut: {
            data: components["schemas"]["OptionOut"][];
        };
        PeopleOut: {
            data: components["schemas"]["FoundPersonOut"][];
        };
        PersonOut: {
            uid: string;
            name: string;
        };
        Picked: {
            key: string;
            name: string;
        };
        PickedInput: {
            key: string;
            name?: string;
        };
        PointOut: {
            day: string;
            value: number | null;
        };
        PreviewColumn: {
            name: string;
            numeric: boolean;
        };
        PreviewIn: {
            definition: components["schemas"]["DefinitionInput"];
            backtest?: boolean;
        };
        PreviewOut: {
            columns: components["schemas"]["PreviewColumn"][];
            rows: {
                [key: string]: components["schemas"]["Cell"];
            }[];
            total_rows: number;
            elapsed_ms: number;
            problems: components["schemas"]["ProblemOut"][];
            rules: components["schemas"]["PreviewRule"][];
            routes: components["schemas"]["PreviewRoute"][];
        };
        PreviewRoute: {
            channel_uuid: string | null;
            level: components["schemas"]["Level"];
            objects: number;
            title: string;
            body: string;
        };
        PreviewRule: {
            rule_id: string;
            text: string;
            error: string | null;
            firing: number[];
            past_week: number | null;
        };
        ProblemOut: {
            field: string;
            message: string;
        };
        /** @description 这一档什么时候会达到：this_on 本月、last_on 上月，days 是近 30 天有几天。 */
        ReachOut: {
            this_on: string | null;
            last_on: string | null;
            days: number;
        };
        /** @enum {string} */
        ReleaseAction: "publish" | "rollback" | "disable" | "enable";
        ReleaseOut: {
            action: components["schemas"]["ReleaseAction"];
            status: components["schemas"]["ReleaseStatus"];
            author: string;
            reason: string | null;
            started_at: string;
            finished_at: string | null;
        };
        /** @enum {string} */
        ReleaseStatus: "applying" | "live" | "reverted";
        /** @enum {string} */
        Remind: "daily" | "never";
        /** @enum {string} */
        Repeat: "hourly" | "daily" | "once";
        /** @description 正在触发的一条告警。 */
        RingingOut: {
            object: string;
            level: components["schemas"]["Level"];
            value: string;
            since: string;
            silenced: boolean;
        };
        RisingOut: {
            count: number;
            objects: components["schemas"]["ObjectOut"][];
            channels: string[];
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        /** @description 哪些告警 → 发给谁。rules 空 = 全部规则；dimension 空 = 不看维度的取值。 */
        Route: {
            rules: string[];
            dimension: string;
            equals: string;
            channel_uuid: string | null;
            level: components["schemas"]["Level"];
            repeat: components["schemas"]["Repeat"];
            hours: components["schemas"]["Hours"];
        };
        /** @description 哪些告警 → 发给谁。rules 空 = 全部规则；dimension 空 = 不看维度的取值。 */
        RouteInput: {
            rules?: string[];
            dimension?: string;
            equals?: string;
            channel_uuid?: string | null;
            level?: components["schemas"]["Level"];
            repeat?: components["schemas"]["Repeat"];
            hours?: components["schemas"]["Hours"];
        };
        Rule: {
            id: string;
            name: string;
            expression: string;
            hold_minutes: number;
        };
        /** @description 没有保存时 reason 写原因，内容是最新的草稿。changed 是这次改了什么。 */
        RuleChangedOut: {
            name: string;
            category: string;
            can_edit: boolean;
            state: components["schemas"]["RuleState"];
            rev: number;
            version_no: number;
            unpublished?: string;
            metric: string;
            unit: string;
            span: components["schemas"]["Span"];
            group?: string;
            within?: string;
            only?: string[];
            levels: components["schemas"]["LevelOut"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
            problems: components["schemas"]["ProblemOut"][];
            trouble?: string;
            ringing: components["schemas"]["RingingOut"][];
            ringing_count: number;
            rang_in_30_days: number;
            trial: components["schemas"]["TrialOut"];
            updated_by: string;
            link: string | null;
            saved: boolean;
            reason?: components["schemas"]["NotSaved"];
            changed?: string;
        };
        /**
         * @description saved 为 false 时没有新建，内容是占着这个名称的那一条。
         *
         *     already 表示同样的草稿刚才已经建好了，没有再建一条。
         */
        RuleCreatedOut: {
            name: string;
            category: string;
            can_edit: boolean;
            state: components["schemas"]["RuleState"];
            rev: number;
            version_no: number;
            unpublished?: string;
            metric: string;
            unit: string;
            span: components["schemas"]["Span"];
            group?: string;
            within?: string;
            only?: string[];
            levels: components["schemas"]["LevelOut"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
            problems: components["schemas"]["ProblemOut"][];
            trouble?: string;
            ringing: components["schemas"]["RingingOut"][];
            ringing_count: number;
            rang_in_30_days: number;
            trial: components["schemas"]["TrialOut"];
            updated_by: string;
            link: string | null;
            saved: boolean;
            already: boolean;
            reason?: components["schemas"]["NotSaved"];
        };
        /** @description 一条业务告警规则：盯哪个数、按什么分开看、多少算超、通知谁。 */
        RuleDef: {
            name: string;
            metric: string;
            span: components["schemas"]["Span"];
            group: string;
            within: string;
            only: components["schemas"]["Picked"][];
            levels: components["schemas"]["Threshold"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
        };
        /** @description 一条业务告警规则：盯哪个数、按什么分开看、多少算超、通知谁。 */
        RuleDefInput: {
            name?: string;
            metric: string;
            span?: components["schemas"]["Span"];
            group?: string;
            within?: string;
            only?: components["schemas"]["PickedInput"][];
            levels: components["schemas"]["ThresholdInput"][];
            remind?: components["schemas"]["Remind"];
            window?: components["schemas"]["Window"];
            tell_recovery?: boolean;
        };
        RuleEditIn: {
            name?: components["schemas"]["Name"] | null;
            metric?: components["schemas"]["Said"] | null;
            span?: components["schemas"]["Span"] | null;
            group?: components["schemas"]["Said"] | null;
            within?: components["schemas"]["Said"] | null;
            only?: components["schemas"]["Said"][] | null;
            clear?: components["schemas"]["Clearable"][];
            levels?: components["schemas"]["LevelEditIn"][];
            remove_levels?: components["schemas"]["Level"][];
            remind?: components["schemas"]["Remind"] | null;
            window?: components["schemas"]["Window"] | null;
            tell_recovery?: boolean | null;
            rule: string;
            rev: number;
        };
        /** @description 一条规则。unreachable 为 true 表示选的渠道都用不了，告警了也没有人收到。 */
        RuleFoundOut: {
            name: string;
            category: string;
            state: components["schemas"]["RuleState"];
            unpublished_changes: boolean;
            watching: string[];
            conditions: string[];
            channels: string[];
            unreachable: boolean;
            ringing: number;
            link: string | null;
        };
        RuleIn: {
            definition: components["schemas"]["RuleDefInput"];
            publish?: boolean;
        };
        RuleInput: {
            id: string;
            name?: string;
            expression?: string;
            hold_minutes?: number;
        };
        RuleNew: {
            metric: components["schemas"]["Said"];
            span?: components["schemas"]["Span"];
            group?: components["schemas"]["Said"];
            within?: components["schemas"]["Said"];
            only?: components["schemas"]["Said"][];
            name: components["schemas"]["Name"];
            levels: components["schemas"]["LevelIn"][];
            remind?: components["schemas"]["Remind"];
            window?: components["schemas"]["Window"];
            tell_recovery?: boolean;
        };
        /** @description definition 是接着改的那一份：有草稿就是草稿，没有就是正在用的。 */
        RuleOut: {
            /** Format: uuid */
            rule_uuid: string;
            name: string;
            state: components["schemas"]["RuleState"];
            dirty: boolean;
            revision: number;
            live_version: number | null;
            category: components["schemas"]["CategoryOut"];
            definition: components["schemas"]["RuleDef"];
            problem: string | null;
            updated_by: string;
            updated_at: string;
        };
        /**
         * @description 一条规则接着改的那一份，全部写名称。rev 是第几次修改，改和发布时要带上。
         *
         *     state 是 draft 还没发布过、on 正在用、off 停用了；unpublished 是草稿和正在用的差在哪；
         *     trouble 是正在用的那一版算的时候出的问题。
         */
        RuleOutlineOut: {
            name: string;
            category: string;
            can_edit: boolean;
            state: components["schemas"]["RuleState"];
            rev: number;
            version_no: number;
            unpublished?: string;
            metric: string;
            unit: string;
            span: components["schemas"]["Span"];
            group?: string;
            within?: string;
            only?: string[];
            levels: components["schemas"]["LevelOut"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
            problems: components["schemas"]["ProblemOut"][];
            trouble?: string;
            ringing: components["schemas"]["RingingOut"][];
            ringing_count: number;
            rang_in_30_days: number;
            trial: components["schemas"]["TrialOut"];
            updated_by: string;
            link: string | null;
        };
        RulePreviewIn: {
            definition: components["schemas"]["RuleDefInput"];
            rule_uuid?: string | null;
            chosen?: string;
            offset?: number;
            limit?: number;
        };
        /** @description 按填的这些算一遍：现在是多少、哪天会达到、发布后马上触发哪些、对方收到什么。 */
        RulePreviewOut: {
            problems: components["schemas"]["RuleProblemOut"][];
            until: string | null;
            late: string | null;
            firing: number;
            objects: components["schemas"]["ObjectOut"][];
            count: number;
            chosen: components["schemas"]["ObjectOut"] | null;
            current: components["schemas"]["PointOut"][];
            previous: components["schemas"]["PointOut"][];
            reach: (components["schemas"]["ReachOut"] | null)[];
            rising: components["schemas"]["RisingOut"];
            note: components["schemas"]["NoteOut"] | null;
            gap: components["schemas"]["GapOut"] | null;
        };
        RuleProblemOut: {
            field: string;
            message: string;
        };
        /** @description already 表示没有新的草稿，正在用的就是这一份。 */
        RulePublishedOut: {
            name: string;
            category: string;
            can_edit: boolean;
            state: components["schemas"]["RuleState"];
            rev: number;
            version_no: number;
            unpublished?: string;
            metric: string;
            unit: string;
            span: components["schemas"]["Span"];
            group?: string;
            within?: string;
            only?: string[];
            levels: components["schemas"]["LevelOut"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
            problems: components["schemas"]["ProblemOut"][];
            trouble?: string;
            ringing: components["schemas"]["RingingOut"][];
            ringing_count: number;
            rang_in_30_days: number;
            trial: components["schemas"]["TrialOut"];
            updated_by: string;
            link: string | null;
            published: boolean;
            already?: boolean;
            reason?: components["schemas"]["NotPublished"];
        };
        RuleReleaseIn: {
            rule: string;
            rev: number;
        };
        RuleRollbackIn: {
            version: number;
            revision: number;
        };
        /** @description summary 是盯的什么：指标、时间范围、分组、筛选，一段一段的。 */
        RuleRow: {
            /** Format: uuid */
            rule_uuid: string;
            name: string;
            state: components["schemas"]["RuleState"];
            dirty: boolean;
            category: components["schemas"]["CategoryOut"];
            summary: string[];
            conditions: components["schemas"]["ConditionOut"][];
            channels: string[];
            unreachable: boolean;
            firing: number;
            problem: string | null;
            updated_by: string;
            updated_at: string;
        };
        RuleSaveIn: {
            definition: components["schemas"]["RuleDefInput"];
            publish?: boolean;
            revision: number;
        };
        RuleSavedOut: {
            /** Format: uuid */
            rule_uuid: string;
        };
        /** @enum {string} */
        RuleState: "draft" | "on" | "off";
        RuleSwitchIn: {
            rule: string;
            enabled: boolean;
        };
        RuleSwitchedOut: {
            name: string;
            category: string;
            can_edit: boolean;
            state: components["schemas"]["RuleState"];
            rev: number;
            version_no: number;
            unpublished?: string;
            metric: string;
            unit: string;
            span: components["schemas"]["Span"];
            group?: string;
            within?: string;
            only?: string[];
            levels: components["schemas"]["LevelOut"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
            problems: components["schemas"]["ProblemOut"][];
            trouble?: string;
            ringing: components["schemas"]["RingingOut"][];
            ringing_count: number;
            rang_in_30_days: number;
            trial: components["schemas"]["TrialOut"];
            updated_by: string;
            link: string | null;
            switched: boolean;
            reason?: components["schemas"]["NotSwitched"];
        };
        RuleTrialIn: {
            metric: components["schemas"]["Said"];
            span?: components["schemas"]["Span"];
            group?: components["schemas"]["Said"];
            within?: components["schemas"]["Said"];
            only?: components["schemas"]["Said"][];
            tries?: components["schemas"]["TryIn"][];
        };
        RuleVersionOut: {
            version: number;
            changes: string;
            author: string;
            created_at: string;
        };
        RuleVersionsOut: {
            data: components["schemas"]["RuleVersionOut"][];
            total: number;
        };
        RulesOut: {
            data: components["schemas"]["RuleRow"][];
            total: number;
        };
        Said: string;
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
        /** @description days 是几天后，null 是这个月的数出完。 */
        SilenceChoiceOut: {
            until: string;
            days: number | null;
        };
        SilenceIn: {
            alert_uuids: string[];
            hours: number;
            reason: string;
        };
        SilenceOut: {
            until: string;
            by: string;
            reason: string;
        };
        /**
         * @description 盯多长时间的数：昨天一天，或本月累计。都按数据的日期算。
         * @enum {string}
         */
        Span: "day" | "month";
        /** @enum {string} */
        SystemAlerts: "none" | "critical" | "all";
        Table: {
            table: string;
            date?: string;
            /** Format: time */
            deadline: string;
            metrics: components["schemas"]["Metric"][];
            dimensions?: components["schemas"]["Breakdown"][];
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
        Threshold: {
            level: components["schemas"]["Level"];
            op: components["schemas"]["Op"];
            value: number | null;
            channels: string[];
        };
        ThresholdInput: {
            level?: components["schemas"]["Level"];
            op?: components["schemas"]["Op"];
            value?: number | null;
            channels?: string[];
        };
        ThresholdOut: {
            level: components["schemas"]["Level"];
            op: components["schemas"]["Op"];
            value: number;
        };
        ToVersionIn: {
            version: number;
        };
        ToldOut: {
            message_uuid: string | null;
            channel: string;
            level: components["schemas"]["Level"];
            at: string;
            status: components["schemas"]["MessageStatus"];
            error: string | null;
        };
        TrendOut: {
            unit: string;
            digits: number;
            span: components["schemas"]["Span"];
            current: components["schemas"]["PointOut"][];
            previous: components["schemas"]["PointOut"][];
            thresholds: components["schemas"]["ThresholdOut"][];
        };
        TrialNoticeOut: {
            title: string;
            body: string;
        };
        /**
         * @description 用本企业现有的数算一遍，不通知任何人。
         *
         *     tried 为 false 是没有算成，why_not 写原因：不等于没有超。would_ring、notice 只有规则才有。
         */
        TrialOut: {
            tried: boolean;
            why_not?: string;
            data_until?: string;
            late?: string;
            figures?: components["schemas"]["FiguresOut"];
            bars?: components["schemas"]["BarOut"][];
            would_ring?: components["schemas"]["WouldRingOut"];
            notice?: components["schemas"]["TrialNoticeOut"];
            warnings?: string[];
        };
        /** @description 要试的一个阈值。 */
        TryIn: {
            op?: components["schemas"]["Op"];
            value: components["schemas"]["Number"];
        };
        UnsilenceIn: {
            alert_uuids: string[];
        };
        UsageLimitsOut: {
            rules: number;
            channels: number;
            notices: number;
        };
        UsageOut: {
            data: components["schemas"]["CompanyUsageOut"][];
            total: number;
            limits: components["schemas"]["UsageLimitsOut"];
        };
        UsedBotOut: {
            /** Format: uuid */
            uuid: string;
            status: string;
            name: string | null;
            channel_name: string | null;
            reason: string | null;
        };
        Value: {
            column: string;
            name: string;
            unit: string;
        };
        ValueInput: {
            column: string;
            name?: string;
            unit?: string;
        };
        ValueOut: {
            name: string;
            value: string | null;
        };
        VersionOut: {
            version: number;
            summary: string;
            author: string;
            created_at: string;
            definition: components["schemas"]["Definition"];
        };
        VersionsOut: {
            data: components["schemas"]["VersionOut"][];
            total: number;
        };
        /** @enum {string} */
        Window: "daytime" | "anytime";
        /** @description 照这样发布，马上会触发哪些、通知谁。tell_at 是要等到通知时段才发，没有就是马上发。 */
        WouldRingOut: {
            count: number;
            items: components["schemas"]["ValueOut"][];
            channels: string[];
            tell_at?: string;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AlertConfigOut = components['schemas']['AlertConfigOut'];
export type AlertKind = components['schemas']['AlertKind'];
export type AlertOut = components['schemas']['AlertOut'];
export type AlertSilenceIn = components['schemas']['AlertSilenceIn'];
export type AlertSourceIn = components['schemas']['AlertSourceIn'];
export type AlertSourceOut = components['schemas']['AlertSourceOut'];
export type AlertState = components['schemas']['AlertState'];
export type AlertTrendOut = components['schemas']['AlertTrendOut'];
export type AlertsOut = components['schemas']['AlertsOut'];
export type BarOut = components['schemas']['BarOut'];
export type BaseRuleOut = components['schemas']['BaseRuleOut'];
export type BaseRulesOut = components['schemas']['BaseRulesOut'];
export type BizAlertOut = components['schemas']['BizAlertOut'];
export type BizAlertRow = components['schemas']['BizAlertRow'];
export type BizAlertsOut = components['schemas']['BizAlertsOut'];
export type BizChannelIn = components['schemas']['BizChannelIn'];
export type BizChannelOut = components['schemas']['BizChannelOut'];
export type BizChannelSavedOut = components['schemas']['BizChannelSavedOut'];
export type BizChannelTestOut = components['schemas']['BizChannelTestOut'];
export type BizChannelsOut = components['schemas']['BizChannelsOut'];
export type BotFormat = components['schemas']['BotFormat'];
export type BotOut = components['schemas']['BotOut'];
export type BotsOut = components['schemas']['BotsOut'];
export type Breakdown = components['schemas']['Breakdown'];
export type Catalog = components['schemas']['Catalog'];
export type CatalogOut = components['schemas']['CatalogOut'];
export type Category = components['schemas']['Category'];
export type CategoryFoundOut = components['schemas']['CategoryFoundOut'];
export type CategoryOut = components['schemas']['CategoryOut'];
export type Cell = components['schemas']['Cell'];
export type ChannelBody = components['schemas']['ChannelBody'];
export type ChannelBotOut = components['schemas']['ChannelBotOut'];
export type ChannelChoiceOut = components['schemas']['ChannelChoiceOut'];
export type ChannelChoicesOut = components['schemas']['ChannelChoicesOut'];
export type ChannelFoundOut = components['schemas']['ChannelFoundOut'];
export type ChannelKind = components['schemas']['ChannelKind'];
export type ChannelOut = components['schemas']['ChannelOut'];
export type ChannelTestOut = components['schemas']['ChannelTestOut'];
export type Channels = components['schemas']['Channels'];
export type ChannelsOut = components['schemas']['ChannelsOut'];
export type CheckIn = components['schemas']['CheckIn'];
export type CheckOut = components['schemas']['CheckOut'];
export type Clearable = components['schemas']['Clearable'];
export type CompanyUsageOut = components['schemas']['CompanyUsageOut'];
export type ConditionOut = components['schemas']['ConditionOut'];
export type ConfigCreatedOut = components['schemas']['ConfigCreatedOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type ConfigRow = components['schemas']['ConfigRow'];
export type ConfigState = components['schemas']['ConfigState'];
export type ConfigsOut = components['schemas']['ConfigsOut'];
export type DataOut = components['schemas']['DataOut'];
export type Definition = components['schemas']['Definition'];
export type DefinitionInput = components['schemas']['DefinitionInput'];
export type Dimension = components['schemas']['Dimension'];
export type DimensionInput = components['schemas']['DimensionInput'];
export type DimensionOut = components['schemas']['DimensionOut'];
export type EndReason = components['schemas']['EndReason'];
export type FiguresOut = components['schemas']['FiguresOut'];
export type FoundMemberOut = components['schemas']['FoundMemberOut'];
export type FoundOut = components['schemas']['FoundOut'];
export type FoundPersonOut = components['schemas']['FoundPersonOut'];
export type Gap = components['schemas']['Gap'];
export type GapOut = components['schemas']['GapOut'];
export type GroupBotOut = components['schemas']['GroupBotOut'];
export type GroupBotsOut = components['schemas']['GroupBotsOut'];
export type HistoryOut = components['schemas']['HistoryOut'];
export type HookAlertIn = components['schemas']['HookAlertIn'];
export type HookIn = components['schemas']['HookIn'];
export type Hours = components['schemas']['Hours'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type JobsOut = components['schemas']['JobsOut'];
export type Level = components['schemas']['Level'];
export type LevelEditIn = components['schemas']['LevelEditIn'];
export type LevelIn = components['schemas']['LevelIn'];
export type LevelOut = components['schemas']['LevelOut'];
export type LimitsOut = components['schemas']['LimitsOut'];
export type MeOut = components['schemas']['MeOut'];
export type MemberOut = components['schemas']['MemberOut'];
export type MembersOut = components['schemas']['MembersOut'];
export type MessageOut = components['schemas']['MessageOut'];
export type MessageStatus = components['schemas']['MessageStatus'];
export type MessagesOut = components['schemas']['MessagesOut'];
export type Metric = components['schemas']['Metric'];
export type MetricFoundOut = components['schemas']['MetricFoundOut'];
export type MetricOut = components['schemas']['MetricOut'];
export type MetricsOut = components['schemas']['MetricsOut'];
export type Name = components['schemas']['Name'];
export type NotPublished = components['schemas']['NotPublished'];
export type NotSaved = components['schemas']['NotSaved'];
export type NotSwitched = components['schemas']['NotSwitched'];
export type NoteOut = components['schemas']['NoteOut'];
export type NoticeKind = components['schemas']['NoticeKind'];
export type NoticeOut = components['schemas']['NoticeOut'];
export type NoticeState = components['schemas']['NoticeState'];
export type NoticesOut = components['schemas']['NoticesOut'];
export type Number = components['schemas']['Number'];
export type ObjectOut = components['schemas']['ObjectOut'];
export type Op = components['schemas']['Op'];
export type OptionOut = components['schemas']['OptionOut'];
export type OptionsOut = components['schemas']['OptionsOut'];
export type PeopleOut = components['schemas']['PeopleOut'];
export type PersonOut = components['schemas']['PersonOut'];
export type Picked = components['schemas']['Picked'];
export type PickedInput = components['schemas']['PickedInput'];
export type PointOut = components['schemas']['PointOut'];
export type PreviewColumn = components['schemas']['PreviewColumn'];
export type PreviewIn = components['schemas']['PreviewIn'];
export type PreviewOut = components['schemas']['PreviewOut'];
export type PreviewRoute = components['schemas']['PreviewRoute'];
export type PreviewRule = components['schemas']['PreviewRule'];
export type ProblemOut = components['schemas']['ProblemOut'];
export type ReachOut = components['schemas']['ReachOut'];
export type ReleaseAction = components['schemas']['ReleaseAction'];
export type ReleaseOut = components['schemas']['ReleaseOut'];
export type ReleaseStatus = components['schemas']['ReleaseStatus'];
export type Remind = components['schemas']['Remind'];
export type Repeat = components['schemas']['Repeat'];
export type RingingOut = components['schemas']['RingingOut'];
export type RisingOut = components['schemas']['RisingOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type Route = components['schemas']['Route'];
export type RouteInput = components['schemas']['RouteInput'];
export type Rule = components['schemas']['Rule'];
export type RuleChangedOut = components['schemas']['RuleChangedOut'];
export type RuleCreatedOut = components['schemas']['RuleCreatedOut'];
export type RuleDef = components['schemas']['RuleDef'];
export type RuleDefInput = components['schemas']['RuleDefInput'];
export type RuleEditIn = components['schemas']['RuleEditIn'];
export type RuleFoundOut = components['schemas']['RuleFoundOut'];
export type RuleIn = components['schemas']['RuleIn'];
export type RuleInput = components['schemas']['RuleInput'];
export type RuleNew = components['schemas']['RuleNew'];
export type RuleOut = components['schemas']['RuleOut'];
export type RuleOutlineOut = components['schemas']['RuleOutlineOut'];
export type RulePreviewIn = components['schemas']['RulePreviewIn'];
export type RulePreviewOut = components['schemas']['RulePreviewOut'];
export type RuleProblemOut = components['schemas']['RuleProblemOut'];
export type RulePublishedOut = components['schemas']['RulePublishedOut'];
export type RuleReleaseIn = components['schemas']['RuleReleaseIn'];
export type RuleRollbackIn = components['schemas']['RuleRollbackIn'];
export type RuleRow = components['schemas']['RuleRow'];
export type RuleSaveIn = components['schemas']['RuleSaveIn'];
export type RuleSavedOut = components['schemas']['RuleSavedOut'];
export type RuleState = components['schemas']['RuleState'];
export type RuleSwitchIn = components['schemas']['RuleSwitchIn'];
export type RuleSwitchedOut = components['schemas']['RuleSwitchedOut'];
export type RuleTrialIn = components['schemas']['RuleTrialIn'];
export type RuleVersionOut = components['schemas']['RuleVersionOut'];
export type RuleVersionsOut = components['schemas']['RuleVersionsOut'];
export type RulesOut = components['schemas']['RulesOut'];
export type Said = components['schemas']['Said'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SilenceChoiceOut = components['schemas']['SilenceChoiceOut'];
export type SilenceIn = components['schemas']['SilenceIn'];
export type SilenceOut = components['schemas']['SilenceOut'];
export type Span = components['schemas']['Span'];
export type SystemAlerts = components['schemas']['SystemAlerts'];
export type Table = components['schemas']['Table'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type Threshold = components['schemas']['Threshold'];
export type ThresholdInput = components['schemas']['ThresholdInput'];
export type ThresholdOut = components['schemas']['ThresholdOut'];
export type ToVersionIn = components['schemas']['ToVersionIn'];
export type ToldOut = components['schemas']['ToldOut'];
export type TrendOut = components['schemas']['TrendOut'];
export type TrialNoticeOut = components['schemas']['TrialNoticeOut'];
export type TrialOut = components['schemas']['TrialOut'];
export type TryIn = components['schemas']['TryIn'];
export type UnsilenceIn = components['schemas']['UnsilenceIn'];
export type UsageLimitsOut = components['schemas']['UsageLimitsOut'];
export type UsageOut = components['schemas']['UsageOut'];
export type UsedBotOut = components['schemas']['UsedBotOut'];
export type Value = components['schemas']['Value'];
export type ValueInput = components['schemas']['ValueInput'];
export type ValueOut = components['schemas']['ValueOut'];
export type VersionOut = components['schemas']['VersionOut'];
export type VersionsOut = components['schemas']['VersionsOut'];
export type Window = components['schemas']['Window'];
export type WouldRingOut = components['schemas']['WouldRingOut'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
