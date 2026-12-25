// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write monitoring

export interface paths {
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
        /** @description 平台自己坏没坏的那些：在代码仓库里、随部署更新，这里问 Prometheus 正在算哪几条。 */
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
        /** @description 在响的不分页：每个对象至少占一条时间序列，总数有上限。 */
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
                        "application/json": components["schemas"]["PastAlertsOut"];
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
    "/ops/v1/monitoring/messengers": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 各个渠道里用来给个人发通知的机器人；open=false 是没有接入消息服务。 */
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
                        "application/json": components["schemas"]["MessengersOut"];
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
    "/ops/v1/monitoring/messengers/{channel}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 添加这个渠道的机器人，已经有的更换凭据。凭据只交给消息服务，本服务不存。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    channel: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MessengerBody"];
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
            collect: components["schemas"]["CollectOut"] | null;
            release: components["schemas"]["ReleaseOut"] | null;
            sql_open: boolean;
        };
        AlertGroupOut: {
            kind: components["schemas"]["AlertKind"];
            name: string;
            config_uuid: string | null;
            summary: string;
            level: string;
            service: string;
            conditions: string[];
            started_at: string;
            objects: components["schemas"]["AlertObject"][];
        };
        /** @enum {string} */
        AlertKind: "base" | "business";
        AlertObject: {
            /** Format: uuid */
            alert_uuid: string;
            name: string;
            rule: string;
            values: string[];
            started_at: string;
            ended_at: string | null;
            silence: components["schemas"]["SilenceOut"] | null;
            told: components["schemas"]["ToldOut"][];
        };
        AlertsOut: {
            data: components["schemas"]["AlertGroupOut"][];
            total: number;
        };
        BaseRuleOut: {
            name: string;
            level: string;
            summary: string;
            query: string;
            hold_seconds: number;
            firing: boolean;
            week: number;
        };
        BaseRulesOut: {
            data: components["schemas"]["BaseRuleOut"][];
            total: number;
        };
        /**
         * @description 哪一家的群机器人：地址在哪个域名下、消息长什么样都不同。
         * @enum {string}
         */
        BotFormat: "feishu" | "dingtalk" | "wecom";
        Cell: string | number | null;
        ChannelBody: {
            name: string;
            kind: components["schemas"]["ChannelKind"];
            url?: string | null;
            addresses?: string[];
            platform?: string | null;
            people?: string[];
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
            platform: string | null;
            people: components["schemas"]["PersonOut"][];
            fixed: boolean;
            last_sent_at: string | null;
            failures: number;
            last_error: string | null;
        };
        ChannelTestOut: {
            error: string | null;
        };
        ChannelsOut: {
            data: components["schemas"]["ChannelOut"][];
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
        /** @description SQL 最近跑得怎么样；PromQL 没有。 */
        CollectOut: {
            last_run_at: string | null;
            ok_at: string | null;
            data_at: string | null;
            elapsed_ms: number | null;
            failures: number;
            error: string | null;
            series: number;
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
            version: number;
            updated_by: string;
            /** Format: date-time */
            updated_at: string;
        };
        ConfigRevisionOut: {
            version: number;
            value: unknown | null;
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
            source: components["schemas"]["Source"];
            dimensions: string[];
            values: string[];
            rules: string[];
            channels: string[];
            firing: number;
            week: number;
            collect: components["schemas"]["CollectOut"] | null;
            release: components["schemas"]["ReleaseOut"] | null;
        };
        /** @enum {string} */
        ConfigState: "draft" | "on" | "off";
        ConfigsOut: {
            data: components["schemas"]["ConfigRow"][];
            total: number;
            series: number;
            max_series: number;
            sql_open: boolean;
        };
        Definition: {
            name: string;
            source: components["schemas"]["Source"];
            query: string;
            /** @enum {integer} */
            every_minutes: 1 | 5 | 15 | 60;
            dimensions: components["schemas"]["Dimension"][];
            values: components["schemas"]["Value"][];
            rules: components["schemas"]["Rule"][];
            routes: components["schemas"]["Route"][];
        };
        DefinitionInput: {
            name: string;
            source?: components["schemas"]["Source"];
            query?: string;
            /** @enum {integer} */
            every_minutes?: 1 | 5 | 15 | 60;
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
        FoundPersonOut: {
            uid: string;
            name: string;
            account: string;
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
        MessengerBody: {
            credential: {
                [key: string]: string;
            };
        };
        MessengerField: {
            code: string;
            label: string;
            secret: boolean;
        };
        MessengerOut: {
            channel: string;
            channel_name: string;
            fields: components["schemas"]["MessengerField"][];
            steps: string[];
            added: boolean;
            status: string | null;
            reason: string | null;
        };
        MessengersOut: {
            open: boolean;
            data: components["schemas"]["MessengerOut"][];
        };
        PastAlert: {
            /** Format: uuid */
            alert_uuid: string;
            name: string;
            rule: string;
            values: string[];
            started_at: string;
            ended_at: string | null;
            silence: components["schemas"]["SilenceOut"] | null;
            told: components["schemas"]["ToldOut"][];
            kind: components["schemas"]["AlertKind"];
            title: string;
            config_uuid: string | null;
        };
        PastAlertsOut: {
            data: components["schemas"]["PastAlert"][];
            total: number;
        };
        PeopleOut: {
            data: components["schemas"]["FoundPersonOut"][];
        };
        PersonOut: {
            uid: string;
            name: string;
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
            data_at: string | null;
            problems: components["schemas"]["ProblemOut"][];
            rules: components["schemas"]["PreviewRule"][];
            routes: components["schemas"]["PreviewRoute"][];
            series: number;
            series_of_others: number;
            max_series: number;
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
        Repeat: "hourly" | "daily" | "once";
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
        RuleInput: {
            id: string;
            name?: string;
            expression?: string;
            hold_minutes?: number;
        };
        SetIn: {
            value?: unknown | null;
            expected_version: number;
            note?: string;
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
        /** @enum {string} */
        Source: "sql" | "promql";
        ToVersionIn: {
            version: number;
        };
        ToldOut: {
            channel: string;
            level: components["schemas"]["Level"];
            at: string;
            status: components["schemas"]["MessageStatus"];
        };
        UnsilenceIn: {
            alert_uuids: string[];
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
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AlertConfigOut = components['schemas']['AlertConfigOut'];
export type AlertGroupOut = components['schemas']['AlertGroupOut'];
export type AlertKind = components['schemas']['AlertKind'];
export type AlertObject = components['schemas']['AlertObject'];
export type AlertsOut = components['schemas']['AlertsOut'];
export type BaseRuleOut = components['schemas']['BaseRuleOut'];
export type BaseRulesOut = components['schemas']['BaseRulesOut'];
export type BotFormat = components['schemas']['BotFormat'];
export type Cell = components['schemas']['Cell'];
export type ChannelBody = components['schemas']['ChannelBody'];
export type ChannelKind = components['schemas']['ChannelKind'];
export type ChannelOut = components['schemas']['ChannelOut'];
export type ChannelTestOut = components['schemas']['ChannelTestOut'];
export type ChannelsOut = components['schemas']['ChannelsOut'];
export type CheckIn = components['schemas']['CheckIn'];
export type CheckOut = components['schemas']['CheckOut'];
export type CollectOut = components['schemas']['CollectOut'];
export type ConfigCreatedOut = components['schemas']['ConfigCreatedOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type ConfigRow = components['schemas']['ConfigRow'];
export type ConfigState = components['schemas']['ConfigState'];
export type ConfigsOut = components['schemas']['ConfigsOut'];
export type Definition = components['schemas']['Definition'];
export type DefinitionInput = components['schemas']['DefinitionInput'];
export type Dimension = components['schemas']['Dimension'];
export type DimensionInput = components['schemas']['DimensionInput'];
export type FoundPersonOut = components['schemas']['FoundPersonOut'];
export type HookAlertIn = components['schemas']['HookAlertIn'];
export type HookIn = components['schemas']['HookIn'];
export type Hours = components['schemas']['Hours'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type JobsOut = components['schemas']['JobsOut'];
export type Level = components['schemas']['Level'];
export type MessageOut = components['schemas']['MessageOut'];
export type MessageStatus = components['schemas']['MessageStatus'];
export type MessagesOut = components['schemas']['MessagesOut'];
export type MessengerBody = components['schemas']['MessengerBody'];
export type MessengerField = components['schemas']['MessengerField'];
export type MessengerOut = components['schemas']['MessengerOut'];
export type MessengersOut = components['schemas']['MessengersOut'];
export type PastAlert = components['schemas']['PastAlert'];
export type PastAlertsOut = components['schemas']['PastAlertsOut'];
export type PeopleOut = components['schemas']['PeopleOut'];
export type PersonOut = components['schemas']['PersonOut'];
export type PreviewColumn = components['schemas']['PreviewColumn'];
export type PreviewIn = components['schemas']['PreviewIn'];
export type PreviewOut = components['schemas']['PreviewOut'];
export type PreviewRoute = components['schemas']['PreviewRoute'];
export type PreviewRule = components['schemas']['PreviewRule'];
export type ProblemOut = components['schemas']['ProblemOut'];
export type ReleaseAction = components['schemas']['ReleaseAction'];
export type ReleaseOut = components['schemas']['ReleaseOut'];
export type ReleaseStatus = components['schemas']['ReleaseStatus'];
export type Repeat = components['schemas']['Repeat'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type Route = components['schemas']['Route'];
export type RouteInput = components['schemas']['RouteInput'];
export type Rule = components['schemas']['Rule'];
export type RuleInput = components['schemas']['RuleInput'];
export type SetIn = components['schemas']['SetIn'];
export type SilenceIn = components['schemas']['SilenceIn'];
export type SilenceOut = components['schemas']['SilenceOut'];
export type Source = components['schemas']['Source'];
export type ToVersionIn = components['schemas']['ToVersionIn'];
export type ToldOut = components['schemas']['ToldOut'];
export type UnsilenceIn = components['schemas']['UnsilenceIn'];
export type Value = components['schemas']['Value'];
export type ValueInput = components['schemas']['ValueInput'];
export type VersionOut = components['schemas']['VersionOut'];
export type VersionsOut = components['schemas']['VersionsOut'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
