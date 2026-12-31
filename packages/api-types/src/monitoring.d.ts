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
    "/internal/alerts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 有变化了：不看带来的内容，回头向 Alertmanager 问一遍现在有哪些。 */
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
    "/v1/views": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 不分页：视图随版本发布，一共十几张。没有权限的也列，平台视图只列给平台配置角色。 */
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
                        "application/json": components["schemas"]["ViewsOut"];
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
    "/v1/views/{name}": {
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
                        "application/json": components["schemas"]["ViewOut"];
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
    "/v1/views/{name}/rows": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 预览数据，只看得到本企业的行；company 只有平台视图能写。 */
        get: {
            parameters: {
                query?: {
                    day?: string | null;
                    company?: string;
                };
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
                        "application/json": components["schemas"]["ViewRowsOut"];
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
    "/v1/views/{name}/companies": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 平台视图里最近两周有数的企业，最多 200 家。 */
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
                        "application/json": components["schemas"]["CompaniesOut"];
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
    "/v1/metrics": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 按名称、说明搜监控指标，最多 50 个。只有平台配置角色能用。 */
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
    "/v1/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 我是谁、能做什么；没有角色也能调。 */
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
    "/v1/rules": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 用到的视图有一张没有权限，这条规则就不列；监控指标的规则只列给平台告警配置。 */
        get: {
            parameters: {
                query?: {
                    search?: string;
                    engine?: components["schemas"]["Engine"] | null;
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
        /** @description publish=true 时直接发布：SQL 的马上用现有的数算一遍，PromQL 的写给 Prometheus。 */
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
    "/v1/rules/run": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 运行一次，最多回 200 行。SQL 只看得到本企业的行，PromQL 只给平台告警配置。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RuleRunIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RuleRunOut"];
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
    "/v1/rules/judge": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 按写好的条件看这份结果：哪几行达到，发布以后会通知谁、消息长什么样。不查数据。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RuleJudgeIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RuleJudgeOut"];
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
        /** @description 没有这条规则、是别家的、用到的视图没有权限，都回答不存在。 */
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
        /** @description 未恢复的告警一起关闭；告警记录留着。内置规则不能删。 */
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
    "/v1/rules/{rule_uuid}/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 内置规则恢复成当前版本的默认设置，马上生效。 */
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
                    "application/json": components["schemas"]["RuleRevisionIn"];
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
                        "application/json": components["schemas"]["AlertOut"];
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
        /** @description 这个对象的走势。那一版规则已经删了的没有，data 是 null。 */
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
                    "application/json": components["schemas"]["ChannelIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChannelSavedOut"];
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
        /** @description 规则里能选的通知对象，只有名字。 */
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
        /** @description 类型建好以后不能改。邮件只有平台告警配置能建。 */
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
                    "application/json": components["schemas"]["ChannelIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChannelSavedOut"];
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
        /** @description 按关键词找我能看的规则，并列出通知渠道；几个词要同时出现。 */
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
    "/v1/outlines/views": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 能用哪些数据视图、数据截至什么时候；写了 view 就只回那一张，带上它的字段。 */
        get: {
            parameters: {
                query?: {
                    view?: string;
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
                        "application/json": components["schemas"]["ViewsFoundOut"];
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
        /** @description 不保存，用现有的数算一遍：查出来是什么，照这些条件会触发哪几个。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TrialGiven"];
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
        /** @description 先试运行，查得出来才存成草稿，不通知任何人。同样的草稿刚才已经建好了，返回那一条。 */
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
        /** @description 发布草稿。只发布 rev 那一版；不能发布时写明原因。 */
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
        /** @description views 是用到的数据视图的名称，监控指标的告警是空的。 */
        AlertOut: {
            /** Format: uuid */
            alert_uuid: string;
            /** Format: uuid */
            rule_uuid: string;
            name: string;
            engine: components["schemas"]["Engine"];
            object: string;
            level: components["schemas"]["Level"];
            value: string;
            condition: string;
            state: components["schemas"]["AlertState"];
            started_at: string;
            ended_at: string | null;
            end_reason: components["schemas"]["EndReason"] | null;
            data_until: string | null;
            service: string | null;
            silence: components["schemas"]["SilenceOut"] | null;
            views: string[];
            silences: components["schemas"]["SilenceChoiceOut"][];
        };
        /**
         * @description value 是现在的数，恢复了的是最后一次触发时的数；object 是空的表示规则没有分对象。
         *
         *     service 是出问题的服务，能去日志里查；不是服务的告警是 null。
         */
        AlertRow: {
            /** Format: uuid */
            alert_uuid: string;
            /** Format: uuid */
            rule_uuid: string;
            name: string;
            engine: components["schemas"]["Engine"];
            object: string;
            level: components["schemas"]["Level"];
            value: string;
            condition: string;
            state: components["schemas"]["AlertState"];
            started_at: string;
            ended_at: string | null;
            end_reason: components["schemas"]["EndReason"] | null;
            data_until: string | null;
            service: string | null;
            silence: components["schemas"]["SilenceOut"] | null;
        };
        AlertSilenceIn: {
            /** Format: date */
            until: string;
            reason?: string;
        };
        /** @enum {string} */
        AlertState: "firing" | "silenced" | "ended";
        AlertTrendOut: {
            data: components["schemas"]["TrendOut"] | null;
        };
        /** @description late 是有视图到点了还没更新时，数据截至什么时候。 */
        AlertsOut: {
            data: components["schemas"]["AlertRow"][];
            total: number;
            late: string | null;
        };
        Cell: string | number | null;
        ChannelChoiceOut: {
            /** Format: uuid */
            channel_uuid: string;
            name: string;
            kind: components["schemas"]["ChannelKind"];
            fixed: boolean;
            usable: boolean;
        };
        ChannelChoicesOut: {
            data: components["schemas"]["ChannelChoiceOut"][];
        };
        /** @description kind 是 bot 群机器人、person 发给个人、mail 邮件；only_me 是只发给用户本人。 */
        ChannelFoundOut: {
            name: string;
            kind: components["schemas"]["ChannelKind"];
            usable: boolean;
            only_me: boolean;
        };
        ChannelIn: {
            name: string;
            kind: components["schemas"]["ChannelKind"];
            bot_uuid?: string | null;
            people?: string[];
            addresses?: string[];
            locale?: string | null;
        };
        /** @enum {string} */
        ChannelKind: "bot" | "mail" | "person";
        /**
         * @description rules 是有几条规则在用。fixed 是部署时配好的平台运维群，不能改、不能删。
         *
         *     bot 是 null 时没有问到消息服务，不表示机器人没了；usable 为 false 才是真的发不出去。
         */
        ChannelOut: {
            /** Format: uuid */
            channel_uuid: string;
            name: string;
            kind: components["schemas"]["ChannelKind"];
            fixed: boolean;
            usable: boolean;
            bot: components["schemas"]["UsedBotOut"] | null;
            people: components["schemas"]["MemberOut"][];
            addresses: string[];
            locale: string;
            rules: number;
            last_sent_at: string | null;
            error: string | null;
        };
        ChannelSavedOut: {
            /** Format: uuid */
            channel_uuid: string;
        };
        ChannelTestOut: {
            error: string | null;
        };
        ChannelsOut: {
            data: components["schemas"]["ChannelOut"][];
            total: number;
        };
        /** @description 查询结果的一列。title、unit 是在规则里改的，null 就用 titles、units（视图里写的）。 */
        Column: {
            name: string;
            kind: components["schemas"]["ColumnKind"];
            title: components["schemas"]["Name"] | null;
            unit: components["schemas"]["Unit"] | null;
            titles: {
                [key: string]: string;
            };
            units: {
                [key: string]: string;
            };
        };
        ColumnFoundOut: {
            name: string;
            type: string;
            title: string;
            unit: string;
        };
        /** @description 给结果里的一列起个好认的名称、写上单位；没写的用视图里的。 */
        ColumnIn: {
            name: string;
            title?: string | null;
            unit?: string | null;
        };
        /** @description 查询结果的一列。title、unit 是在规则里改的，null 就用 titles、units（视图里写的）。 */
        ColumnInput: {
            name: string;
            kind?: components["schemas"]["ColumnKind"];
            title?: components["schemas"]["Name"] | null;
            unit?: components["schemas"]["Unit"] | null;
            titles?: {
                [key: string]: string;
            };
            units?: {
                [key: string]: string;
            };
        };
        /** @enum {string} */
        ColumnKind: "text" | "number";
        /** @description kind 是 number 的能比大小，text 的只能判断等不等，也是认出对象的那几列。 */
        ColumnOut: {
            name: string;
            /** @enum {string} */
            kind: "text" | "number";
            title: string;
            unit: string;
        };
        /** @enum {string} */
        ColumnType: "text" | "number" | "date" | "time";
        CompaniesOut: {
            data: components["schemas"]["CompanyOut"][];
        };
        CompanyOut: {
            tenant_uuid: string;
            name: string;
        };
        /** @description 一个触发条件：用结果里的列写一个判断，选一个级别，写明通知谁。 */
        Condition: {
            when: string;
            level: components["schemas"]["Level"];
            channels: string[];
            hold_minutes: components["schemas"]["Hold"];
        };
        /** @description channels 不写就沿用原来的：先找判断一样的那个条件，再找同一个级别的，再找同一个位置的。 */
        ConditionEditIn: {
            when: components["schemas"]["When"];
            level?: components["schemas"]["Level"];
            channels?: components["schemas"]["Said"][] | null;
            hold_minutes?: number;
        };
        /** @description 一个触发条件：用结果里的列写判断，选级别，写通知谁。 */
        ConditionIn: {
            when: components["schemas"]["When"];
            level?: components["schemas"]["Level"];
            channels?: components["schemas"]["Said"][];
            hold_minutes?: number;
        };
        /** @description 一个触发条件：用结果里的列写一个判断，选一个级别，写明通知谁。 */
        ConditionInput: {
            when?: string;
            level?: components["schemas"]["Level"];
            channels?: string[];
            hold_minutes?: components["schemas"]["Hold"];
        };
        ConditionOut: {
            level: components["schemas"]["Level"];
            text: string;
        };
        /** @description unreachable 是机器人停用了、收不到通知的渠道。 */
        ConditionSaidOut: {
            when: string;
            text: string;
            level: components["schemas"]["Level"];
            hold_minutes: number;
            channels: string[];
            unreachable?: string[];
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
        /** @enum {string} */
        EndReason: "back" | "changed" | "stopped";
        /** @enum {string} */
        Engine: "sql" | "promql";
        /** @enum {string} */
        Every: "day" | "minutes";
        FoundMemberOut: {
            uid: string;
            name: string;
            account: string;
        };
        /** @description 查找的结果。more 为 true 是规则没列全，换更具体的关键词再找。 */
        FoundOut: {
            can_use_metrics: boolean;
            rules: components["schemas"]["RuleFoundOut"][];
            channels: components["schemas"]["ChannelFoundOut"][];
            more?: boolean;
            alerts_link: string | null;
            channels_link: string | null;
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
        Hold: number;
        HookIn: {
            alerts: {
                [key: string]: unknown;
            }[];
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
        /** @enum {string} */
        LevelName: "NONE" | "READ" | "WRITE" | "OWNER";
        /** @description configures 为 false 是没有角色，只显示「没有访问权限」。views 是有没有接分析库。 */
        MeOut: {
            name: string;
            configures: boolean;
            platform: boolean;
            views: boolean;
            max_rules: number;
            max_conditions: number;
            max_rows: number;
            max_channels: number;
            notify_hours: string;
        };
        MemberOut: {
            uid: string;
            name: string;
        };
        MembersOut: {
            data: components["schemas"]["FoundMemberOut"][];
        };
        MetricOut: {
            name: string;
            type: string;
            help: string;
        };
        MetricsOut: {
            data: components["schemas"]["MetricOut"][];
            total: number;
        };
        Name: string;
        /** @enum {string} */
        NotPublished: "draft_changed" | "has_problems" | "cannot_try" | "switched_off";
        /** @enum {string} */
        NotSaved: "draft_changed" | "name_taken";
        /** @enum {string} */
        NotSwitched: "never_published" | "has_problems";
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
        ProblemOut: {
            field: string;
            message: string;
        };
        Query: string;
        /** @enum {string} */
        Remind: "daily" | "never";
        RingingOut: {
            object: string;
            level: components["schemas"]["Level"];
            value: string;
            since: string;
            silenced: boolean;
        };
        RisingOut: {
            object: string;
            value: string;
            level: components["schemas"]["Level"];
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        /** @description 没有保存时 reason 写原因，内容是最新的草稿。changed 是这次改了什么。 */
        RuleChangedOut: {
            name: string;
            source: components["schemas"]["Engine"];
            builtin: boolean;
            state: components["schemas"]["RuleState"];
            rev: number;
            version_no: number;
            query: string;
            columns: components["schemas"]["ColumnOut"][];
            conditions: components["schemas"]["ConditionSaidOut"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
            problems: components["schemas"]["ProblemOut"][];
            ringing: components["schemas"]["RingingOut"][];
            ringing_count: number;
            rang_in_30_days: number;
            trial: components["schemas"]["TrialOut"];
            updated_by: string;
            link: string | null;
            trouble?: string;
            unpublished?: string;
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
            source: components["schemas"]["Engine"];
            builtin: boolean;
            state: components["schemas"]["RuleState"];
            rev: number;
            version_no: number;
            query: string;
            columns: components["schemas"]["ColumnOut"][];
            conditions: components["schemas"]["ConditionSaidOut"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
            problems: components["schemas"]["ProblemOut"][];
            ringing: components["schemas"]["RingingOut"][];
            ringing_count: number;
            rang_in_30_days: number;
            trial: components["schemas"]["TrialOut"];
            updated_by: string;
            link: string | null;
            trouble?: string;
            unpublished?: string;
            saved: boolean;
            already: boolean;
            reason?: components["schemas"]["NotSaved"];
        };
        /** @description 一条规则的全部内容：查什么、多少算超、通知谁。 */
        RuleDef: {
            name: components["schemas"]["Name"];
            query: string;
            columns: components["schemas"]["Column"][];
            conditions: components["schemas"]["Condition"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
        };
        /** @description 一条规则的全部内容：查什么、多少算超、通知谁。 */
        RuleDefInput: {
            name?: components["schemas"]["Name"];
            query?: string;
            columns?: components["schemas"]["ColumnInput"][];
            conditions: components["schemas"]["ConditionInput"][];
            remind?: components["schemas"]["Remind"];
            window?: components["schemas"]["Window"];
            tell_recovery?: boolean;
        };
        RuleEditIn: {
            name?: components["schemas"]["RuleName"] | null;
            query?: components["schemas"]["Query"] | null;
            columns?: components["schemas"]["ColumnIn"][];
            conditions?: components["schemas"]["ConditionEditIn"][] | null;
            remind?: components["schemas"]["Remind"] | null;
            window?: components["schemas"]["Window"] | null;
            tell_recovery?: boolean | null;
            rule: string;
            rev: number;
        };
        /** @description 一条规则。unreachable 为 true 表示选的渠道都用不了，告警了也没有人收到。 */
        RuleFoundOut: {
            name: string;
            source: components["schemas"]["Engine"];
            builtin: boolean;
            state: components["schemas"]["RuleState"];
            unpublished_changes: boolean;
            query: string;
            conditions: string[];
            channels: string[];
            unreachable: boolean;
            ringing: number;
            link: string | null;
        };
        RuleIn: {
            engine: components["schemas"]["Engine"];
            definition: components["schemas"]["RuleDefInput"];
            publish?: boolean;
        };
        /** @description columns、rows、data_until 是刚才运行的结果，原样带回来，不再查一遍。 */
        RuleJudgeIn: {
            engine: components["schemas"]["Engine"];
            definition: components["schemas"]["RuleDefInput"];
            columns: components["schemas"]["ColumnInput"][];
            rows: {
                [key: string]: components["schemas"]["Cell"];
            }[];
            more?: boolean;
            data_until?: string | null;
            rule_uuid?: string | null;
        };
        /** @description levels 和 rows 一一对应，null 是没有达到任何条件；conditions 是每个条件读出来是什么。 */
        RuleJudgeOut: {
            problems: components["schemas"]["RuleProblemOut"][];
            conditions: string[];
            levels: (components["schemas"]["Level"] | null)[];
            rising: components["schemas"]["RuleRisingOut"];
            note: components["schemas"]["RuleNoteOut"] | null;
        };
        RuleName: string;
        RuleNew: {
            name: components["schemas"]["RuleName"];
            source?: components["schemas"]["Engine"];
            query: components["schemas"]["Query"];
            columns?: components["schemas"]["ColumnIn"][];
            conditions: components["schemas"]["ConditionIn"][];
            remind?: components["schemas"]["Remind"];
            window?: components["schemas"]["Window"] | null;
            tell_recovery?: boolean;
        };
        /** @description 第一条通知的样子。现在没有达到条件的，写一个对象当例子。 */
        RuleNoteOut: {
            title: string;
            body: string;
            channels: string[];
        };
        /** @description definition 是接着改的那一份：有草稿就是草稿，没有就是正在用的。 */
        RuleOut: {
            /** Format: uuid */
            rule_uuid: string;
            name: string;
            engine: components["schemas"]["Engine"];
            builtin: boolean;
            customized: boolean;
            default_changed: boolean;
            state: components["schemas"]["RuleState"];
            dirty: boolean;
            revision: number;
            live_version: number | null;
            definition: components["schemas"]["RuleDef"];
            release: string | null;
            trouble: string | null;
            updated_by: string;
            updated_at: string;
        };
        /** @description 规则接着改的那一份。rev 改和发布时要带上；unpublished 是草稿和正在用的差在哪。 */
        RuleOutlineOut: {
            name: string;
            source: components["schemas"]["Engine"];
            builtin: boolean;
            state: components["schemas"]["RuleState"];
            rev: number;
            version_no: number;
            query: string;
            columns: components["schemas"]["ColumnOut"][];
            conditions: components["schemas"]["ConditionSaidOut"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
            problems: components["schemas"]["ProblemOut"][];
            ringing: components["schemas"]["RingingOut"][];
            ringing_count: number;
            rang_in_30_days: number;
            trial: components["schemas"]["TrialOut"];
            updated_by: string;
            link: string | null;
            trouble?: string;
            unpublished?: string;
        };
        RuleProblemOut: {
            field: string;
            message: string;
        };
        /** @description already 表示没有新的草稿，正在用的就是这一份。 */
        RulePublishedOut: {
            name: string;
            source: components["schemas"]["Engine"];
            builtin: boolean;
            state: components["schemas"]["RuleState"];
            rev: number;
            version_no: number;
            query: string;
            columns: components["schemas"]["ColumnOut"][];
            conditions: components["schemas"]["ConditionSaidOut"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
            problems: components["schemas"]["ProblemOut"][];
            ringing: components["schemas"]["RingingOut"][];
            ringing_count: number;
            rang_in_30_days: number;
            trial: components["schemas"]["TrialOut"];
            updated_by: string;
            link: string | null;
            trouble?: string;
            unpublished?: string;
            published: boolean;
            already?: boolean;
            reason?: components["schemas"]["NotPublished"];
        };
        RuleReleaseIn: {
            rule: string;
            rev: number;
        };
        RuleRevisionIn: {
            revision: number;
        };
        /** @description 发布以后马上会触发的，已经在触发的不算。 */
        RuleRisingOut: {
            count: number;
            data: components["schemas"]["RisingOut"][];
            channels: string[];
        };
        RuleRollbackIn: {
            revision: number;
            version: number;
        };
        /**
         * @description views 是用到的数据视图的名称，监控指标的规则是空的。unreachable 是没有一个渠道收得到。
         *
         *     trouble 是在用的那一版这次没有算成的原因。
         */
        RuleRow: {
            /** Format: uuid */
            rule_uuid: string;
            name: string;
            engine: components["schemas"]["Engine"];
            builtin: boolean;
            customized: boolean;
            default_changed: boolean;
            state: components["schemas"]["RuleState"];
            dirty: boolean;
            views: string[];
            conditions: components["schemas"]["ConditionOut"][];
            channels: string[];
            unreachable: boolean;
            firing: number;
            trouble: string | null;
            updated_by: string;
            updated_at: string;
        };
        RuleRunIn: {
            engine: components["schemas"]["Engine"];
            query: string;
        };
        /**
         * @description executed 是实际执行的语句，没有用到企业视图时是 null。
         *
         *     unpriced 是有调用、费用却是 0 的模型，还没有设单价。
         */
        RuleRunOut: {
            columns: components["schemas"]["Column"][];
            rows: {
                [key: string]: components["schemas"]["Cell"];
            }[];
            more: boolean;
            ms: number;
            data_until: string | null;
            executed: string | null;
            unpriced: string[];
        };
        RuleSaveIn: {
            engine: components["schemas"]["Engine"];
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
            source: components["schemas"]["Engine"];
            builtin: boolean;
            state: components["schemas"]["RuleState"];
            rev: number;
            version_no: number;
            query: string;
            columns: components["schemas"]["ColumnOut"][];
            conditions: components["schemas"]["ConditionSaidOut"][];
            remind: components["schemas"]["Remind"];
            window: components["schemas"]["Window"];
            tell_recovery: boolean;
            problems: components["schemas"]["ProblemOut"][];
            ringing: components["schemas"]["RingingOut"][];
            ringing_count: number;
            rang_in_30_days: number;
            trial: components["schemas"]["TrialOut"];
            updated_by: string;
            link: string | null;
            trouble?: string;
            unpublished?: string;
            switched: boolean;
            reason?: components["schemas"]["NotSwitched"];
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
        /** @description used 是已经建了几条，内置规则不算。 */
        RulesOut: {
            data: components["schemas"]["RuleRow"][];
            total: number;
            used: number;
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
        /** @description days 是几天后，null 是到这个月月底。 */
        SilenceChoiceOut: {
            until: string;
            days: number | null;
        };
        SilenceOut: {
            until: string;
            by: string;
            reason: string;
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
        TrendLineOut: {
            level: components["schemas"]["Level"];
            value: number;
        };
        /** @description SQL 的从触发时开始记，监控指标的是最近 48 小时。 */
        TrendOut: {
            title: string;
            unit: string;
            points: components["schemas"]["TrendPointOut"][];
            thresholds: components["schemas"]["TrendLineOut"][];
        };
        TrendPointOut: {
            at: string;
            value: number;
        };
        TrialGiven: {
            source?: components["schemas"]["Engine"];
            query: components["schemas"]["Query"];
            conditions?: components["schemas"]["ConditionIn"][];
        };
        /**
         * @description 用现有的数算一遍。tried 为 false 是没有算成，不等于没有超。
         *
         *     rows 是结果的前几行，count 是一共几行。unpriced 是有调用但没有设单价的模型，它们的费用按 0 算。
         */
        TrialOut: {
            tried: boolean;
            why_not?: string;
            count?: number;
            columns?: components["schemas"]["ColumnOut"][];
            rows?: {
                [key: string]: components["schemas"]["Cell"];
            }[];
            data_until?: string | null;
            would_ring?: components["schemas"]["WouldRingOut"];
            problems?: components["schemas"]["ProblemOut"][];
            unpriced?: string[];
        };
        Unit: string;
        UsedBotOut: {
            /** Format: uuid */
            uuid: string;
            status: string;
            name: string | null;
            channel_name: string | null;
            reason: string | null;
        };
        ViewColumnOut: {
            name: string;
            type: components["schemas"]["ColumnType"];
            title: string;
            unit: string;
        };
        /**
         * @description readable 为 false 是没有数据权限，不能用在规则里，owners 是找谁授权。
         *
         *     late 为 true 是到点了数据还没更新；columns 只有按名称看一张视图时才有。
         */
        ViewFoundOut: {
            name: string;
            title: string;
            about: string;
            kind: components["schemas"]["ViewKind"];
            readable: boolean;
            owners: string[];
            data_until: string | null;
            late: boolean;
            date_column: string;
            columns?: components["schemas"]["ColumnFoundOut"][];
        };
        /** @enum {string} */
        ViewKind: "tenant" | "platform";
        /**
         * @description readable 为 false 是没有数据权限：看得到名称和字段，不能预览、不能用；owners 是找谁授权。
         *
         *     level 是 OWNER 的能给别人授权。
         */
        ViewOut: {
            name: string;
            title: string;
            about: string;
            kind: components["schemas"]["ViewKind"];
            every: components["schemas"]["Every"];
            date_column: string;
            readable: boolean;
            level: components["schemas"]["LevelName"];
            owners: string[];
            data_until: string | null;
            late: boolean;
            columns: components["schemas"]["ViewColumnOut"][];
        };
        /** @description 最多 100 行，more 是还有没列出来的。 */
        ViewRowsOut: {
            columns: string[];
            data: components["schemas"]["Cell"][][];
            more: boolean;
            ms: number;
        };
        ViewsFoundOut: {
            views: components["schemas"]["ViewFoundOut"][];
            notify_hours: string;
            rules: number;
            max_rules: number;
            max_objects: number;
        };
        ViewsOut: {
            data: components["schemas"]["ViewOut"][];
            total: number;
        };
        When: string;
        /** @enum {string} */
        Window: "daytime" | "anytime";
        WouldRingOne: {
            object: string;
            level: components["schemas"]["Level"];
            value: string;
        };
        /** @description 照这样发布马上会触发的，已经在触发的不算。tell_at 是要等到什么时候才发，没有就是马上发。 */
        WouldRingOut: {
            count: number;
            objects: components["schemas"]["WouldRingOne"][];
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
export type AlertOut = components['schemas']['AlertOut'];
export type AlertRow = components['schemas']['AlertRow'];
export type AlertSilenceIn = components['schemas']['AlertSilenceIn'];
export type AlertState = components['schemas']['AlertState'];
export type AlertTrendOut = components['schemas']['AlertTrendOut'];
export type AlertsOut = components['schemas']['AlertsOut'];
export type Cell = components['schemas']['Cell'];
export type ChannelChoiceOut = components['schemas']['ChannelChoiceOut'];
export type ChannelChoicesOut = components['schemas']['ChannelChoicesOut'];
export type ChannelFoundOut = components['schemas']['ChannelFoundOut'];
export type ChannelIn = components['schemas']['ChannelIn'];
export type ChannelKind = components['schemas']['ChannelKind'];
export type ChannelOut = components['schemas']['ChannelOut'];
export type ChannelSavedOut = components['schemas']['ChannelSavedOut'];
export type ChannelTestOut = components['schemas']['ChannelTestOut'];
export type ChannelsOut = components['schemas']['ChannelsOut'];
export type Column = components['schemas']['Column'];
export type ColumnFoundOut = components['schemas']['ColumnFoundOut'];
export type ColumnIn = components['schemas']['ColumnIn'];
export type ColumnInput = components['schemas']['ColumnInput'];
export type ColumnKind = components['schemas']['ColumnKind'];
export type ColumnOut = components['schemas']['ColumnOut'];
export type ColumnType = components['schemas']['ColumnType'];
export type CompaniesOut = components['schemas']['CompaniesOut'];
export type CompanyOut = components['schemas']['CompanyOut'];
export type Condition = components['schemas']['Condition'];
export type ConditionEditIn = components['schemas']['ConditionEditIn'];
export type ConditionIn = components['schemas']['ConditionIn'];
export type ConditionInput = components['schemas']['ConditionInput'];
export type ConditionOut = components['schemas']['ConditionOut'];
export type ConditionSaidOut = components['schemas']['ConditionSaidOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type EndReason = components['schemas']['EndReason'];
export type Engine = components['schemas']['Engine'];
export type Every = components['schemas']['Every'];
export type FoundMemberOut = components['schemas']['FoundMemberOut'];
export type FoundOut = components['schemas']['FoundOut'];
export type GroupBotOut = components['schemas']['GroupBotOut'];
export type GroupBotsOut = components['schemas']['GroupBotsOut'];
export type Hold = components['schemas']['Hold'];
export type HookIn = components['schemas']['HookIn'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type JobsOut = components['schemas']['JobsOut'];
export type Level = components['schemas']['Level'];
export type LevelName = components['schemas']['LevelName'];
export type MeOut = components['schemas']['MeOut'];
export type MemberOut = components['schemas']['MemberOut'];
export type MembersOut = components['schemas']['MembersOut'];
export type MetricOut = components['schemas']['MetricOut'];
export type MetricsOut = components['schemas']['MetricsOut'];
export type Name = components['schemas']['Name'];
export type NotPublished = components['schemas']['NotPublished'];
export type NotSaved = components['schemas']['NotSaved'];
export type NotSwitched = components['schemas']['NotSwitched'];
export type NoticeKind = components['schemas']['NoticeKind'];
export type NoticeOut = components['schemas']['NoticeOut'];
export type NoticeState = components['schemas']['NoticeState'];
export type NoticesOut = components['schemas']['NoticesOut'];
export type ProblemOut = components['schemas']['ProblemOut'];
export type Query = components['schemas']['Query'];
export type Remind = components['schemas']['Remind'];
export type RingingOut = components['schemas']['RingingOut'];
export type RisingOut = components['schemas']['RisingOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RuleChangedOut = components['schemas']['RuleChangedOut'];
export type RuleCreatedOut = components['schemas']['RuleCreatedOut'];
export type RuleDef = components['schemas']['RuleDef'];
export type RuleDefInput = components['schemas']['RuleDefInput'];
export type RuleEditIn = components['schemas']['RuleEditIn'];
export type RuleFoundOut = components['schemas']['RuleFoundOut'];
export type RuleIn = components['schemas']['RuleIn'];
export type RuleJudgeIn = components['schemas']['RuleJudgeIn'];
export type RuleJudgeOut = components['schemas']['RuleJudgeOut'];
export type RuleName = components['schemas']['RuleName'];
export type RuleNew = components['schemas']['RuleNew'];
export type RuleNoteOut = components['schemas']['RuleNoteOut'];
export type RuleOut = components['schemas']['RuleOut'];
export type RuleOutlineOut = components['schemas']['RuleOutlineOut'];
export type RuleProblemOut = components['schemas']['RuleProblemOut'];
export type RulePublishedOut = components['schemas']['RulePublishedOut'];
export type RuleReleaseIn = components['schemas']['RuleReleaseIn'];
export type RuleRevisionIn = components['schemas']['RuleRevisionIn'];
export type RuleRisingOut = components['schemas']['RuleRisingOut'];
export type RuleRollbackIn = components['schemas']['RuleRollbackIn'];
export type RuleRow = components['schemas']['RuleRow'];
export type RuleRunIn = components['schemas']['RuleRunIn'];
export type RuleRunOut = components['schemas']['RuleRunOut'];
export type RuleSaveIn = components['schemas']['RuleSaveIn'];
export type RuleSavedOut = components['schemas']['RuleSavedOut'];
export type RuleState = components['schemas']['RuleState'];
export type RuleSwitchIn = components['schemas']['RuleSwitchIn'];
export type RuleSwitchedOut = components['schemas']['RuleSwitchedOut'];
export type RuleVersionOut = components['schemas']['RuleVersionOut'];
export type RuleVersionsOut = components['schemas']['RuleVersionsOut'];
export type RulesOut = components['schemas']['RulesOut'];
export type Said = components['schemas']['Said'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SilenceChoiceOut = components['schemas']['SilenceChoiceOut'];
export type SilenceOut = components['schemas']['SilenceOut'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type TrendLineOut = components['schemas']['TrendLineOut'];
export type TrendOut = components['schemas']['TrendOut'];
export type TrendPointOut = components['schemas']['TrendPointOut'];
export type TrialGiven = components['schemas']['TrialGiven'];
export type TrialOut = components['schemas']['TrialOut'];
export type Unit = components['schemas']['Unit'];
export type UsedBotOut = components['schemas']['UsedBotOut'];
export type ViewColumnOut = components['schemas']['ViewColumnOut'];
export type ViewFoundOut = components['schemas']['ViewFoundOut'];
export type ViewKind = components['schemas']['ViewKind'];
export type ViewOut = components['schemas']['ViewOut'];
export type ViewRowsOut = components['schemas']['ViewRowsOut'];
export type ViewsFoundOut = components['schemas']['ViewsFoundOut'];
export type ViewsOut = components['schemas']['ViewsOut'];
export type When = components['schemas']['When'];
export type Window = components['schemas']['Window'];
export type WouldRingOne = components['schemas']['WouldRingOne'];
export type WouldRingOut = components['schemas']['WouldRingOut'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
