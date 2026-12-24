// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write opscenter

export interface paths {
    "/api/me": {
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
    "/api/audit/categories": {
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
                        "application/json": components["schemas"]["CategoryOut"][];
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
    "/api/audit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    category?: components["schemas"]["Category"] | null;
                    module?: string | null;
                    tenant?: string | null;
                    operator?: string | null;
                    before?: string | null;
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
                        "application/json": components["schemas"]["AuditEntryOut"][];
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
    "/api/tenants": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 一页租户 → {data, total, counts}；counts 是各筛选的个数（全部租户的，不随搜索词变）。
         *
         *     ids 给了就只要这几个（各系统的页面上只有租户 id，按它取名字）。
         */
        get: {
            parameters: {
                query?: {
                    q?: string;
                    state?: "all" | "active" | "expiring" | "suspended" | "closed";
                    ids?: string[] | null;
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
                        "application/json": components["schemas"]["TenantPageOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description 开通租户。第一步（用户中心建租户和首个管理员）同步跑：临时密码只在这次响应里出现。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["OpenIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantOpenedOut"];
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
    "/api/tenants/in-progress": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 有进行中操作的租户（左侧列表）。 */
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
                        "application/json": components["schemas"]["BusyTenantOut"][];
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
    "/api/tenants/{tenant_id}": {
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
                    tenant_id: string;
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
                        "application/json": components["schemas"]["TenantWithHistoryOut"];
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
                    tenant_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TenantPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantInfo"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/tenants/{tenant_id}/suspend": {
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
                    tenant_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SuspendIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                202: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["OperationOut"];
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
    "/api/tenants/{tenant_id}/resume": {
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
                    tenant_id: string;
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
                        "application/json": components["schemas"]["OperationOut"];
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
    "/api/tenants/{tenant_id}/close": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 关闭并删除这个租户的全部数据。只能关已停用的，要输入企业代码确认。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CloseIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                202: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["OperationOut"];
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
    "/api/tenants/{tenant_id}/admin-password": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 首个管理员还没登录过时补发临时密码（旧的作废）。只在这次响应里出现。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_id: string;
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
                        "application/json": components["schemas"]["TenantAdminPassword"];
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
    "/api/operations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 进行中的租户操作（首页看哪些卡住了）。 */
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
                        "application/json": components["schemas"]["OperationOut"][];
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
    "/api/operations/{operation_id}/retry": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 失败的步骤立即重做（不等退避）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    operation_id: string;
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
                        "application/json": components["schemas"]["OperationOut"];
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
    "/api/setup/items": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 各系统的初始化项（开通页、注册设置页、新租户初始化页、补做初始化）。按开通的先后排好。 */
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
                        "application/json": components["schemas"]["SetupItemsOut"];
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
    "/api/tenants/{tenant_id}/setup": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 对已有企业补做初始化：只做这个企业还没做过的项。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SetupIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                202: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["OperationOut"];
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
    "/api/systems": {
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
                        "application/json": components["schemas"]["DeployedSystemOut"][];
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
    "/api/systems/{system}/backfill": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 新登记的系统：对现有每个租户发起一个「这个系统创建」的操作（创建能重做，补多了也没事）。
         *     → {started, skipped}：skipped 是还有进行中操作、这次没补的企业代码，之后再补一次。
         */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    system: string;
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
                        "application/json": components["schemas"]["BackfillOut"];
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
    "/api/systems/{system}/proxy/{path}": {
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
                    system: string;
                    path: string;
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
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    system: string;
                    path: string;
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
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    system: string;
                    path: string;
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
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    system: string;
                    path: string;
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
        options?: never;
        head?: never;
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    system: string;
                    path: string;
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
        trace?: never;
    };
    "/api/signup/settings": {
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
                        "application/json": components["schemas"]["SignupSettingsOut"];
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
                    "application/json": components["schemas"]["SettingsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SignupSettingsOut"];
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
    "/api/signup/records": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    ip?: string | null;
                    before?: string | null;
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
                        "application/json": components["schemas"]["SignupRecordOut"][];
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
    "/api/v1/signup/status": {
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
                        "application/json": components["schemas"]["SignupStatusOut"];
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
    "/api/v1/signup/codes/{code}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description → {code, available, reason}：只回答能不能用、为什么不能用。 */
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
                        "application/json": components["schemas"]["CodeCheckOut"];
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
    "/api/v1/signup": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description → {status, tenant_code, tenant_name, account, receipt}。status = READY / DONE 时用刚填的
         *     账号密码登录即可；OPENING 时凭回执隔几秒查一次结果。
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
                    "application/json": components["schemas"]["SignupIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SignedUpOut"];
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
    "/api/v1/signup/result": {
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
                    "application/json": components["schemas"]["ResultIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SignupResultOut"];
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
        AdminIn: {
            account: string;
            name: string;
            email: string;
        };
        AdminInfo: {
            id: string;
            account: string;
            name: string;
        };
        AuditEntryOut: {
            /** Format: uuid */
            id: string;
            /** Format: date-time */
            at: string;
            operator_id: string | null;
            operator: string | null;
            action: string;
            action_label: string;
            module: string | null;
            target: string | null;
            tenant_id: string | null;
            detail: {
                [key: string]: unknown;
            } | null;
            outcome: components["schemas"]["Outcome"];
            settles_later: boolean;
            finished_at: string | null;
        };
        BackfillOut: {
            started: number;
            skipped: string[];
        };
        BusyTenantOut: {
            id: string;
            code: string;
            name: string;
            status: components["schemas"]["TenantStatus"];
            usable: boolean;
            max_users: number | null;
            expires_at: string | null;
            is_system: boolean;
            created_at: string;
            version: number;
            admin_id: string | null;
            users?: number;
            operation: components["schemas"]["OperationBrief"];
        };
        /** @enum {string} */
        Capability: "user_center" | "lifecycle" | "capacity" | "settings" | "jobs" | "runtime_env" | "skill_market" | "model_market" | "memory_scopes" | "data_pipeline" | "alerting" | "log_query";
        /**
         * @description 审计页按它筛。label 是显示的名字。
         * @enum {string}
         */
        Category: "tenant" | "signup" | "system" | "account";
        CategoryOut: {
            code: components["schemas"]["Category"];
            label: string;
        };
        CloseIn: {
            confirm_code: string;
        };
        CodeCheckOut: {
            code: string;
            available: boolean;
            reason: string | null;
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
        DeployedSystemOut: {
            code: string;
            name: string;
            capabilities: components["schemas"]["Capability"][];
            module: string;
            after: string[];
            key_configured: boolean;
        };
        /**
         * @description 谁发起的操作。
         * @enum {string}
         */
        Initiator: "OPERATOR" | "SIGNUP";
        /** @enum {string} */
        LevelName: "NONE" | "READ" | "WRITE" | "OWNER";
        MeModule: {
            code: string;
            name: string;
            system: string | null;
            level: components["schemas"]["LevelName"];
        };
        MeOut: {
            user: components["schemas"]["MeUser"];
            modules: components["schemas"]["MeModule"][];
            can_audit: boolean;
        };
        MeUser: {
            id: string;
            name: string;
            tenant_id: string;
        };
        OpenIn: {
            code: string;
            name: string;
            admin: components["schemas"]["AdminIn"];
            max_users?: number | null;
            expires_at?: string | null;
            apps?: string[];
            params?: {
                [key: string]: {
                    [key: string]: unknown;
                };
            };
            quotas?: {
                [key: string]: {
                    [key: string]: number | null;
                };
            };
            setup?: {
                [key: string]: {
                    [key: string]: boolean;
                };
            };
        };
        /** @description 进行中的操作；stuck：有一步失败了、等着重试。 */
        OperationBrief: {
            id: string;
            kind: components["schemas"]["OperationKind"];
            stuck: boolean;
        };
        /** @enum {string} */
        OperationKind: "OPEN" | "SUSPEND" | "RESUME" | "CLOSE" | "BACKFILL" | "SETUP";
        OperationOut: {
            id: string;
            tenant_id: string;
            tenant_code: string;
            kind: components["schemas"]["OperationKind"];
            status: components["schemas"]["OperationStatus"];
            initiator: components["schemas"]["Initiator"];
            reason: string | null;
            requested_by: string | null;
            created_at: string;
            finished_at: string | null;
            stuck: boolean;
            steps: components["schemas"]["StepOut"][];
        };
        /** @enum {string} */
        OperationStatus: "RUNNING" | "DONE" | "VOID";
        /** @enum {string} */
        Outcome: "OK" | "FAILED" | "RUNNING";
        ResultIn: {
            receipt: string;
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        SetIn: {
            value?: unknown | null;
            expected_version: number;
            note?: string;
        };
        SettingsIn: {
            enabled?: boolean | null;
            plan?: {
                [key: string]: unknown;
            } | null;
            limits?: {
                [key: string]: unknown;
            } | null;
            reserved_codes?: string[] | null;
            terms_url?: string | null;
            version: number;
        };
        SetupIn: {
            setup: {
                [key: string]: {
                    [key: string]: boolean;
                };
            };
        };
        SetupItemOut: {
            system: string;
            system_name: string;
            code: string;
            name: string;
            description: string;
            default_on: boolean;
        };
        SetupItemsOut: {
            items: components["schemas"]["SetupItemOut"][];
            unavailable: string[];
        };
        SignedUpOut: {
            status: components["schemas"]["SignupStatus"];
            tenant_code: string;
            tenant_name: string;
            account: string;
            receipt: string;
        };
        SignupIn: {
            company_name: string;
            code: string;
            admin_name: string;
            account: string;
            /** Format: password */
            password: string;
            accept_terms?: boolean;
        };
        SignupLimitsOut: {
            checks_per_ip_minute: number;
            submits_per_ip_hour: number;
            signups_per_day: number;
        };
        SignupPlanOut: {
            apps: string[];
            max_users: number | null;
            valid_days: number | null;
            quotas: {
                [key: string]: {
                    [key: string]: number | null;
                };
            };
            setup: {
                [key: string]: {
                    [key: string]: boolean;
                };
            };
        };
        SignupRecordOut: {
            id: string;
            created_at: string;
            tenant_id: string;
            tenant_code: string;
            tenant_name: string;
            admin_account: string;
            ip: string;
            operation_id: string;
            status: components["schemas"]["SignupStatus"];
        };
        SignupResultOut: {
            status: components["schemas"]["SignupStatus"];
            tenant_code: string;
        };
        SignupSettingsOut: {
            enabled: boolean;
            plan: components["schemas"]["SignupPlanOut"];
            limits: components["schemas"]["SignupLimitsOut"];
            reserved_codes: string[];
            builtin_reserved_codes: string[];
            terms_url: string | null;
            version: number;
            updated_by: string | null;
            updated_at: string;
        };
        /**
         * @description 注册的状态，按开通操作算。
         * @enum {string}
         */
        SignupStatus: "OPENING" | "READY" | "DONE" | "VOID";
        SignupStatusOut: {
            enabled: boolean;
            terms_url: string | null;
        };
        /**
         * @description 一步要对系统做的事，和运营接口契约一一对应。
         * @enum {string}
         */
        StepAction: "CREATE_TENANT" | "CONFIRM_TENANT" | "BLOCK" | "UNBLOCK" | "DELETE_TENANT" | "CREATE" | "DELETE" | "SET_QUOTA" | "INSTALL_SKILLS" | "SUSPEND" | "RESUME" | "PURGE";
        StepOut: {
            id: string;
            seq: number;
            system: string;
            action: components["schemas"]["StepAction"];
            status: components["schemas"]["StepStatus"];
            attempts: number;
            next_attempt_at: string;
            last_error: string | null;
            rejected: boolean;
            result: {
                [key: string]: unknown;
            } | null;
            finished_at: string | null;
        };
        /**
         * @description FAILED 不是终态：到了 next_attempt_at 会再做。
         * @enum {string}
         */
        StepStatus: "PENDING" | "DONE" | "FAILED";
        SuspendIn: {
            reason?: string | null;
        };
        TenantAdminPassword: {
            admin: components["schemas"]["AdminInfo"];
            temp_password: string;
        };
        /** @description 各筛选的个数（全部租户的，不随搜索词变）。 */
        TenantCounts: {
            all: number;
            active: number;
            expiring: number;
            suspended: number;
            closed: number;
        };
        TenantDetailOut: {
            id: string;
            code: string;
            name: string;
            status: components["schemas"]["TenantStatus"];
            usable: boolean;
            max_users: number | null;
            expires_at: string | null;
            is_system: boolean;
            created_at: string;
            version: number;
            admin_id: string | null;
            users?: number;
            source: components["schemas"]["Initiator"] | null;
        };
        /** @description 租户目录里的一个租户。 */
        TenantInfo: {
            id: string;
            code: string;
            name: string;
            status: components["schemas"]["TenantStatus"];
            usable: boolean;
            max_users: number | null;
            expires_at: string | null;
            is_system: boolean;
            created_at: string;
            version: number;
            admin_id: string | null;
            users?: number;
        };
        TenantOpenedOut: {
            operation: components["schemas"]["OperationOut"];
            tenant: components["schemas"]["TenantInfo"] | null;
            admin: components["schemas"]["AdminInfo"] | null;
            temp_password: string | null;
            message: string | null;
        };
        TenantPageOut: {
            data: components["schemas"]["TenantRow"][];
            total: number;
            counts: components["schemas"]["TenantCounts"];
        };
        TenantPatch: {
            name?: string | null;
            max_users?: number | null;
            expires_at?: string | null;
        };
        TenantRow: {
            id: string;
            code: string;
            name: string;
            status: components["schemas"]["TenantStatus"];
            usable: boolean;
            max_users: number | null;
            expires_at: string | null;
            is_system: boolean;
            created_at: string;
            version: number;
            admin_id: string | null;
            users?: number;
            source: components["schemas"]["Initiator"] | null;
            operation: components["schemas"]["OperationBrief"] | null;
        };
        /** @enum {string} */
        TenantStatus: "active" | "suspended" | "closed";
        TenantWithHistoryOut: {
            tenant: components["schemas"]["TenantDetailOut"];
            operations: components["schemas"]["OperationOut"][];
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AdminIn = components['schemas']['AdminIn'];
export type AdminInfo = components['schemas']['AdminInfo'];
export type AuditEntryOut = components['schemas']['AuditEntryOut'];
export type BackfillOut = components['schemas']['BackfillOut'];
export type BusyTenantOut = components['schemas']['BusyTenantOut'];
export type Capability = components['schemas']['Capability'];
export type Category = components['schemas']['Category'];
export type CategoryOut = components['schemas']['CategoryOut'];
export type CloseIn = components['schemas']['CloseIn'];
export type CodeCheckOut = components['schemas']['CodeCheckOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type DeployedSystemOut = components['schemas']['DeployedSystemOut'];
export type Initiator = components['schemas']['Initiator'];
export type LevelName = components['schemas']['LevelName'];
export type MeModule = components['schemas']['MeModule'];
export type MeOut = components['schemas']['MeOut'];
export type MeUser = components['schemas']['MeUser'];
export type OpenIn = components['schemas']['OpenIn'];
export type OperationBrief = components['schemas']['OperationBrief'];
export type OperationKind = components['schemas']['OperationKind'];
export type OperationOut = components['schemas']['OperationOut'];
export type OperationStatus = components['schemas']['OperationStatus'];
export type Outcome = components['schemas']['Outcome'];
export type ResultIn = components['schemas']['ResultIn'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type SetIn = components['schemas']['SetIn'];
export type SettingsIn = components['schemas']['SettingsIn'];
export type SetupIn = components['schemas']['SetupIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupItemsOut = components['schemas']['SetupItemsOut'];
export type SignedUpOut = components['schemas']['SignedUpOut'];
export type SignupIn = components['schemas']['SignupIn'];
export type SignupLimitsOut = components['schemas']['SignupLimitsOut'];
export type SignupPlanOut = components['schemas']['SignupPlanOut'];
export type SignupRecordOut = components['schemas']['SignupRecordOut'];
export type SignupResultOut = components['schemas']['SignupResultOut'];
export type SignupSettingsOut = components['schemas']['SignupSettingsOut'];
export type SignupStatus = components['schemas']['SignupStatus'];
export type SignupStatusOut = components['schemas']['SignupStatusOut'];
export type StepAction = components['schemas']['StepAction'];
export type StepOut = components['schemas']['StepOut'];
export type StepStatus = components['schemas']['StepStatus'];
export type SuspendIn = components['schemas']['SuspendIn'];
export type TenantAdminPassword = components['schemas']['TenantAdminPassword'];
export type TenantCounts = components['schemas']['TenantCounts'];
export type TenantDetailOut = components['schemas']['TenantDetailOut'];
export type TenantInfo = components['schemas']['TenantInfo'];
export type TenantOpenedOut = components['schemas']['TenantOpenedOut'];
export type TenantPageOut = components['schemas']['TenantPageOut'];
export type TenantPatch = components['schemas']['TenantPatch'];
export type TenantRow = components['schemas']['TenantRow'];
export type TenantStatus = components['schemas']['TenantStatus'];
export type TenantWithHistoryOut = components['schemas']['TenantWithHistoryOut'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
