// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write message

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
    "/v1/me/accounts": {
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
                        "application/json": components["schemas"]["AccountOut"][];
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
    "/v1/me/accounts/{channel}/code": {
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
                        "application/json": components["schemas"]["CodeOut"];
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
    "/v1/me/accounts/{channel}": {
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
    "/v1/options": {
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
    "/v1/channels": {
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
                        "application/json": components["schemas"]["ChannelOut"][];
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
    "/v1/bots/selectable": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 调用的系统可以选用的机器人：在消息服务创建、归这个系统、状态正常。
         *
         *     kind：app 能和人对话、按人发通知；group 是群机器人，只能往所在的群发。
         */
        get: {
            parameters: {
                query?: {
                    kind?: "app" | "group";
                    channel?: string | null;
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
                        "application/json": components["schemas"]["SelectableOut"];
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
    "/v1/bots/batch": {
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
                    "application/json": components["schemas"]["BotIdsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BotOut"][];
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
        get: {
            parameters: {
                query?: {
                    page?: number;
                    size?: number;
                    q?: string;
                    system?: string | null;
                    channel?: string | null;
                    kind?: components["schemas"]["ChannelKind"] | null;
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
                        "application/json": components["schemas"]["BotPageOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description 机器人只在这里创建。system 是收消息、能选用它的系统，创建后不能改。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["BotIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BotOut"];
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
    "/v1/bots/{bot_uuid}": {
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
                    bot_uuid: string;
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
                        "application/json": components["schemas"]["BotDetailOut"];
                    };
                };
            };
        };
        /** @description 改名称和渠道的可选设置，例如钉钉的 AI 卡片模板；没给的设置清空。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    bot_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["BotEditIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BotOut"];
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
                    bot_uuid: string;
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
    "/v1/bots/{bot_uuid}/credential": {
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
                    bot_uuid: string;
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
    "/v1/bots/{bot_uuid}/test": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 发一条测试消息给自己；结果看返回的那条消息记录。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    bot_uuid: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                202: {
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
    "/v1/bots/{bot_uuid}/disable": {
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
                    bot_uuid: string;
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
                        "application/json": components["schemas"]["BotOut"];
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
    "/v1/bots/{bot_uuid}/enable": {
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
                    bot_uuid: string;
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
                        "application/json": components["schemas"]["BotOut"];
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
    "/v1/bots/{bot_uuid}/matches": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    show?: components["schemas"]["MatchFilter"];
                    q?: string;
                    page?: number;
                    size?: number;
                };
                header?: never;
                path: {
                    bot_uuid: string;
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
                        "application/json": components["schemas"]["MatchPageOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description 现在就按手机号重新找这几个人，不等发通知时再找。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    bot_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["PeopleIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MatchOut"][];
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
    "/v1/messages": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 发到会话里。button 是消息底部的链接按钮；live 是要收尾的那条「正在写」的编号。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MessagesIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                202: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AcceptedOut"];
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
    "/v1/messages/live": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * @description 边写边更新：每次交到目前为止的全文，同一个 id 更新同一条；text 为空只显示「处理中」。
         *
         *     live 为 false：这个机器人不支持或没开启，不用再交，写完用 /v1/messages 发一条就行。
         *     wait_s：过多久再交下一次。写完了用 /v1/messages 发全文，live 填这里的 id。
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
                    "application/json": components["schemas"]["LiveIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["LiveOut"];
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
    "/v1/messages/batch": {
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
                    "application/json": components["schemas"]["MessageIdsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MessageStatusOut"][];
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
    "/v1/notices": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 按人发通知：to 是用户中心的员工编号，不用先有会话，也不用对方验证过。
         *
         *     群机器人发到它所在的群，to 留空。
         *
         *     标题会显示在正文上面，正文里不用再写；button 是底部的链接按钮。
         *
         *     同一个 id 只发一次；发没发到用 /v1/notices/batch 逐人看。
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
                    "application/json": components["schemas"]["NoticesIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                202: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AcceptedOut"];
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
    "/v1/notices/batch": {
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
                    "application/json": components["schemas"]["NoticeIdsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["NoticeStatusOut"][];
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
    "/v1/records": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    direction?: components["schemas"]["Direction"] | null;
                    status?: components["schemas"]["RecordStatus"] | null;
                    system?: string | null;
                    channel?: string | null;
                    bot?: string | null;
                    q?: string;
                    cursor?: string | null;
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
                        "application/json": components["schemas"]["RecordPageOut"];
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
    "/v1/records/statuses": {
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
                        "application/json": components["schemas"]["StatusOut"][];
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
    "/v1/records/{direction}/{record_uuid}": {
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
                    direction: components["schemas"]["Direction"];
                    record_uuid: string;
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
                        "application/json": components["schemas"]["RecordDetailOut"];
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
    "/v1/records/out/{record_uuid}/resend": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 重新发送没送达的部分：已经收到的人不会再收到。结果未知的会再发一次。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    record_uuid: string;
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
    "/v1/records/out/{record_uuid}/settle": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 结果未知的标记为已送达。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    record_uuid: string;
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
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        AcceptedOut: {
            accepted: number;
        };
        AccountOut: {
            channel: string;
            channel_name: string;
            linked: boolean;
            display_name: string | null;
            verified_at: string | null;
        };
        BotDetailOut: {
            id: string;
            channel: string;
            channel_name: string;
            kind: components["schemas"]["ChannelKind"];
            name: string;
            system: string;
            system_name: string;
            status: components["schemas"]["BotStatus"];
            reason: string | null;
            connected: boolean;
            last_in_at: string | null;
            created_at: string;
            created_by: string;
            channel_form: components["schemas"]["ChannelFormOut"];
            options: {
                [key: string]: string;
            };
            last_send: components["schemas"]["LastSendOut"] | null;
        };
        BotEditIn: {
            options?: {
                [key: string]: string;
            };
            name: string;
        };
        BotIdsIn: {
            ids: string[];
        };
        BotIn: {
            options?: {
                [key: string]: string;
            };
            name: string;
            credential: {
                [key: string]: string;
            };
            system: string;
            channel: string;
        };
        BotOut: {
            id: string;
            channel: string;
            channel_name: string;
            kind: components["schemas"]["ChannelKind"];
            name: string;
            system: string;
            system_name: string;
            status: components["schemas"]["BotStatus"];
            reason: string | null;
            connected: boolean;
            last_in_at: string | null;
            created_at: string;
        };
        BotPageOut: {
            items: components["schemas"]["BotRowOut"][];
            total: number;
        };
        BotRowOut: {
            id: string;
            channel: string;
            channel_name: string;
            kind: components["schemas"]["ChannelKind"];
            name: string;
            system: string;
            system_name: string;
            status: components["schemas"]["BotStatus"];
            reason: string | null;
            connected: boolean;
            last_in_at: string | null;
            created_at: string;
            created_by: string;
        };
        /** @enum {string} */
        BotStatus: "ready" | "invalid" | "disabled";
        ButtonIn: {
            text: string;
            url: string;
        };
        ChannelFormOut: {
            code: string;
            name: string;
            kind: components["schemas"]["ChannelKind"];
            fields: components["schemas"]["FieldOut"][];
            steps: string[];
            options: components["schemas"]["OptionOut"][];
        };
        /** @enum {string} */
        ChannelKind: "app" | "group";
        ChannelOut: {
            code: string;
            name: string;
            kind: components["schemas"]["ChannelKind"];
        };
        ClientId: string;
        CodeOut: {
            code: string;
            expires_in: number;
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
        CredentialIn: {
            credential: {
                [key: string]: string;
            };
        };
        /** @enum {string} */
        Direction: "in" | "out";
        FieldOut: {
            code: string;
            label: string;
            secret: boolean;
            required: boolean;
        };
        LastSendOut: {
            at: string;
            status: components["schemas"]["SendStatus"];
            reason: string | null;
        };
        LiveIn: {
            id: components["schemas"]["ClientId"];
            /** Format: uuid */
            chat_id: string;
            text?: string;
        };
        LiveOut: {
            live: boolean;
            wait_s: number;
        };
        /** @enum {string} */
        MatchFilter: "all" | "matched" | "unmatched";
        MatchOut: {
            uid: string;
            name: string;
            dept: string | null;
            phone: string | null;
            state: components["schemas"]["MatchState"];
            reason: string | null;
            advice: string | null;
            checked_at: string | null;
        };
        MatchPageOut: {
            items: components["schemas"]["MatchOut"][];
            total: number;
        };
        /** @enum {string} */
        MatchState: "verified" | "matched" | "unmatched" | "pending";
        MeOut: {
            uid: string;
            name: string;
            manager: boolean;
        };
        MessageIdsIn: {
            ids: components["schemas"]["ClientId"][];
        };
        MessageIn: {
            id: components["schemas"]["ClientId"];
            /** Format: uuid */
            chat_id: string;
            title: string;
            text: string;
            button?: components["schemas"]["ButtonIn"] | null;
            live?: components["schemas"]["ClientId"] | null;
        };
        MessageStatusOut: {
            id: string;
            status: components["schemas"]["SendStatus"];
            reason: string | null;
        };
        MessagesIn: {
            messages: components["schemas"]["MessageIn"][];
        };
        NamedOut: {
            code: string;
            name: string;
        };
        NoticeIdsIn: {
            ids: components["schemas"]["ClientId"][];
        };
        NoticeIn: {
            id: components["schemas"]["ClientId"];
            /** Format: uuid */
            bot_id: string;
            to?: string[];
            title: string;
            text: string;
            button?: components["schemas"]["ButtonIn"] | null;
        };
        NoticeStatusOut: {
            id: string;
            status: components["schemas"]["SendStatus"];
            reason: string | null;
            people: components["schemas"]["PersonStatusOut"][];
        };
        NoticesIn: {
            notices: components["schemas"]["NoticeIn"][];
        };
        OptionOut: {
            code: string;
            label: string;
            hint: string;
        };
        OptionsOut: {
            systems: components["schemas"]["NamedOut"][];
            channels: components["schemas"]["ChannelFormOut"][];
        };
        PeopleIn: {
            uids: string[];
        };
        PersonLineOut: {
            name: string;
            status: components["schemas"]["SendStatus"];
            reason: string | null;
        };
        PersonStatusOut: {
            uid: string;
            status: components["schemas"]["SendStatus"];
            reason: string | null;
        };
        RecordDetailOut: {
            id: string;
            direction: components["schemas"]["Direction"];
            at: string;
            title: string;
            who: string;
            people: number;
            bot_id: string;
            bot_name: string | null;
            channel_name: string | null;
            system_name: string | null;
            status: components["schemas"]["RecordStatus"];
            status_name: string;
            steps: components["schemas"]["StepOut"][];
            recipients: components["schemas"]["PersonLineOut"][];
            private: boolean;
            text: string | null;
            can_resend: boolean;
        };
        RecordOut: {
            id: string;
            direction: components["schemas"]["Direction"];
            at: string;
            title: string;
            who: string;
            people: number;
            bot_id: string;
            bot_name: string | null;
            channel_name: string | null;
            system_name: string | null;
            status: components["schemas"]["RecordStatus"];
            status_name: string;
        };
        RecordPageOut: {
            items: components["schemas"]["RecordOut"][];
            next: string | null;
        };
        /** @enum {string} */
        RecordStatus: "sending" | "sent" | "partial" | "unmatched" | "unknown" | "failed" | "handling" | "handed" | "stuck" | "held" | "expired" | "ignored";
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        SelectableOut: {
            items: components["schemas"]["BotOut"][];
            total: number;
        };
        /** @enum {string} */
        SendStatus: "queued" | "sending" | "sent" | "failed" | "unknown";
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
        StatusOut: {
            code: components["schemas"]["RecordStatus"];
            name: string;
            direction: components["schemas"]["Direction"];
        };
        StepOut: {
            text: string;
            ok: boolean;
            at: string | null;
            note: string | null;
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
        TestOut: {
            record_id: string;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AcceptedOut = components['schemas']['AcceptedOut'];
export type AccountOut = components['schemas']['AccountOut'];
export type BotDetailOut = components['schemas']['BotDetailOut'];
export type BotEditIn = components['schemas']['BotEditIn'];
export type BotIdsIn = components['schemas']['BotIdsIn'];
export type BotIn = components['schemas']['BotIn'];
export type BotOut = components['schemas']['BotOut'];
export type BotPageOut = components['schemas']['BotPageOut'];
export type BotRowOut = components['schemas']['BotRowOut'];
export type BotStatus = components['schemas']['BotStatus'];
export type ButtonIn = components['schemas']['ButtonIn'];
export type ChannelFormOut = components['schemas']['ChannelFormOut'];
export type ChannelKind = components['schemas']['ChannelKind'];
export type ChannelOut = components['schemas']['ChannelOut'];
export type ClientId = components['schemas']['ClientId'];
export type CodeOut = components['schemas']['CodeOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type CredentialIn = components['schemas']['CredentialIn'];
export type Direction = components['schemas']['Direction'];
export type FieldOut = components['schemas']['FieldOut'];
export type LastSendOut = components['schemas']['LastSendOut'];
export type LiveIn = components['schemas']['LiveIn'];
export type LiveOut = components['schemas']['LiveOut'];
export type MatchFilter = components['schemas']['MatchFilter'];
export type MatchOut = components['schemas']['MatchOut'];
export type MatchPageOut = components['schemas']['MatchPageOut'];
export type MatchState = components['schemas']['MatchState'];
export type MeOut = components['schemas']['MeOut'];
export type MessageIdsIn = components['schemas']['MessageIdsIn'];
export type MessageIn = components['schemas']['MessageIn'];
export type MessageStatusOut = components['schemas']['MessageStatusOut'];
export type MessagesIn = components['schemas']['MessagesIn'];
export type NamedOut = components['schemas']['NamedOut'];
export type NoticeIdsIn = components['schemas']['NoticeIdsIn'];
export type NoticeIn = components['schemas']['NoticeIn'];
export type NoticeStatusOut = components['schemas']['NoticeStatusOut'];
export type NoticesIn = components['schemas']['NoticesIn'];
export type OptionOut = components['schemas']['OptionOut'];
export type OptionsOut = components['schemas']['OptionsOut'];
export type PeopleIn = components['schemas']['PeopleIn'];
export type PersonLineOut = components['schemas']['PersonLineOut'];
export type PersonStatusOut = components['schemas']['PersonStatusOut'];
export type RecordDetailOut = components['schemas']['RecordDetailOut'];
export type RecordOut = components['schemas']['RecordOut'];
export type RecordPageOut = components['schemas']['RecordPageOut'];
export type RecordStatus = components['schemas']['RecordStatus'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type SelectableOut = components['schemas']['SelectableOut'];
export type SendStatus = components['schemas']['SendStatus'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type StatusOut = components['schemas']['StatusOut'];
export type StepOut = components['schemas']['StepOut'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type TestOut = components['schemas']['TestOut'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
