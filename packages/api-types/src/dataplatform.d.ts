// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write dataplatform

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
    "/ops/v1/pipeline/overview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 每个主题定稿到哪天、几点发布的、该不该着急，当天的数截至几点；最近一个每日批次。 */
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
                        "application/json": components["schemas"]["OverviewOut"];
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
    "/ops/v1/pipeline/batches": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 不写 kind 就只列每日同步和补数：当天更新的几分钟一批，混在一起会把它们冲走。 */
        get: {
            parameters: {
                query?: {
                    kind?: components["schemas"]["BatchKind"] | null;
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
                        "application/json": components["schemas"]["BatchesOut"];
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
    "/ops/v1/pipeline/batches/{batch_uuid}": {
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
                    batch_uuid: string;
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
                        "application/json": components["schemas"]["PipelineBatchOut"];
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
    "/ops/v1/pipeline/runs/{run_uuid}": {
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
                    run_uuid: string;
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
                        "application/json": components["schemas"]["PipelineRunOut"];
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
    "/ops/v1/pipeline/runs/{run_uuid}/rerun": {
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
                    run_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RerunIn"];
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
    "/ops/v1/pipeline/tables": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 有任务产出的全部表：几十张，补数据时要从里面选，一次给全。 */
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
                        "application/json": components["schemas"]["TablesOut"];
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
    "/ops/v1/pipeline/sources": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 业务库：平台自己的几个系统。★ 不给地址和账号。 */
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
                        "application/json": components["schemas"]["SourcesOut"];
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
    "/ops/v1/pipeline/alerts": {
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
    "/ops/v1/pipeline/backfills": {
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
                        "application/json": components["schemas"]["BackfillsOut"];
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
                    "application/json": components["schemas"]["BackfillIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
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
    "/ops/v1/pipeline/backfills/{backfill_uuid}/cancel": {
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
                    backfill_uuid: string;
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
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** @enum {string} */
        AlertKind: "late" | "behind" | "stuck" | "fluctuation" | "source" | "recount";
        AlertRow: {
            /** Format: uuid */
            alert_uuid: string;
            kind: components["schemas"]["AlertKind"];
            message: string;
            biz_date: string | null;
            batch_uuid: string | null;
            created_at: string;
        };
        AlertsOut: {
            data: components["schemas"]["AlertRow"][];
            total: number;
        };
        AttemptOut: {
            attempt_no: number;
            worker: string;
            outcome: components["schemas"]["Outcome"] | null;
            started_at: string;
            finished_at: string | null;
            rows_read: number | null;
            rows_written: number | null;
            borrowed_from: string | null;
            error: string | null;
        };
        BackfillIn: {
            tasks: string[];
            /** Format: date */
            date_from: string;
            /** Format: date */
            date_to: string;
            with_downstream?: boolean;
            reason: string;
        };
        BackfillOut: {
            /** Format: uuid */
            backfill_uuid: string;
            tasks: string[];
            /** Format: date */
            date_from: string;
            /** Format: date */
            date_to: string;
            next_date: string | null;
            with_downstream: boolean;
            reason: string;
            operator: string;
            status: components["schemas"]["BackfillStatus"];
            created_at: string;
        };
        /** @enum {string} */
        BackfillStatus: "running" | "done" | "cancelled";
        BackfillsOut: {
            data: components["schemas"]["BackfillOut"][];
            total: number;
        };
        /** @enum {string} */
        BatchKind: "daily" | "live" | "backfill";
        BatchOut: {
            /** Format: uuid */
            batch_uuid: string;
            /** Format: date */
            biz_date: string;
            kind: components["schemas"]["BatchKind"];
            backfill_uuid: string | null;
            status: components["schemas"]["BatchStatus"];
            opened_at: string;
            finished_at: string | null;
            total: number;
            succeeded: number;
            failed: number;
        };
        /** @description 批次里的一条运行；waits_for：还在等哪几条。 */
        BatchRunOut: {
            /** Format: uuid */
            run_uuid: string;
            /** Format: uuid */
            batch_uuid: string;
            task: string | null;
            title: string;
            layer: components["schemas"]["Layer"] | null;
            /** Format: date */
            biz_date: string;
            status: components["schemas"]["RunStatus"];
            attempt_no: number;
            retry_at: string | null;
            started_at: string | null;
            finished_at: string | null;
            progress_at: string | null;
            failure_kind: components["schemas"]["FailureKind"] | null;
            error: string | null;
            waits_for: string[];
        };
        /** @enum {string} */
        BatchStatus: "running" | "done" | "stuck" | "cancelled";
        BatchesOut: {
            data: components["schemas"]["BatchOut"][];
            total: number;
        };
        /** @enum {string} */
        CheckLevel: "block" | "warn";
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
        Every: "day" | "minutes";
        /**
         * @description 失败的种类：决定重不重试，也决定运维页面上怎么说。
         * @enum {string}
         */
        FailureKind: "transient" | "stalled" | "config" | "check" | "sql";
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
        Layer: "ods" | "dim" | "dwd" | "dws";
        /** @enum {string} */
        Outcome: "succeeded" | "failed" | "superseded";
        OverviewOut: {
            /** Format: date */
            due: string;
            timezone: string;
            topics: components["schemas"]["TopicOut"][];
            latest: components["schemas"]["BatchOut"] | null;
        };
        PipelineBatchOut: {
            /** Format: uuid */
            batch_uuid: string;
            /** Format: date */
            biz_date: string;
            kind: components["schemas"]["BatchKind"];
            backfill_uuid: string | null;
            status: components["schemas"]["BatchStatus"];
            opened_at: string;
            finished_at: string | null;
            total: number;
            succeeded: number;
            failed: number;
            runs: components["schemas"]["BatchRunOut"][];
        };
        PipelineRunCheck: {
            attempt_no: number;
            code: string;
            level: components["schemas"]["CheckLevel"];
            passed: boolean;
            message: string;
        };
        PipelineRunOut: {
            /** Format: uuid */
            run_uuid: string;
            /** Format: uuid */
            batch_uuid: string;
            task: string | null;
            title: string;
            layer: components["schemas"]["Layer"] | null;
            /** Format: date */
            biz_date: string;
            status: components["schemas"]["RunStatus"];
            attempt_no: number;
            retry_at: string | null;
            started_at: string | null;
            finished_at: string | null;
            progress_at: string | null;
            failure_kind: components["schemas"]["FailureKind"] | null;
            error: string | null;
            attempts: components["schemas"]["AttemptOut"][];
            checks: components["schemas"]["PipelineRunCheck"][];
        };
        RerunIn: {
            with_downstream?: boolean;
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        /** @enum {string} */
        RunStatus: "waiting" | "queued" | "running" | "publishing" | "succeeded" | "failed" | "cancelled";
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
        SourceRow: {
            /** Format: uuid */
            source_uuid: string;
            code: string;
            status: components["schemas"]["SourceStatus"];
            reason: string | null;
            checked_at: string | null;
        };
        /** @enum {string} */
        SourceStatus: "ok" | "unreachable" | "auth_failed";
        SourcesOut: {
            data: components["schemas"]["SourceRow"][];
            total: number;
        };
        TableRow: {
            code: string;
            title: string;
            description: string;
            layer: components["schemas"]["Layer"];
            view: components["schemas"]["ViewKind"] | null;
            every: components["schemas"]["Every"];
            latest: string | null;
            upstreams: string[];
        };
        TablesOut: {
            data: components["schemas"]["TableRow"][];
            total: number;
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
        /**
         * @description 一个主题：它的表定稿该到哪天、到了没有；当天的数更新到几点。
         *
         *     live_until 是当天的数截至什么时候，没有当天更新的表就是 null；live_behind 是停了太久。
         */
        TopicOut: {
            code: string;
            title: string;
            deadline: string;
            biz_date: string | null;
            released_at: string | null;
            behind: boolean;
            late: boolean;
            live_until: string | null;
            live_behind: boolean;
        };
        /** @enum {string} */
        ViewKind: "tenant" | "platform";
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AlertKind = components['schemas']['AlertKind'];
export type AlertRow = components['schemas']['AlertRow'];
export type AlertsOut = components['schemas']['AlertsOut'];
export type AttemptOut = components['schemas']['AttemptOut'];
export type BackfillIn = components['schemas']['BackfillIn'];
export type BackfillOut = components['schemas']['BackfillOut'];
export type BackfillStatus = components['schemas']['BackfillStatus'];
export type BackfillsOut = components['schemas']['BackfillsOut'];
export type BatchKind = components['schemas']['BatchKind'];
export type BatchOut = components['schemas']['BatchOut'];
export type BatchRunOut = components['schemas']['BatchRunOut'];
export type BatchStatus = components['schemas']['BatchStatus'];
export type BatchesOut = components['schemas']['BatchesOut'];
export type CheckLevel = components['schemas']['CheckLevel'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type Every = components['schemas']['Every'];
export type FailureKind = components['schemas']['FailureKind'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type JobsOut = components['schemas']['JobsOut'];
export type Layer = components['schemas']['Layer'];
export type Outcome = components['schemas']['Outcome'];
export type OverviewOut = components['schemas']['OverviewOut'];
export type PipelineBatchOut = components['schemas']['PipelineBatchOut'];
export type PipelineRunCheck = components['schemas']['PipelineRunCheck'];
export type PipelineRunOut = components['schemas']['PipelineRunOut'];
export type RerunIn = components['schemas']['RerunIn'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RunStatus = components['schemas']['RunStatus'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SourceRow = components['schemas']['SourceRow'];
export type SourceStatus = components['schemas']['SourceStatus'];
export type SourcesOut = components['schemas']['SourcesOut'];
export type TableRow = components['schemas']['TableRow'];
export type TablesOut = components['schemas']['TablesOut'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type TopicOut = components['schemas']['TopicOut'];
export type ViewKind = components['schemas']['ViewKind'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
