// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write report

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
    "/v1/connection-kinds": {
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
                        "application/json": components["schemas"]["KindOut"][];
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
    "/v1/connections": {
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
                        "application/json": components["schemas"]["ConnectionOut"][];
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
                    "application/json": components["schemas"]["ConnectionIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConnectionSavedOut"];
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
    "/v1/connections/test": {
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
                        "application/json": components["schemas"]["TestReportOut"];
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
    "/v1/connections/{conn_uuid}": {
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
                    conn_uuid: string;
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
                        "application/json": components["schemas"]["ConnectionOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    conn_uuid: string;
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
                        "application/json": components["schemas"]["ConnectionUpdatedOut"];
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
                    conn_uuid: string;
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
    "/v1/connections/{conn_uuid}/test": {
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
                    conn_uuid: string;
                };
                cookie?: never;
            };
            requestBody?: {
                content: {
                    "application/json": components["schemas"]["ConnectionIn"] | null;
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TestReportOut"];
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
    "/v1/connections/{conn_uuid}/tables": {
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
                    conn_uuid: string;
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
                        "application/json": components["schemas"]["TableRow"][];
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
    "/v1/connections/{conn_uuid}/tables/{table}": {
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
                    conn_uuid: string;
                    table: string;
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
                        "application/json": components["schemas"]["TableColumnsOut"];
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
    "/v1/connections/{conn_uuid}/promql": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 建数据集、写指标时先看一眼：写得对不对、结果带哪些标签（它们会成为字段）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    conn_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["PromqlIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PromqlOut"];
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
    "/v1/datasets": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    conn?: string | null;
                    visibility?: components["schemas"]["Visibility"] | null;
                    q?: string;
                    readable?: "all" | "yes";
                    sort?: "name" | "updated";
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
                        "application/json": components["schemas"]["DatasetsOut"];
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
                    "application/json": components["schemas"]["DatasetIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DatasetOut"];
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
    "/v1/datasets/summary": {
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
                        "application/json": components["schemas"]["DatasetSummaryOut"];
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
    "/v1/datasets/promql": {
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
                    "application/json": components["schemas"]["PromqlDatasetIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DatasetOut"];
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
    "/v1/datasets/{dataset_uuid}": {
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
                    dataset_uuid: string;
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
                        "application/json": components["schemas"]["DatasetOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DatasetPatchIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DatasetOut"];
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
                    dataset_uuid: string;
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
    "/v1/datasets/{dataset_uuid}/visibility": {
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
                    dataset_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["VisibilityIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DatasetOut"];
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
    "/v1/datasets/{dataset_uuid}/metrics": {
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
                    dataset_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MetricIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DatasetOut"];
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
    "/v1/datasets/{dataset_uuid}/metrics/{metric_uuid}": {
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
                    dataset_uuid: string;
                    metric_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MetricIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DatasetOut"];
                    };
                };
            };
        };
        post?: never;
        delete: {
            parameters: {
                query: {
                    version: number;
                };
                header?: never;
                path: {
                    dataset_uuid: string;
                    metric_uuid: string;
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
                        "application/json": components["schemas"]["DatasetOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/datasets/{dataset_uuid}/check": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 管理员打开数据集时核对一次表结构（第二个核对时机）。连不上时结果不变。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_uuid: string;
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
                        "application/json": components["schemas"]["DatasetCheckedOut"];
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
    "/v1/datasets/{dataset_uuid}/fields/{code}/impact": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 删字段前列出影响面：数据集说哪些指标用到了它，看板说哪些图用到了这些指标或这个字段。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_uuid: string;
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
                        "application/json": components["schemas"]["ImpactOut"];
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
    "/v1/datasets/{dataset_uuid}/fields/{code}": {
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
                query: {
                    version: number;
                };
                header?: never;
                path: {
                    dataset_uuid: string;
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
                        "application/json": components["schemas"]["DatasetOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/datasets/{dataset_uuid}/columns/{column}/accept": {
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
                    dataset_uuid: string;
                    column: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["VersionIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DatasetOut"];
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
    "/v1/datasets/{dataset_uuid}/columns/{column}/ignore": {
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
                    dataset_uuid: string;
                    column: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["VersionIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DatasetOut"];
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
    "/v1/datasets/{dataset_uuid}/usage": {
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
                    dataset_uuid: string;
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
                        "application/json": components["schemas"]["DatasetUsageOut"];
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
    "/v1/time-presets": {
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
                        "application/json": components["schemas"]["TimePresetsOut"];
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
    "/v1/dashboards": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    view?: components["schemas"]["DashboardView"];
                    group?: string | null;
                    q?: string;
                    editable?: boolean;
                    sort?: "group" | "updated";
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
                        "application/json": components["schemas"]["DashboardsOut"];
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
                    "application/json": components["schemas"]["DashboardIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DashboardOut"];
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
    "/v1/dashboards/summary": {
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
                        "application/json": components["schemas"]["DashboardSummaryOut"];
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
    "/v1/dashboards/{dashboard_uuid}": {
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
                    dashboard_uuid: string;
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
                        "application/json": components["schemas"]["DashboardOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dashboard_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DashboardDocIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DashboardOut"];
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
                    dashboard_uuid: string;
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
    "/v1/dashboards/{dashboard_uuid}/charts": {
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
                    dashboard_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ChartIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChartSavedOut"];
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
    "/v1/dashboards/{dashboard_uuid}/charts/{chart_uuid}": {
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
                    dashboard_uuid: string;
                    chart_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ChartIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChartSavedOut"];
                    };
                };
            };
        };
        post?: never;
        delete: {
            parameters: {
                query: {
                    version: number;
                };
                header?: never;
                path: {
                    dashboard_uuid: string;
                    chart_uuid: string;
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
                        "application/json": components["schemas"]["DashboardOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/dashboards/{dashboard_uuid}/charts/{chart_uuid}/copy-to": {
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
                    dashboard_uuid: string;
                    chart_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CopyToIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChartCopiedOut"];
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
    "/v1/dashboards/{dashboard_uuid}/publish": {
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
                    dashboard_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["PublishIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DashboardOut"];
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
    "/v1/dashboards/{dashboard_uuid}/copy": {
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
                    dashboard_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CopyIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DashboardOut"];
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
    "/v1/dashboards/{dashboard_uuid}/star": {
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
                    dashboard_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["StarIn"];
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
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/dashboards/{dashboard_uuid}/export": {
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
                    dashboard_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ExportIn"];
                };
            };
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
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/query": {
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
                    "application/json": components["schemas"]["QueryIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChartDataOut"] | components["schemas"]["ChartFailedOut"];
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
    "/v1/query/trial": {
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
                    "application/json": components["schemas"]["TrialIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TrialValue"] | components["schemas"]["TrialError"] | components["schemas"]["FailedOut"];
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
    "/v1/query/values": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 一个维度的取值，按出现的先后（有排序依据的按依据）。要能看这个数据集。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ValuesIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ValuesOut"] | components["schemas"]["FailedOut"];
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
    "/v1/query/preview": {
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
                        "application/json": components["schemas"]["PreviewOut"] | components["schemas"]["FailedOut"];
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
    "/v1/outlines/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 按关键词找我能看的看板和能用的数据集；几个词要同时出现。 */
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
    "/v1/outlines/dataset": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 一个数据集能画什么、数据到哪天；写了 field，再列出那个维度里有哪几个。 */
        get: {
            parameters: {
                query: {
                    dataset: string;
                    field?: string;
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
                        "application/json": components["schemas"]["DatasetOutlineOut"];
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
    "/v1/outlines/trial": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 不保存，照这样取一次数，最多给 100 行。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ChartTrialIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SampleOut"];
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
    "/v1/outlines/dashboard": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 读一个看板，dashboard 是名称或页面的链接；data 为 true 时每张图都取一次数。 */
        get: {
            parameters: {
                query: {
                    dashboard: string;
                    data?: boolean;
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
                        "application/json": components["schemas"]["DashboardOutlineOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** @description 改看板，只写要改的。rev 和现在的不一样就不保存；已发布的要写 change_published。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DashboardEditIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DashboardSavedOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/outlines/dashboards": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 新建看板，存成草稿，只有自己能看。同样的看板刚才已经建好了，返回那一个。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DashboardNew"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DashboardSavedOut"];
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
    "/v1/outlines/dashboard/publish": {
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
                    "application/json": components["schemas"]["DashboardReleaseIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DashboardPublishedOut"];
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
    "/ops/v1/tenants/{tenant_uuid}/provided-connections/{provider}": {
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
                    provider: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ProvidedConnectionIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RegisteredOut"];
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
        BoardFilterOut: {
            filter_uuid: string;
            kind: components["schemas"]["FilterKind"];
            title: string;
            field_code: string | null;
            props: {
                [key: string]: unknown;
            };
            links: {
                [key: string]: string | null;
            };
        };
        ChartCopiedOut: {
            chart: components["schemas"]["ChartOut"];
            dashboard_uuid: string;
        };
        ChartDataOut: {
            /** @constant */
            ok: true;
            result: components["schemas"]["QueryResult"] | null;
            skipped: components["schemas"]["SkippedFilter"][];
        };
        ChartDoc: {
            chart_uuid?: string | null;
            title?: string;
            query: components["schemas"]["StructuredQueryInput"];
            view: {
                [key: string]: unknown;
            };
            width?: number;
            height?: number;
            card_style?: {
                [key: string]: unknown;
            } | null;
        };
        /** @description 改一张图，按 title 找到它，只写要改的；列表写了就整个换掉。 */
        ChartEditIn: {
            title: components["schemas"]["Name"];
            new_title?: components["schemas"]["Title"] | null;
            type?: components["schemas"]["ChartType"] | null;
            dataset?: components["schemas"]["Name"] | null;
            metrics?: components["schemas"]["Name"][] | null;
            dims?: components["schemas"]["Name"][] | null;
            grain?: ("day" | "week" | "month" | "quarter" | "year") | null;
            where?: components["schemas"]["WhereIn"][] | null;
            sort?: components["schemas"]["SortIn"] | null;
            limit?: number | null;
            top?: number | null;
            compare?: components["schemas"]["Compare"] | null;
            up_is_bad?: boolean | null;
            spark?: boolean | null;
            stack?: boolean | null;
            width?: components["schemas"]["Width"] | null;
            clear?: components["schemas"]["Clearable"][];
        };
        ChartFailedOut: {
            /** @constant */
            ok: false;
            failure: components["schemas"]["QueryFailureOut"];
            skipped: components["schemas"]["SkippedFilter"][];
        };
        ChartIn: {
            chart_uuid?: string | null;
            title?: string;
            query: components["schemas"]["StructuredQueryInput"];
            view: {
                [key: string]: unknown;
            };
            width?: number;
            height?: number;
            card_style?: {
                [key: string]: unknown;
            } | null;
            version: number;
        };
        ChartNew: {
            type: components["schemas"]["ChartType"];
            dataset: components["schemas"]["Name"];
            metrics: components["schemas"]["Name"][];
            dims?: components["schemas"]["Name"][];
            grain?: ("day" | "week" | "month" | "quarter" | "year") | null;
            where?: components["schemas"]["WhereIn"][];
            sort?: components["schemas"]["SortIn"] | null;
            limit?: number | null;
            top?: number | null;
            compare?: components["schemas"]["Compare"] | null;
            title: components["schemas"]["Title"];
            up_is_bad?: boolean;
            spark?: boolean;
            stack?: boolean;
            width?: components["schemas"]["Width"] | null;
        };
        ChartOut: {
            chart_uuid: string;
            title: string;
            query: components["schemas"]["StructuredQuery"];
            view: {
                [key: string]: unknown;
            };
            width: number;
            height: number;
            card_style: {
                [key: string]: unknown;
            } | null;
            position: number;
        };
        /** @description 看板上的一张图，全部写名称。width 是占一行的多少，写成数字时是 12 格里的几格。 */
        ChartOutlineOut: {
            title: string;
            type: components["schemas"]["ChartType"];
            dataset: string;
            metrics: string[];
            dims: string[];
            /** @enum {string} */
            grain?: "day" | "week" | "month" | "quarter" | "year";
            where?: components["schemas"]["WhereOut"][];
            sort?: components["schemas"]["SortOut"];
            limit?: number;
            top?: number;
            compare?: components["schemas"]["Compare"];
            up_is_bad?: boolean;
            spark?: boolean;
            stack?: boolean;
            width: components["schemas"]["Width"] | number;
            filters_off?: components["schemas"]["FilterOffOut"][];
            data?: components["schemas"]["SampleOut"];
        };
        ChartSavedOut: {
            chart: components["schemas"]["ChartOut"];
            dashboard: components["schemas"]["DashboardOut"];
        };
        ChartTrialIn: {
            range?: components["schemas"]["Name"];
            start?: components["schemas"]["Moment"];
            end?: components["schemas"]["Moment"];
            type: components["schemas"]["ChartType"];
            dataset: components["schemas"]["Name"];
            metrics: components["schemas"]["Name"][];
            dims?: components["schemas"]["Name"][];
            grain?: ("day" | "week" | "month" | "quarter" | "year") | null;
            where?: components["schemas"]["WhereIn"][];
            sort?: components["schemas"]["SortIn"] | null;
            limit?: number | null;
            top?: number | null;
            compare?: components["schemas"]["Compare"] | null;
        };
        /** @enum {string} */
        ChartType: "Line" | "Area" | "Column" | "Bar" | "Pie" | "Scatter" | "DualAxes" | "Funnel" | "Radar" | "Heatmap" | "Kpi" | "Table";
        /** @enum {string} */
        Clearable: "where" | "sort" | "limit" | "top" | "compare";
        /** @description 上一次核对时表里的一列。 */
        ColumnSnapshot: {
            name: string;
            db_type: string;
            comment: string;
        };
        /** @enum {string} */
        Compare: "yoy" | "pop";
        /**
         * @description 一个筛选条件。值永远作为参数传给库。
         *
         *     in / not_in   字段属于 / 不属于这些值
         *     range         时间在 [values[0], values[1]) 里（ISO 日期；指标库的到秒，带时区。空 = 不限）
         */
        Condition: {
            field: string;
            /** @enum {string} */
            op: "in" | "not_in" | "range";
            values: (string | number | boolean | null)[];
            /** @enum {string} */
            source: "chart" | "board";
        };
        /**
         * @description 一个筛选条件。值永远作为参数传给库。
         *
         *     in / not_in   字段属于 / 不属于这些值
         *     range         时间在 [values[0], values[1]) 里（ISO 日期；指标库的到秒，带时区。空 = 不限）
         */
        ConditionInput: {
            field: string;
            /** @enum {string} */
            op?: "in" | "not_in" | "range";
            values?: (string | number | boolean | null)[];
            /** @enum {string} */
            source?: "chart" | "board";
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
        ConnSource: "own" | "provided";
        /** @enum {string} */
        ConnStatus: "ok" | "unreachable" | "auth_failed" | "revoked";
        ConnectionDatasets: {
            conn_uuid: string;
            name: string;
            datasets: number;
        };
        ConnectionIn: {
            name: string;
            kind: components["schemas"]["DbKind"];
            host: string;
            port?: number | null;
            database?: string;
            schema?: string | null;
            ssl_mode?: components["schemas"]["SslMode"];
            account?: string;
            password?: string | null;
            description?: string | null;
            timeout_s?: number | null;
            max_concurrent?: number | null;
            version?: number | null;
        };
        ConnectionOut: {
            conn_uuid: string;
            name: string;
            description: string | null;
            kind: components["schemas"]["DbKind"];
            kind_text: string;
            source: components["schemas"]["ConnSource"];
            host: string | null;
            port: number | null;
            database: string | null;
            schema: string | null;
            ssl_mode: components["schemas"]["SslMode"];
            account: string | null;
            timeout_s: number;
            max_concurrent: number;
            server_version: string | null;
            writable: boolean | null;
            status: components["schemas"]["ConnStatus"];
            status_reason: string | null;
            checked_at: string | null;
            created_by: string;
            created_at: string;
            version: number;
            datasets: number | null;
        };
        ConnectionSavedOut: {
            connection: components["schemas"]["ConnectionOut"];
            report: components["schemas"]["TestReportOut"];
        };
        ConnectionUpdatedOut: {
            connection: components["schemas"]["ConnectionOut"];
            report: components["schemas"]["TestReportOut"] | null;
        };
        CopyIn: {
            name?: string | null;
        };
        CopyToIn: {
            /** Format: uuid */
            target: string;
            version: number;
        };
        DashboardBriefOut: {
            dashboard_uuid: string;
            name: string;
            description: string | null;
            group: string | null;
            group_title: string | null;
            status: components["schemas"]["Status"];
            owner_uid: string;
            owner_name: string;
            mine: boolean;
            editable: boolean;
            preset: boolean;
            starred: boolean;
            charts_count: number;
            updated_at: string;
            published_at: string | null;
            version: number;
        };
        DashboardDocIn: {
            name: string;
            description?: string | null;
            group?: string | null;
            style?: {
                [key: string]: unknown;
            };
            charts?: components["schemas"]["ChartDoc"][];
            filters?: components["schemas"]["FilterDoc"][];
            version: number;
        };
        DashboardEditIn: {
            name?: components["schemas"]["Title"] | null;
            group?: string | null;
            description?: string | null;
            add_charts?: components["schemas"]["ChartNew"][];
            charts?: components["schemas"]["ChartEditIn"][];
            remove_charts?: components["schemas"]["Name"][];
            order?: components["schemas"]["Name"][];
            filters?: components["schemas"]["FilterIn"][];
            remove_filters?: components["schemas"]["Name"][];
            dashboard: string;
            rev: number;
            change_published?: boolean;
        };
        /** @description 一个看板。can_edit 是用户能不能改它、发布它。 */
        DashboardFoundOut: {
            name: string;
            group: string | null;
            state: components["schemas"]["Status"];
            owner: string;
            can_edit: boolean;
            charts: number;
            link: string | null;
        };
        DashboardGroup: {
            name: string;
            title: string;
            dashboards: number;
        };
        DashboardIn: {
            name: string;
            group?: string | null;
            description?: string | null;
        };
        DashboardNew: {
            name: components["schemas"]["Title"];
            group?: string;
            description?: string;
            charts: components["schemas"]["ChartNew"][];
            filters?: components["schemas"]["FilterIn"][];
        };
        DashboardOut: {
            dashboard_uuid: string;
            name: string;
            description: string | null;
            group: string | null;
            group_title: string | null;
            status: components["schemas"]["Status"];
            owner_uid: string;
            owner_name: string;
            mine: boolean;
            editable: boolean;
            preset: boolean;
            starred: boolean;
            charts_count: number;
            updated_at: string;
            published_at: string | null;
            version: number;
            style: {
                [key: string]: unknown;
            };
            charts: components["schemas"]["ChartOut"][];
            filters: components["schemas"]["BoardFilterOut"][];
            datasets: {
                [key: string]: components["schemas"]["DefinitionOut"];
            };
        };
        /**
         * @description 一个看板，全部写名称。rev 是第几次修改，改和发布时要带上。
         *
         *     state 是 draft 只有负责人能看，published 本企业能用报表平台的人都能看，改了马上看到。
         *     private_datasets 是用到的私有数据集：没有授权的人打开看板，这几张图显示没有权限。
         */
        DashboardOutlineOut: {
            name: string;
            group: string | null;
            description: string | null;
            state: components["schemas"]["Status"];
            rev: number;
            owner: string;
            can_edit: boolean;
            charts: components["schemas"]["ChartOutlineOut"][];
            filters: components["schemas"]["FilterOutlineOut"][];
            private_datasets: string[];
            problems: components["schemas"]["ProblemOut"][];
            link: string | null;
            edit_link: string | null;
        };
        /** @description published 为 false 时没有发布，reason 写原因。already 表示之前就是发布了的。 */
        DashboardPublishedOut: {
            name: string;
            group: string | null;
            description: string | null;
            state: components["schemas"]["Status"];
            rev: number;
            owner: string;
            can_edit: boolean;
            charts: components["schemas"]["ChartOutlineOut"][];
            filters: components["schemas"]["FilterOutlineOut"][];
            private_datasets: string[];
            problems: components["schemas"]["ProblemOut"][];
            link: string | null;
            edit_link: string | null;
            published: boolean;
            already?: boolean;
            reason?: components["schemas"]["NotPublished"];
        };
        DashboardReleaseIn: {
            dashboard: string;
            rev: number;
        };
        /**
         * @description saved 为 false 时没有保存，reason 写原因，内容是现在的看板。
         *
         *     already 表示同样的看板刚才已经建好了，没有再建一个。
         */
        DashboardSavedOut: {
            name: string;
            group: string | null;
            description: string | null;
            state: components["schemas"]["Status"];
            rev: number;
            owner: string;
            can_edit: boolean;
            charts: components["schemas"]["ChartOutlineOut"][];
            filters: components["schemas"]["FilterOutlineOut"][];
            private_datasets: string[];
            problems: components["schemas"]["ProblemOut"][];
            link: string | null;
            edit_link: string | null;
            saved: boolean;
            already?: boolean;
            reason?: components["schemas"]["NotSaved"];
        };
        DashboardSummaryOut: {
            counts: components["schemas"]["ViewCounts"];
            groups: components["schemas"]["DashboardGroup"][];
        };
        /**
         * @description 列表页的四个分类。
         * @enum {string}
         */
        DashboardView: "all" | "starred" | "mine" | "draft";
        DashboardsOut: {
            items: components["schemas"]["DashboardBriefOut"][];
            total: number;
        };
        /**
         * @description 指标是什么数，只决定图表里的默认格式（显示格式在图表里配）。
         * @enum {string}
         */
        DataType: "integer" | "decimal" | "percent" | "bytes";
        DatasetBriefOut: {
            dataset_uuid: string;
            name: string;
            description: string | null;
            conn_uuid: string;
            conn_name: string | null;
            source: components["schemas"]["DatasetSource"];
            table: string;
            preset: boolean;
            visibility: components["schemas"]["Visibility"];
            readable: boolean;
            drifted: boolean;
            created_by: string;
            owner_name: string | null;
            updated_at: string;
            version: number;
            fields: number;
            metrics: number;
        };
        DatasetCheckedOut: {
            dataset_uuid: string;
            name: string;
            description: string | null;
            conn_uuid: string;
            conn_name: string | null;
            source: components["schemas"]["DatasetSource"];
            table: string;
            preset: boolean;
            visibility: components["schemas"]["Visibility"];
            readable: boolean;
            drifted: boolean;
            created_by: string;
            owner_name: string | null;
            updated_at: string;
            version: number;
            time_field: string | null;
            time_grain: components["schemas"]["TimeGrain"] | null;
            fields: components["schemas"]["DatasetFieldOut"][];
            metrics: components["schemas"]["DatasetMetric"][];
            schema: components["schemas"]["TableDrift"];
            checked: boolean;
        };
        DatasetFieldOut: {
            code: string;
            label: string;
            kind: components["schemas"]["FieldKind"];
            hidden: boolean;
            order_by: string | null;
            db_type: string;
            missing: boolean;
        };
        /** @description 一个能用来画图的数据集。 */
        DatasetFoundOut: {
            name: string;
            about: string | null;
            metrics: string[];
            dims: string[];
        };
        DatasetIn: {
            /** Format: uuid */
            conn_uuid: string;
            table: string;
            name?: string | null;
            description?: string | null;
            visibility?: components["schemas"]["Visibility"];
            time_field?: string | null;
            time_grain?: components["schemas"]["TimeGrain"] | null;
            metric_columns?: string[] | null;
        };
        DatasetMetric: {
            metric_uuid: string;
            name: string;
            data_type: components["schemas"]["DataType"];
            expr: string;
            display: string;
            rollup: components["schemas"]["Rollup"] | null;
            description: string | null;
            cols: string[];
            error: string | null;
            warnings: string[];
        };
        DatasetOut: {
            dataset_uuid: string;
            name: string;
            description: string | null;
            conn_uuid: string;
            conn_name: string | null;
            source: components["schemas"]["DatasetSource"];
            table: string;
            preset: boolean;
            visibility: components["schemas"]["Visibility"];
            readable: boolean;
            drifted: boolean;
            created_by: string;
            owner_name: string | null;
            updated_at: string;
            version: number;
            time_field: string | null;
            time_grain: components["schemas"]["TimeGrain"] | null;
            fields: components["schemas"]["DatasetFieldOut"][];
            metrics: components["schemas"]["DatasetMetric"][];
            schema: components["schemas"]["TableDrift"];
        };
        /** @description 一个数据集能画什么。values 是写了 field 时，那个维度里有哪几个。 */
        DatasetOutlineOut: {
            name: string;
            about: string | null;
            metrics: components["schemas"]["MetricOut"][];
            dims: string[];
            time?: components["schemas"]["TimeOut"];
            values?: (string | number | boolean | null)[];
            more_values?: boolean;
        };
        DatasetPatchIn: {
            name: string;
            description?: string | null;
            time_field?: string | null;
            time_grain?: components["schemas"]["TimeGrain"] | null;
            fields?: components["schemas"]["FieldIn"][] | null;
            version: number;
        };
        /**
         * @description 数从哪来，决定指标怎么写、怎么查。
         * @enum {string}
         */
        DatasetSource: "table" | "promql";
        DatasetSummaryOut: {
            total: number;
            connections: components["schemas"]["ConnectionDatasets"][];
        };
        DatasetUsageOut: {
            items: components["schemas"]["UsageRow"][];
            total: number;
        };
        DatasetsOut: {
            items: components["schemas"]["DatasetBriefOut"][];
            total: number;
        };
        /** @enum {string} */
        DbKind: "postgresql" | "doris" | "starrocks" | "prometheus";
        DefinitionField: {
            code: string;
            label: string;
            kind: components["schemas"]["FieldKind"];
            hidden: boolean;
        };
        DefinitionMetric: {
            metric_uuid: string;
            name: string;
            data_type: components["schemas"]["DataType"];
            description: string | null;
            display: string | null;
            cols: string[];
            error: string | null;
        };
        DefinitionOut: {
            dataset_uuid: string;
            name: string;
            source: components["schemas"]["DatasetSource"];
            visibility: components["schemas"]["Visibility"];
            readable: boolean;
            time_field: string | null;
            time_grain: components["schemas"]["TimeGrain"] | null;
            missing: string[];
            fields: components["schemas"]["DefinitionField"][];
            metrics: components["schemas"]["DefinitionMetric"][];
        };
        DimRef: {
            field: string;
            grain: ("day" | "week" | "month" | "quarter" | "year") | null;
        };
        DimRefInput: {
            field: string;
            grain?: ("day" | "week" | "month" | "quarter" | "year") | null;
        };
        ExportIn: {
            filters?: {
                [key: string]: unknown;
            };
        };
        /** @description 取不到数：不是报错，说清原因。 */
        FailedOut: {
            /** @constant */
            ok: false;
            failure: components["schemas"]["QueryFailureOut"];
        };
        /** @enum {string} */
        FailureCode: "NO_PERMISSION" | "DATASET_DELETED" | "FIELD_CHANGED" | "METRIC_DELETED" | "METRIC_BROKEN" | "BAD_QUERY" | "CONNECTION_DELETED" | "CONNECTION_REVOKED" | "TIMEOUT" | "BUSY" | "UNREACHABLE" | "FAILED";
        FieldIn: {
            code: string;
            label: string;
            kind: components["schemas"]["FieldKind"];
            hidden?: boolean;
            order_by?: string | null;
        };
        /** @enum {string} */
        FieldKind: "time" | "dimension" | "number";
        FilterDoc: {
            filter_uuid?: string | null;
            /** @enum {string} */
            kind: "time" | "dimension";
            title: string;
            field_code?: string | null;
            props?: {
                [key: string]: unknown;
            };
            links?: {
                [key: string]: string | null;
            };
        };
        /**
         * @description 看板最上面的一个筛选器，按 title 找；没有这个标题的就新加一个。
         *
         *     kind 是 time 时间、dimension 维度。except_charts 是它不管的那几张图。
         */
        FilterIn: {
            range?: components["schemas"]["Name"];
            start?: components["schemas"]["Moment"];
            end?: components["schemas"]["Moment"];
            title: components["schemas"]["Title"];
            kind: components["schemas"]["FilterKind"];
            field?: components["schemas"]["Name"];
            grain?: components["schemas"]["TimeGrain"] | null;
            values?: components["schemas"]["Name"][];
            single?: boolean;
            except_charts?: components["schemas"]["Name"][] | null;
        };
        /** @enum {string} */
        FilterKind: "time" | "dimension";
        /** @description 看板上对这张图不起作用的一个筛选器，和原因。 */
        FilterOffOut: {
            filter: string;
            reason: string;
        };
        /** @description 看板最上面的一个筛选器。default 是打开看板时选着什么，空的是全部。 */
        FilterOutlineOut: {
            title: string;
            kind: components["schemas"]["FilterKind"];
            field?: string;
            grain?: components["schemas"]["TimeGrain"];
            default: string;
            except_charts?: string[];
        };
        /**
         * @description 查找的结果。more_* 为 true 是没列全，换更具体的关键词再找。
         *
         *     can_manage_datasets 为 true 的用户能在 datasets_link 的页面上建数据集、加指标。
         */
        FoundOut: {
            dashboards: components["schemas"]["DashboardFoundOut"][];
            more_dashboards?: boolean;
            datasets: components["schemas"]["DatasetFoundOut"][];
            more_datasets?: boolean;
            can_manage_datasets: boolean;
            datasets_link: string | null;
        };
        ImpactChart: {
            chart_uuid: string;
            title: string;
            dashboard_uuid: string;
            dashboard_name: string;
            owner_name: string;
            status: components["schemas"]["Status"];
        };
        ImpactMetric: {
            metric_uuid: string;
            name: string;
        };
        ImpactOut: {
            metrics: components["schemas"]["ImpactMetric"][];
            charts: components["schemas"]["ImpactChart"][];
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
        /** @description 一种数据源；enabled=False 是还没支持的，界面上灰着。 */
        KindOut: {
            kind: string;
            name: string;
            port: number;
            enabled: boolean;
            note: string;
        };
        MeOut: {
            uid: string;
            name: string;
            account: string;
            tenant_uuid: string;
            manager: boolean;
        };
        MetricDef: {
            name: string;
            data_type: components["schemas"]["DataType"];
            expr: string;
            rollup?: components["schemas"]["Rollup"] | null;
            description?: string | null;
        };
        MetricIn: {
            name: string;
            data_type: components["schemas"]["DataType"];
            expr: string;
            rollup?: components["schemas"]["Rollup"] | null;
            description?: string | null;
            version: number;
        };
        /** @description 一个指标：formula 是怎么算的，type 是什么数。 */
        MetricOut: {
            name: string;
            about: string | null;
            formula: string;
            type: components["schemas"]["DataType"];
        };
        Moment: string;
        Name: string;
        /** @enum {string} */
        NotPublished: "changed" | "has_problems";
        /** @enum {string} */
        NotSaved: "changed" | "is_published" | "name_taken";
        PreviewColumn: {
            key: string;
            label: string;
        };
        PreviewIn: {
            /** Format: uuid */
            dataset: string;
        };
        PreviewOut: {
            /** @constant */
            ok: true;
            columns: components["schemas"]["PreviewColumn"][];
            rows: (string | number | boolean | null)[][];
        };
        /** @description 发布之前要改好的。chart 是哪张图，没有就是整个看板的。 */
        ProblemOut: {
            chart?: string;
            message: string;
        };
        PromqlDatasetIn: {
            /** Format: uuid */
            conn_uuid: string;
            name: string;
            description?: string | null;
            visibility?: components["schemas"]["Visibility"];
            metric: components["schemas"]["MetricDef"];
        };
        PromqlIn: {
            expr: string;
        };
        PromqlLabel: {
            name: string;
            examples: string[];
        };
        PromqlOut: {
            series: number;
            labels: components["schemas"]["PromqlLabel"][];
        };
        ProvidedConnectionIn: {
            name: string;
            kind: components["schemas"]["DbKind"];
            host: string;
            port: number;
            database: string;
            schema?: string | null;
            ssl_mode?: components["schemas"]["SslMode"];
            account: string;
            /** Format: password */
            password: string;
            description?: string | null;
            translations?: {
                [key: string]: components["schemas"]["ProvidedWords"];
            };
        };
        ProvidedWords: {
            name: string;
            description?: string | null;
        };
        PublishIn: {
            published: boolean;
            version: number;
        };
        QueryFailureOut: {
            code: components["schemas"]["FailureCode"];
            message: string;
            details: {
                [key: string]: unknown;
            };
        };
        QueryIn: {
            dashboard?: string | null;
            chart?: string | null;
            query?: components["schemas"]["StructuredQueryInput"] | null;
            filters?: {
                [key: string]: unknown;
            };
            /** @enum {string} */
            variant?: "main" | "spark";
            compare?: components["schemas"]["Compare"] | null;
            refresh?: boolean;
        };
        QueryResult: {
            columns: components["schemas"]["ResultColumn"][];
            rows: (string | number | boolean | null)[][];
            truncated: boolean;
            limit: number;
            cached: boolean;
            fetched_at: string;
            compare_rows: (string | number | boolean | null)[][] | null;
            compare_note: string | null;
        };
        RangeOut: {
            range: string;
            name: string;
        };
        RegisteredOut: {
            uuid: string;
            server_version: string | null;
        };
        ResultColumn: {
            key: string;
            /** @enum {string} */
            kind: "dim" | "time" | "metric";
            label: string;
            field: string | null;
            metric: string | null;
            data_type: components["schemas"]["DataType"] | null;
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        /**
         * @description 几条线、几个采样怎么合成一个数。
         * @enum {string}
         */
        Rollup: "max" | "avg" | "sum";
        /**
         * @description 真的去取了一次数。tried 为 false 是没取到，why_not 写原因：不等于没有数。
         *
         *     rows 是一共几行，sample 是其中的前几行，cut 为 true 是还有更多行没取。
         *     period 是取的哪段时间，没有就是全部。before 是指标卡对比的那一期的数。
         */
        SampleOut: {
            tried: boolean;
            period?: string;
            why_not?: string;
            columns?: string[];
            rows?: number;
            sample?: (string | number | boolean | null)[][];
            cut?: boolean;
            before?: (string | number | boolean | null)[][];
            note?: string;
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
        /** @description 对这张图不起作用的一个筛选器，和原因。 */
        SkippedFilter: {
            filter: string;
            title: string;
            reason: string;
        };
        Sort: {
            by: string;
            /** @enum {string} */
            dir: "asc" | "desc";
        };
        /** @description 按图里的哪个指标或维度排，默认从大到小。 */
        SortIn: {
            by: components["schemas"]["Name"];
            desc?: boolean;
        };
        SortInput: {
            by: string;
            /** @enum {string} */
            dir?: "asc" | "desc";
        };
        SortOut: {
            by: string;
            desc: boolean;
        };
        /** @enum {string} */
        SslMode: "disable" | "require";
        StarIn: {
            on: boolean;
        };
        /** @enum {string} */
        Status: "draft" | "published";
        StructuredQuery: {
            /** Format: uuid */
            dataset: string;
            dims: components["schemas"]["DimRef"][];
            metrics: string[];
            filters: components["schemas"]["Condition"][];
            sort: components["schemas"]["Sort"] | null;
            limit: number;
            top: number | null;
        };
        StructuredQueryInput: {
            /** Format: uuid */
            dataset: string;
            dims?: components["schemas"]["DimRefInput"][];
            metrics?: string[];
            filters?: components["schemas"]["ConditionInput"][];
            sort?: components["schemas"]["SortInput"] | null;
            limit?: number;
            top?: number | null;
        };
        TableColumn: {
            name: string;
            db_type: string;
            comment: string;
            label: string;
            kind: components["schemas"]["FieldKind"];
        };
        TableColumnsOut: {
            table: string;
            columns: components["schemas"]["TableColumn"][];
        };
        TableDrift: {
            missing: string[];
            added: string[];
            ignored: string[];
            checked_at: string | null;
            snapshot: components["schemas"]["ColumnSnapshot"][];
        };
        TableRow: {
            name: string;
            comment: string;
            rows: number | null;
            datasets: string[];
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
        /** @enum {string} */
        TestFailure: "unsafe_address" | "unreachable" | "auth_failed" | "no_database" | "failed";
        TestReportOut: {
            ok: boolean;
            version: string | null;
            tables: number | null;
            writable: boolean | null;
            failure: components["schemas"]["TestFailure"] | null;
            message: string;
        };
        /**
         * @description 数据按什么粒度更新：决定看板的时间筛选给按日、按月，还是到分钟的范围。
         * @enum {string}
         */
        TimeGrain: "minute" | "day" | "month";
        /**
         * @description 时间这一列。grains 是能按什么看，空的是自动定；ranges 是现成的时间范围。
         *
         *     latest 是最新的数据到哪天，null 是没有数；why_not 是没查到最新到哪天的原因。
         */
        TimeOut: {
            name: string;
            updated_by: components["schemas"]["TimeGrain"];
            grains: ("day" | "week" | "month" | "quarter" | "year")[];
            ranges: components["schemas"]["RangeOut"][];
            latest?: string | null;
            why_not?: string;
        };
        TimePreset: {
            id: string;
            label: string;
        };
        TimePresetsOut: {
            month: components["schemas"]["TimePreset"][];
            day: components["schemas"]["TimePreset"][];
            minute: components["schemas"]["TimePreset"][];
        };
        Title: string;
        /** @description 算不了：为什么、错在表达式的第几个字符。 */
        TrialError: {
            /** @constant */
            ok: false;
            error: string;
            pos: number;
        };
        TrialIn: {
            /** Format: uuid */
            dataset: string;
            expr: string;
            by?: string | null;
            rollup?: components["schemas"]["Rollup"] | null;
        };
        /** @description 试算结果：整体的值、按一个维度的值、推荐的数据类型、提醒。 */
        TrialValue: {
            /** @constant */
            ok: true;
            value: string | number | boolean | null;
            groups: (string | number | boolean | null)[][];
            suggested_type: components["schemas"]["DataType"];
            warnings: string[];
            expr: string;
            display: string;
        };
        UsageRow: {
            chart_uuid: string;
            title: string;
            dashboard_uuid: string | null;
            dashboard_name: string;
            owner_name: string;
            status: components["schemas"]["Status"];
        };
        ValuesIn: {
            /** Format: uuid */
            dataset: string;
            field: string;
            q?: string | null;
        };
        ValuesOut: {
            /** @constant */
            ok: true;
            values: (string | number | boolean | null)[];
            truncated: boolean;
        };
        VersionIn: {
            version: number;
        };
        /** @description 列表页四个分类各有几个看板（DashboardView）。 */
        ViewCounts: {
            all: number;
            starred: number;
            mine: number;
            draft: number;
        };
        /** @enum {string} */
        Visibility: "public" | "private";
        VisibilityIn: {
            visibility: components["schemas"]["Visibility"];
            version: number;
        };
        /** @description 图上固定的筛选：只看某个维度里的哪几个；exclude 为 true 是不看这几个。 */
        WhereIn: {
            field: components["schemas"]["Name"];
            values: components["schemas"]["Name"][];
            exclude?: boolean;
        };
        WhereOut: {
            field: string;
            values: (string | number | boolean | null)[];
            exclude: boolean;
        };
        /** @enum {string} */
        Width: "full" | "two_thirds" | "half" | "third" | "quarter";
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type BoardFilterOut = components['schemas']['BoardFilterOut'];
export type ChartCopiedOut = components['schemas']['ChartCopiedOut'];
export type ChartDataOut = components['schemas']['ChartDataOut'];
export type ChartDoc = components['schemas']['ChartDoc'];
export type ChartEditIn = components['schemas']['ChartEditIn'];
export type ChartFailedOut = components['schemas']['ChartFailedOut'];
export type ChartIn = components['schemas']['ChartIn'];
export type ChartNew = components['schemas']['ChartNew'];
export type ChartOut = components['schemas']['ChartOut'];
export type ChartOutlineOut = components['schemas']['ChartOutlineOut'];
export type ChartSavedOut = components['schemas']['ChartSavedOut'];
export type ChartTrialIn = components['schemas']['ChartTrialIn'];
export type ChartType = components['schemas']['ChartType'];
export type Clearable = components['schemas']['Clearable'];
export type ColumnSnapshot = components['schemas']['ColumnSnapshot'];
export type Compare = components['schemas']['Compare'];
export type Condition = components['schemas']['Condition'];
export type ConditionInput = components['schemas']['ConditionInput'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type ConnSource = components['schemas']['ConnSource'];
export type ConnStatus = components['schemas']['ConnStatus'];
export type ConnectionDatasets = components['schemas']['ConnectionDatasets'];
export type ConnectionIn = components['schemas']['ConnectionIn'];
export type ConnectionOut = components['schemas']['ConnectionOut'];
export type ConnectionSavedOut = components['schemas']['ConnectionSavedOut'];
export type ConnectionUpdatedOut = components['schemas']['ConnectionUpdatedOut'];
export type CopyIn = components['schemas']['CopyIn'];
export type CopyToIn = components['schemas']['CopyToIn'];
export type DashboardBriefOut = components['schemas']['DashboardBriefOut'];
export type DashboardDocIn = components['schemas']['DashboardDocIn'];
export type DashboardEditIn = components['schemas']['DashboardEditIn'];
export type DashboardFoundOut = components['schemas']['DashboardFoundOut'];
export type DashboardGroup = components['schemas']['DashboardGroup'];
export type DashboardIn = components['schemas']['DashboardIn'];
export type DashboardNew = components['schemas']['DashboardNew'];
export type DashboardOut = components['schemas']['DashboardOut'];
export type DashboardOutlineOut = components['schemas']['DashboardOutlineOut'];
export type DashboardPublishedOut = components['schemas']['DashboardPublishedOut'];
export type DashboardReleaseIn = components['schemas']['DashboardReleaseIn'];
export type DashboardSavedOut = components['schemas']['DashboardSavedOut'];
export type DashboardSummaryOut = components['schemas']['DashboardSummaryOut'];
export type DashboardView = components['schemas']['DashboardView'];
export type DashboardsOut = components['schemas']['DashboardsOut'];
export type DataType = components['schemas']['DataType'];
export type DatasetBriefOut = components['schemas']['DatasetBriefOut'];
export type DatasetCheckedOut = components['schemas']['DatasetCheckedOut'];
export type DatasetFieldOut = components['schemas']['DatasetFieldOut'];
export type DatasetFoundOut = components['schemas']['DatasetFoundOut'];
export type DatasetIn = components['schemas']['DatasetIn'];
export type DatasetMetric = components['schemas']['DatasetMetric'];
export type DatasetOut = components['schemas']['DatasetOut'];
export type DatasetOutlineOut = components['schemas']['DatasetOutlineOut'];
export type DatasetPatchIn = components['schemas']['DatasetPatchIn'];
export type DatasetSource = components['schemas']['DatasetSource'];
export type DatasetSummaryOut = components['schemas']['DatasetSummaryOut'];
export type DatasetUsageOut = components['schemas']['DatasetUsageOut'];
export type DatasetsOut = components['schemas']['DatasetsOut'];
export type DbKind = components['schemas']['DbKind'];
export type DefinitionField = components['schemas']['DefinitionField'];
export type DefinitionMetric = components['schemas']['DefinitionMetric'];
export type DefinitionOut = components['schemas']['DefinitionOut'];
export type DimRef = components['schemas']['DimRef'];
export type DimRefInput = components['schemas']['DimRefInput'];
export type ExportIn = components['schemas']['ExportIn'];
export type FailedOut = components['schemas']['FailedOut'];
export type FailureCode = components['schemas']['FailureCode'];
export type FieldIn = components['schemas']['FieldIn'];
export type FieldKind = components['schemas']['FieldKind'];
export type FilterDoc = components['schemas']['FilterDoc'];
export type FilterIn = components['schemas']['FilterIn'];
export type FilterKind = components['schemas']['FilterKind'];
export type FilterOffOut = components['schemas']['FilterOffOut'];
export type FilterOutlineOut = components['schemas']['FilterOutlineOut'];
export type FoundOut = components['schemas']['FoundOut'];
export type ImpactChart = components['schemas']['ImpactChart'];
export type ImpactMetric = components['schemas']['ImpactMetric'];
export type ImpactOut = components['schemas']['ImpactOut'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type JobsOut = components['schemas']['JobsOut'];
export type KindOut = components['schemas']['KindOut'];
export type MeOut = components['schemas']['MeOut'];
export type MetricDef = components['schemas']['MetricDef'];
export type MetricIn = components['schemas']['MetricIn'];
export type MetricOut = components['schemas']['MetricOut'];
export type Moment = components['schemas']['Moment'];
export type Name = components['schemas']['Name'];
export type NotPublished = components['schemas']['NotPublished'];
export type NotSaved = components['schemas']['NotSaved'];
export type PreviewColumn = components['schemas']['PreviewColumn'];
export type PreviewIn = components['schemas']['PreviewIn'];
export type PreviewOut = components['schemas']['PreviewOut'];
export type ProblemOut = components['schemas']['ProblemOut'];
export type PromqlDatasetIn = components['schemas']['PromqlDatasetIn'];
export type PromqlIn = components['schemas']['PromqlIn'];
export type PromqlLabel = components['schemas']['PromqlLabel'];
export type PromqlOut = components['schemas']['PromqlOut'];
export type ProvidedConnectionIn = components['schemas']['ProvidedConnectionIn'];
export type ProvidedWords = components['schemas']['ProvidedWords'];
export type PublishIn = components['schemas']['PublishIn'];
export type QueryFailureOut = components['schemas']['QueryFailureOut'];
export type QueryIn = components['schemas']['QueryIn'];
export type QueryResult = components['schemas']['QueryResult'];
export type RangeOut = components['schemas']['RangeOut'];
export type RegisteredOut = components['schemas']['RegisteredOut'];
export type ResultColumn = components['schemas']['ResultColumn'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type Rollup = components['schemas']['Rollup'];
export type SampleOut = components['schemas']['SampleOut'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SkippedFilter = components['schemas']['SkippedFilter'];
export type Sort = components['schemas']['Sort'];
export type SortIn = components['schemas']['SortIn'];
export type SortInput = components['schemas']['SortInput'];
export type SortOut = components['schemas']['SortOut'];
export type SslMode = components['schemas']['SslMode'];
export type StarIn = components['schemas']['StarIn'];
export type Status = components['schemas']['Status'];
export type StructuredQuery = components['schemas']['StructuredQuery'];
export type StructuredQueryInput = components['schemas']['StructuredQueryInput'];
export type TableColumn = components['schemas']['TableColumn'];
export type TableColumnsOut = components['schemas']['TableColumnsOut'];
export type TableDrift = components['schemas']['TableDrift'];
export type TableRow = components['schemas']['TableRow'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type TestFailure = components['schemas']['TestFailure'];
export type TestReportOut = components['schemas']['TestReportOut'];
export type TimeGrain = components['schemas']['TimeGrain'];
export type TimeOut = components['schemas']['TimeOut'];
export type TimePreset = components['schemas']['TimePreset'];
export type TimePresetsOut = components['schemas']['TimePresetsOut'];
export type Title = components['schemas']['Title'];
export type TrialError = components['schemas']['TrialError'];
export type TrialIn = components['schemas']['TrialIn'];
export type TrialValue = components['schemas']['TrialValue'];
export type UsageRow = components['schemas']['UsageRow'];
export type ValuesIn = components['schemas']['ValuesIn'];
export type ValuesOut = components['schemas']['ValuesOut'];
export type VersionIn = components['schemas']['VersionIn'];
export type ViewCounts = components['schemas']['ViewCounts'];
export type Visibility = components['schemas']['Visibility'];
export type VisibilityIn = components['schemas']['VisibilityIn'];
export type WhereIn = components['schemas']['WhereIn'];
export type WhereOut = components['schemas']['WhereOut'];
export type Width = components['schemas']['Width'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
