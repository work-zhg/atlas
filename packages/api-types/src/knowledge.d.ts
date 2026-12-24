// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write knowledge

export interface paths {
    "/v1/meta": {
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
                        "application/json": components["schemas"]["KnowledgeMetaOut"];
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
    "/v1/capacity": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 本租户知识库文件的存储份额和用量（只有数字；租户设置页展示）。quota_bytes null = 不限。 */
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
                    page?: number;
                    limit?: number;
                    keyword?: string | null;
                    set_id?: string | null;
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
                        "application/json": components["schemas"]["DatasetPageOut"];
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
                    "application/json": components["schemas"]["DatasetBody"];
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
    "/v1/datasets/{dataset_id}": {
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
                    dataset_id: string;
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
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_id: string;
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
                    dataset_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DatasetBody"];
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
        trace?: never;
    };
    "/v1/datasets/{dataset_id}/grants": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 这个库的共享情况。能看到库的人都能看（与用户中心「数据授权」页同样的可见性）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_id: string;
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
                        "application/json": components["schemas"]["DatasetGrantsOut"];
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
                    dataset_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["GrantBody"];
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
    "/v1/datasets/{dataset_id}/grants/{acl_id}": {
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
                    dataset_id: string;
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
                    dataset_id: string;
                    acl_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["GrantPatch"];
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
    "/v1/datasets/{dataset_id}/index-versions": {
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
                    dataset_id: string;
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
                        "application/json": components["schemas"]["IndexVersionsOut"];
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
                    dataset_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["IndexVersionBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                202: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["IndexVersionOut"];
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
    "/v1/datasets/{dataset_id}/index-versions/{version_id}/activate": {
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
                    dataset_id: string;
                    version_id: string;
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
                        "application/json": components["schemas"]["IndexVersionOut"];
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
    "/v1/datasets/{dataset_id}/index-versions/{version_id}": {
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
                    dataset_id: string;
                    version_id: string;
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
    "/v1/datasets/{dataset_id}/metadata-fields": {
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
                    dataset_id: string;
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
                        "application/json": components["schemas"]["MetadataFieldsOut"];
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
                    dataset_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MetadataFieldBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MetadataFieldOut"];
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
    "/v1/datasets/{dataset_id}/metadata-fields/{name}": {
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
                    dataset_id: string;
                    name: string;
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
    "/v1/datasets/indexing-estimate": {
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
                    "multipart/form-data": components["schemas"]["Body_indexing_estimate_v1_datasets_indexing_estimate_post"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChunkEstimate"];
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
    "/v1/datasets/{dataset_id}/documents": {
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
                    limit?: number;
                    keyword?: string | null;
                    status?: string | null;
                };
                header?: never;
                path: {
                    dataset_id: string;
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
                        "application/json": components["schemas"]["DocumentPageOut"];
                    };
                };
            };
        };
        put?: never;
        /**
         * @description 可选：metadata（JSON 对象）、生效区间、
         *     supersedes（作为哪份文档的新版本）。返回里带两种提示：version_hints（像是库里某份的新版本）、
         *     duplicate_hints（和库里某份内容完全相同）。
         */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "multipart/form-data": components["schemas"]["Body_upload_documents_v1_datasets__dataset_id__documents_post"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DocumentsUploadedOut"];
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
    "/v1/documents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 在我能读的全部库里按文件名找文档：知识库首页的「找文档」（产品走查 2026-12-17 #10）。 */
        get: {
            parameters: {
                query: {
                    keyword: string;
                    page?: number;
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
                        "application/json": components["schemas"]["FoundDocumentPageOut"];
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
    "/v1/datasets/{dataset_id}/batches/{batch}/indexing-status": {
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
                    dataset_id: string;
                    batch: string;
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
                        "application/json": components["schemas"]["BatchDocumentsOut"];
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
    "/v1/datasets/{dataset_id}/documents/{document_id}": {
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
                    dataset_id: string;
                    document_id: string;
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
                        "application/json": components["schemas"]["DocumentDetailOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_id: string;
                    document_id: string;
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
                    dataset_id: string;
                    document_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RenameBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DocumentOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/datasets/{dataset_id}/documents/{document_id}/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 上传的原文件（能读这个库就能下）：文档详情里「下载原文件」（产品走查 2026-12-17 #11）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_id: string;
                    document_id: string;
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
    "/v1/datasets/{dataset_id}/documents/{document_id}/docir": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 解析预览（doc/knowledge-enterprise-design.html §4.7）：DocIR 的块序列与解析质量报告。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_id: string;
                    document_id: string;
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
                        "application/json": components["schemas"]["DocumentDocirOut"];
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
    "/v1/datasets/{dataset_id}/documents/{document_id}/assets/{name}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 文档里抽出的图片（分段正文里的 kb-asset:… 引用指向它）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_id: string;
                    document_id: string;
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
    "/v1/datasets/{dataset_id}/documents/{document_id}/resegment": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 用新的分段规则重新处理：入库一个新版本，完成后取代旧的（期间旧分段照常能查）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_id: string;
                    document_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ResegmentBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ResegmentedOut"];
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
    "/v1/datasets/{dataset_id}/documents-supersede": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 事后把几份文档设为旧文档的新版本（上传时没指定 supersedes 的）：旧版本不再是当前版本，
         *     默认不参与检索；按时间点检索还能查到。
         */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SupersedeBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SupersededOut"];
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
    "/v1/datasets/{dataset_id}/documents/{document_id}/pause": {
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
                    dataset_id: string;
                    document_id: string;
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
                        "application/json": components["schemas"]["DocumentOut"];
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
    "/v1/datasets/{dataset_id}/documents/{document_id}/resume": {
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
                    dataset_id: string;
                    document_id: string;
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
                        "application/json": components["schemas"]["DocumentOut"];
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
    "/v1/datasets/{dataset_id}/documents/{document_id}/retry": {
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
                    dataset_id: string;
                    document_id: string;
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
                        "application/json": components["schemas"]["DocumentOut"];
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
    "/v1/datasets/{dataset_id}/documents-status/{action}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 批量 enable | disable | archive | un_archive | retry | delete。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dataset_id: string;
                    action: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DocumentsBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DocumentsUpdatedOut"];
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
    "/v1/datasets/{dataset_id}/documents/{document_id}/segments": {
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
                    limit?: number;
                    keyword?: string | null;
                    enabled?: boolean | null;
                };
                header?: never;
                path: {
                    dataset_id: string;
                    document_id: string;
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
                        "application/json": components["schemas"]["SegmentPageOut"];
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
                    dataset_id: string;
                    document_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SegmentBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SegmentOut"];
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
    "/v1/datasets/{dataset_id}/documents/{document_id}/segments/{segment_id}": {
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
                    dataset_id: string;
                    document_id: string;
                    segment_id: string;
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
                    dataset_id: string;
                    document_id: string;
                    segment_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SegmentBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SegmentOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/datasets/{dataset_id}/documents/{document_id}/segments/{segment_id}/child_chunks": {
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
                    dataset_id: string;
                    document_id: string;
                    segment_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ChildBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChildOut"];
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
    "/v1/datasets/{dataset_id}/documents/{document_id}/segments/{segment_id}/child_chunks/{child_id}": {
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
                    dataset_id: string;
                    document_id: string;
                    segment_id: string;
                    child_id: string;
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
                    dataset_id: string;
                    document_id: string;
                    segment_id: string;
                    child_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ChildBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ChildOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/retrieve": {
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
                    "application/json": components["schemas"]["RetrieveBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RetrieveResultOut"];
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
    "/v1/knowledge-sets/readable": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description auth-uid 能用的知识集（一个能读的库都没有的不返回），每个带上其中能读的库的名片：
         *     Atlas 编辑智能体时列可选的、运行时展开智能体选的；MCP 网关的列库工具。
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
                    "application/json": components["schemas"]["ReadableSetsBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ReadableSetsOut"];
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
    "/v1/datasets/readable": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description auth-uid 能读的库（≥ READ）：名称、介绍、文档数、最近入库时间。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ReadableBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ReadableDatasetsOut"];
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
    "/v1/datasets/{dataset_id}/hit-testing": {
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
                    dataset_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["HitTestingBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RetrieveResultOut"];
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
    "/v1/datasets/{dataset_id}/queries": {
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
                    limit?: number;
                };
                header?: never;
                path: {
                    dataset_id: string;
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
                        "application/json": components["schemas"]["QueryPageOut"];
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
    "/v1/retrievals/{retrieval_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 一次检索的过程：各环节候选的漏斗（排查「为什么没检索到 / 为什么排在后面」）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    retrieval_id: string;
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
                        "application/json": components["schemas"]["FunnelOut"];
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
         * @description 我能看到的知识集。不分页：按主题人工建，几十个；智能体选「使用者能读的全部」时，
         *     这份清单会整份写进提示词，本来就不能多。
         */
        get: {
            parameters: {
                query?: {
                    keyword?: string | null;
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
                        "application/json": components["schemas"]["SetsOut"];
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
                    "application/json": components["schemas"]["SetBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KnowledgeSetOut"];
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
    "/v1/knowledge-sets/{set_id}": {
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
                    set_id: string;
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
                        "application/json": components["schemas"]["KnowledgeSetOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    set_id: string;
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
                    set_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SetBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KnowledgeSetOut"];
                    };
                };
            };
        };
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
                        "application/json": components["schemas"]["PlatformCapacityOut"];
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
        /** @description 默认份额是系统参数 capacity.default_storage_mb：经应用配置库改（有版本和修订历史）。 */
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
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        BatchDocumentsOut: {
            data: components["schemas"]["DocumentOut"][];
        };
        Body_indexing_estimate_v1_datasets_indexing_estimate_post: {
            file: string;
            doc_form?: string;
            process_rule?: string | null;
        };
        Body_upload_documents_v1_datasets__dataset_id__documents_post: {
            files: string[];
            process_rule?: string | null;
            doc_form?: string | null;
            metadata?: string | null;
            valid_from?: string | null;
            valid_to?: string | null;
            supersedes?: string | null;
        };
        CapacityOut: {
            quota_bytes: number | null;
            used_bytes: number;
            is_default: boolean;
        };
        ChildBody: {
            content: string;
        };
        /** @description 父子分段里命中的一个子块。 */
        ChildHit: {
            content: string;
            score: number;
            kind: string;
        };
        ChildOut: {
            id: string;
            segment_id: string;
            position: number;
            content: string;
            context: string | null;
            word_count: number;
            type: string;
        };
        ChunkEstimate: {
            total_segments: number;
            total_words: number;
            preview: components["schemas"]["PreviewChunk"][];
            rules: {
                [key: string]: unknown;
            };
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
        DatasetBody: {
            name?: string | null;
            description?: string | null;
            icon?: string | null;
            set_id?: string | null;
            visibility?: ("public" | "private") | null;
            permission?: string | null;
            members?: unknown[] | null;
            embedding_provider?: string | null;
            embedding_model?: string | null;
            retrieval_config?: {
                [key: string]: unknown;
            } | null;
            enhancements?: {
                [key: string]: unknown;
            } | null;
            doc_form?: string | null;
        };
        DatasetCard: {
            id: string;
            name: string;
            description: string;
            icon: string;
            document_count: number;
            updated_at: string | null;
        };
        DatasetGrantsOut: {
            data: components["schemas"]["GrantInfo"][];
            my_level: string;
            can_manage: boolean;
        };
        DatasetOut: {
            id: string;
            name: string;
            description: string;
            icon: string;
            set_id: string;
            visibility: string;
            owner_id: string;
            embedding_provider: string | null;
            embedding_model: string | null;
            retrieval_config: {
                [key: string]: unknown;
            };
            enhancements: components["schemas"]["Enhancements"];
            doc_form: string;
            latest_process_rule_id: string | null;
            created_by: string;
            created_at: string | null;
            updated_at: string | null;
            document_count: number;
            word_count: number;
            can_admin?: boolean;
            can_write?: boolean;
            my_level?: string;
        };
        DatasetPageOut: {
            data: components["schemas"]["DatasetOut"][];
            total: number;
            page: number;
            limit: number;
        };
        DocumentCitations: {
            count: number;
            days: number | null;
        };
        DocumentDetailOut: {
            id: string;
            dataset_id: string;
            batch: string;
            position: number;
            name: string;
            data_source_type: string;
            data_source_info: {
                [key: string]: unknown;
            };
            doc_form: string;
            indexing_status: string;
            error: string | null;
            enabled: boolean;
            archived: boolean;
            available: boolean;
            parse_report: {
                [key: string]: unknown;
            } | null;
            metadata: {
                [key: string]: unknown;
            };
            version_group: string | null;
            is_current: boolean;
            valid_from: string | null;
            valid_to: string | null;
            word_count: number;
            segment_count: number;
            completed_segments: number;
            indexing_latency: number | null;
            processing_started_at: string | null;
            parsing_completed_at: string | null;
            splitting_completed_at: string | null;
            completed_at: string | null;
            paused_at: string | null;
            created_by: string;
            created_at: string | null;
            process_rule: components["schemas"]["RuleOut"] | null;
            citations: components["schemas"]["DocumentCitations"];
        };
        DocumentDocirOut: {
            report: {
                [key: string]: unknown;
            };
            docir: {
                [key: string]: unknown;
            };
        };
        DocumentOut: {
            id: string;
            dataset_id: string;
            batch: string;
            position: number;
            name: string;
            data_source_type: string;
            data_source_info: {
                [key: string]: unknown;
            };
            doc_form: string;
            indexing_status: string;
            error: string | null;
            enabled: boolean;
            archived: boolean;
            available: boolean;
            parse_report: {
                [key: string]: unknown;
            } | null;
            metadata: {
                [key: string]: unknown;
            };
            version_group: string | null;
            is_current: boolean;
            valid_from: string | null;
            valid_to: string | null;
            word_count: number;
            segment_count: number;
            completed_segments: number;
            indexing_latency: number | null;
            processing_started_at: string | null;
            parsing_completed_at: string | null;
            splitting_completed_at: string | null;
            completed_at: string | null;
            paused_at: string | null;
            created_by: string;
            created_at: string | null;
        };
        DocumentPageOut: {
            data: components["schemas"]["DocumentOut"][];
            total: number;
            page: number;
            limit: number;
        };
        DocumentRef: {
            id: string;
            name: string;
        };
        DocumentVersion: {
            is_current: boolean;
            valid_from: string | null;
            valid_to: string | null;
        };
        DocumentsBody: {
            document_ids: string[];
        };
        DocumentsUpdatedOut: {
            result: string;
            documents?: components["schemas"]["DocumentOut"][];
        };
        DocumentsUploadedOut: {
            batch: string;
            documents: components["schemas"]["DocumentOut"][];
            version_hints: components["schemas"]["VersionHint"][];
            duplicate_hints: components["schemas"]["DuplicateHint"][];
        };
        DuplicateHint: {
            document_id: string;
            document_name: string;
            same_as: components["schemas"]["DocumentRef"][];
        };
        Enhancements: {
            contextual: boolean;
            table_summary: boolean;
            table_summary_min_rows: number;
        };
        /** @description 跨库找到的一份文档：带上它在哪个库。 */
        FoundDocumentOut: {
            id: string;
            dataset_id: string;
            batch: string;
            position: number;
            name: string;
            data_source_type: string;
            data_source_info: {
                [key: string]: unknown;
            };
            doc_form: string;
            indexing_status: string;
            error: string | null;
            enabled: boolean;
            archived: boolean;
            available: boolean;
            parse_report: {
                [key: string]: unknown;
            } | null;
            metadata: {
                [key: string]: unknown;
            };
            version_group: string | null;
            is_current: boolean;
            valid_from: string | null;
            valid_to: string | null;
            word_count: number;
            segment_count: number;
            completed_segments: number;
            indexing_latency: number | null;
            processing_started_at: string | null;
            parsing_completed_at: string | null;
            splitting_completed_at: string | null;
            completed_at: string | null;
            paused_at: string | null;
            created_by: string;
            created_at: string | null;
            dataset_name: string;
        };
        FoundDocumentPageOut: {
            data: components["schemas"]["FoundDocumentOut"][];
            total: number;
            page: number;
            limit: number;
        };
        /** @description 一个分段在一个环节里：最好名次、分数、命中了几个 point。 */
        FunnelCell: {
            rank: number;
            score: number;
            points: number;
        };
        FunnelDataset: {
            id: string;
            name: string | null;
        };
        FunnelOut: {
            id: string;
            query: string;
            source: string;
            source_ref: string | null;
            created_by: string;
            created_at: string;
            latency_ms: number;
            trace_id: string | null;
            trace_url: string | null;
            config: {
                [key: string]: unknown;
            };
            datasets: components["schemas"]["FunnelDataset"][];
            stages: components["schemas"]["FunnelStage"][];
            rows: components["schemas"]["FunnelRow"][];
            truncated: boolean;
        };
        /** @description 一个候选分段走过的环节，和它在哪一环掉的。 */
        FunnelRow: {
            segment_uuid: string;
            deleted: boolean;
            dataset_uuid: string | null;
            dataset_name: string | null;
            document_uuid: string | null;
            document_name: string | null;
            position: number | null;
            title_path: string[];
            content: string;
            status: string;
            dropped_at: number | null;
            final_rank: number | null;
            cells: (components["schemas"]["FunnelCell"] | null)[];
        };
        FunnelStage: {
            name: string;
            dataset_uuid: string | null;
            dataset_name: string | null;
            elapsed_ms: number | null;
            attrs: {
                [key: string]: unknown;
            };
            count: number;
        };
        /** @description 共享（用户中心数据权限）：READ 只读 / WRITE 读写 / OWNER 所有者。 */
        GrantBody: {
            /** @enum {string} */
            level: "READ" | "WRITE" | "OWNER";
            subjects: components["schemas"]["GrantSubjectInput"][];
            include_sub?: boolean;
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
        GrantPatch: {
            level?: ("READ" | "WRITE" | "OWNER") | null;
            include_sub?: boolean | null;
        };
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
        HitTestingBody: {
            history?: {
                [key: string]: string;
            }[] | null;
            filter?: {
                [key: string]: unknown;
            } | null;
            as_of?: string | null;
            include_superseded?: boolean;
            query: string;
            retrieval_config?: {
                [key: string]: unknown;
            } | null;
            index_version_id?: string | null;
        };
        IndexVersionBody: {
            embedding_provider?: string;
            embedding_model: string;
            auto_activate?: boolean;
        };
        IndexVersionOut: {
            id: string;
            version: number;
            embedding_provider: string;
            embedding_model: string;
            embedding_dim: number;
            status: string;
            auto_activate: boolean;
            progress: {
                [key: string]: unknown;
            } | null;
            error: string | null;
            created_by: string;
            created_at: string | null;
            activated_at: string | null;
        };
        IndexVersionsOut: {
            data: components["schemas"]["IndexVersionOut"][];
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
        KnowledgeMetaOut: {
            supported_extensions: string[];
            upload_max_bytes: number;
            max_segmentation_length: number;
            automatic_rules: {
                [key: string]: unknown;
            };
            hierarchical_default_rules: {
                [key: string]: unknown;
            };
            structure_text_defaults: {
                [key: string]: unknown;
            };
            default_retrieval_config: {
                [key: string]: unknown;
            };
            embedding_models: {
                [key: string]: string;
            }[];
            rerank_models: {
                [key: string]: string;
            }[];
            operations: string[];
            trace_url_template: string | null;
        };
        KnowledgeSetOut: {
            id: string;
            name: string;
            description: string;
            icon: string;
            top_k: number;
            maintainers: components["schemas"]["Maintainer"][];
            created_by: string;
            created_at: string | null;
            updated_at: string | null;
            dataset_count: number;
            document_count: number;
            can_manage: boolean;
        };
        Maintainer: {
            id: string;
            name: string;
        };
        MetadataFieldBody: {
            name: string;
            type?: string;
            description?: string;
            options?: string[] | null;
            multi?: boolean;
            llm_extract?: boolean;
        };
        MetadataFieldOut: {
            id: string | null;
            name: string;
            type: string;
            description: string;
            options: string[];
            multi: boolean;
            llm_extract: boolean;
            builtin: boolean;
        };
        MetadataFieldsOut: {
            data: components["schemas"]["MetadataFieldOut"][];
        };
        PlatformCapacityOut: {
            usage: components["schemas"]["UsageOut"];
        };
        PreviewChunk: {
            content: string;
            word_count: number;
            title_path: string[];
            child_chunks?: string[];
            child_count?: number;
        };
        QueryOut: {
            id: string;
            query: string;
            source: string;
            source_ref: string | null;
            hits: number;
            retrieval_id: string | null;
            created_by: string;
            created_at: string | null;
        };
        QueryPageOut: {
            data: components["schemas"]["QueryOut"][];
            page: number;
            limit: number;
        };
        /** @description null = 不限。 */
        QuotaIn: {
            storage_bytes?: number | null;
        };
        QuotaOut: {
            storage_bytes: number | null;
        };
        QuotasOut: {
            default: components["schemas"]["QuotaOut"];
            tenants: components["schemas"]["TenantQuotaOut"][];
            total: number;
        };
        ReadableBody: {
            dataset_ids?: string[] | null;
        };
        ReadableDatasetsOut: {
            data: components["schemas"]["DatasetCard"][];
        };
        /** @description 能用的一个知识集，和其中能读的库。 */
        ReadableSet: {
            id: string;
            name: string;
            description: string;
            top_k: number;
            datasets: components["schemas"]["DatasetCard"][];
        };
        ReadableSetsBody: {
            set_ids?: string[] | null;
            name?: string | null;
        };
        ReadableSetsOut: {
            data: components["schemas"]["ReadableSet"][];
        };
        /** @description 文档属性修改：名称、元数据、生效区间、是否当前版本（改完只更新 payload）。 */
        RenameBody: {
            name?: string | null;
            metadata?: {
                [key: string]: unknown;
            } | null;
            valid_from?: string | null;
            valid_to?: string | null;
            is_current?: boolean | null;
        };
        ResegmentBody: {
            process_rule?: {
                [key: string]: unknown;
            } | null;
        };
        ResegmentedOut: {
            batch: string;
            documents: components["schemas"]["DocumentOut"][];
        };
        /** @description 按库（dataset_ids）或按名称（knowledge_set、knowledge_bases），二选一。 */
        RetrieveBody: {
            history?: {
                [key: string]: string;
            }[] | null;
            filter?: {
                [key: string]: unknown;
            } | null;
            as_of?: string | null;
            include_superseded?: boolean;
            dataset_ids?: string[] | null;
            knowledge_set?: string | null;
            knowledge_bases?: string[] | null;
            query: string;
            retrieval_config?: {
                [key: string]: unknown;
            } | null;
            /** @enum {string} */
            source?: "api" | "agent" | "mcp";
            source_ref?: string | null;
        };
        RetrieveResultOut: {
            query: string;
            records: components["schemas"]["RetrievedSegmentOut"][];
            elapsed_ms: number;
            retrieval_id: string;
            trace_id: string | null;
            skipped: string[];
            sub_questions?: string[];
            query_plan?: {
                [key: string]: unknown;
            };
        };
        RetrievedSegmentOut: {
            dataset_uuid: string;
            dataset_name: string;
            document_uuid: string;
            document_name: string;
            segment_uuid: string;
            position: number;
            content: string;
            title_path: string[];
            score: number;
            child_chunks: components["schemas"]["ChildHit"][];
            source_locator: {
                [key: string]: unknown;
            } | null;
            merged_segments: string[];
            document_version: components["schemas"]["DocumentVersion"] | null;
            sub_question: number | null;
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        RuleOut: {
            id: string;
            mode: string;
            rules: {
                [key: string]: unknown;
            };
        };
        SegmentBody: {
            content?: string | null;
            enabled?: boolean | null;
            metadata?: {
                [key: string]: unknown;
            } | null;
        };
        SegmentOut: {
            id: string;
            document_id: string;
            position: number;
            content: string;
            title_path: string[];
            source_locator: {
                [key: string]: unknown;
            } | null;
            context: string | null;
            metadata: {
                [key: string]: unknown;
            };
            word_count: number;
            hit_count: number;
            enabled: boolean;
            status: string;
            error: string | null;
            created_by: string;
            updated_by: string | null;
            created_at: string | null;
            updated_at: string | null;
            child_chunks?: components["schemas"]["ChildOut"][];
        };
        SegmentPageOut: {
            data: components["schemas"]["SegmentOut"][];
            total: number;
            page: number;
            limit: number;
            doc_form: string;
        };
        SetBody: {
            name?: string | null;
            description?: string | null;
            icon?: string | null;
            top_k?: number | null;
            maintainers?: string[] | null;
        };
        SetIn: {
            value?: unknown | null;
            expected_version: number;
            note?: string;
        };
        SetsOut: {
            data: components["schemas"]["KnowledgeSetOut"][];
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
        };
        /** @enum {string} */
        SetupStatus: "DONE" | "SKIPPED" | "ALREADY";
        /** @enum {string} */
        SubjectType: "USER" | "DEPT";
        SupersedeBody: {
            items: components["schemas"]["SupersedePair"][];
        };
        SupersedePair: {
            /** Format: uuid */
            document_id: string;
            older: string[];
        };
        SupersededOut: {
            items: components["schemas"]["SupersededRow"][];
        };
        SupersededRow: {
            document_id: string;
            superseded: string[];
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
            storage_bytes?: number | null;
            use_default?: boolean;
        };
        TenantQuotaOut: {
            storage_bytes: number | null;
            /** Format: uuid */
            tenant_uuid: string;
            usage: components["schemas"]["UsageOut"];
            updated_by: string;
            /** Format: date-time */
            updated_at: string;
        };
        TenantUsageOut: {
            /** Format: uuid */
            tenant_uuid: string;
            quota: components["schemas"]["QuotaOut"];
            is_default: boolean;
            usage: components["schemas"]["UsageOut"];
        };
        UsageOut: {
            storage_bytes: number;
        };
        /** @enum {string} */
        UserStatus: "active" | "disabled";
        /** @enum {string} */
        UserType: "human" | "digital";
        VersionHint: {
            document_id: string;
            document_name: string;
            older: components["schemas"]["DocumentRef"][];
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type BatchDocumentsOut = components['schemas']['BatchDocumentsOut'];
export type Body_indexing_estimate_v1_datasets_indexing_estimate_post = components['schemas']['Body_indexing_estimate_v1_datasets_indexing_estimate_post'];
export type Body_upload_documents_v1_datasets__dataset_id__documents_post = components['schemas']['Body_upload_documents_v1_datasets__dataset_id__documents_post'];
export type CapacityOut = components['schemas']['CapacityOut'];
export type ChildBody = components['schemas']['ChildBody'];
export type ChildHit = components['schemas']['ChildHit'];
export type ChildOut = components['schemas']['ChildOut'];
export type ChunkEstimate = components['schemas']['ChunkEstimate'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type DatasetBody = components['schemas']['DatasetBody'];
export type DatasetCard = components['schemas']['DatasetCard'];
export type DatasetGrantsOut = components['schemas']['DatasetGrantsOut'];
export type DatasetOut = components['schemas']['DatasetOut'];
export type DatasetPageOut = components['schemas']['DatasetPageOut'];
export type DocumentCitations = components['schemas']['DocumentCitations'];
export type DocumentDetailOut = components['schemas']['DocumentDetailOut'];
export type DocumentDocirOut = components['schemas']['DocumentDocirOut'];
export type DocumentOut = components['schemas']['DocumentOut'];
export type DocumentPageOut = components['schemas']['DocumentPageOut'];
export type DocumentRef = components['schemas']['DocumentRef'];
export type DocumentVersion = components['schemas']['DocumentVersion'];
export type DocumentsBody = components['schemas']['DocumentsBody'];
export type DocumentsUpdatedOut = components['schemas']['DocumentsUpdatedOut'];
export type DocumentsUploadedOut = components['schemas']['DocumentsUploadedOut'];
export type DuplicateHint = components['schemas']['DuplicateHint'];
export type Enhancements = components['schemas']['Enhancements'];
export type FoundDocumentOut = components['schemas']['FoundDocumentOut'];
export type FoundDocumentPageOut = components['schemas']['FoundDocumentPageOut'];
export type FunnelCell = components['schemas']['FunnelCell'];
export type FunnelDataset = components['schemas']['FunnelDataset'];
export type FunnelOut = components['schemas']['FunnelOut'];
export type FunnelRow = components['schemas']['FunnelRow'];
export type FunnelStage = components['schemas']['FunnelStage'];
export type GrantBody = components['schemas']['GrantBody'];
export type GrantInfo = components['schemas']['GrantInfo'];
export type GrantLevel = components['schemas']['GrantLevel'];
export type GrantOrigin = components['schemas']['GrantOrigin'];
export type GrantPatch = components['schemas']['GrantPatch'];
export type GrantSubject = components['schemas']['GrantSubject'];
export type GrantSubjectInput = components['schemas']['GrantSubjectInput'];
export type HitTestingBody = components['schemas']['HitTestingBody'];
export type IndexVersionBody = components['schemas']['IndexVersionBody'];
export type IndexVersionOut = components['schemas']['IndexVersionOut'];
export type IndexVersionsOut = components['schemas']['IndexVersionsOut'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type JobsOut = components['schemas']['JobsOut'];
export type KnowledgeMetaOut = components['schemas']['KnowledgeMetaOut'];
export type KnowledgeSetOut = components['schemas']['KnowledgeSetOut'];
export type Maintainer = components['schemas']['Maintainer'];
export type MetadataFieldBody = components['schemas']['MetadataFieldBody'];
export type MetadataFieldOut = components['schemas']['MetadataFieldOut'];
export type MetadataFieldsOut = components['schemas']['MetadataFieldsOut'];
export type PlatformCapacityOut = components['schemas']['PlatformCapacityOut'];
export type PreviewChunk = components['schemas']['PreviewChunk'];
export type QueryOut = components['schemas']['QueryOut'];
export type QueryPageOut = components['schemas']['QueryPageOut'];
export type QuotaIn = components['schemas']['QuotaIn'];
export type QuotaOut = components['schemas']['QuotaOut'];
export type QuotasOut = components['schemas']['QuotasOut'];
export type ReadableBody = components['schemas']['ReadableBody'];
export type ReadableDatasetsOut = components['schemas']['ReadableDatasetsOut'];
export type ReadableSet = components['schemas']['ReadableSet'];
export type ReadableSetsBody = components['schemas']['ReadableSetsBody'];
export type ReadableSetsOut = components['schemas']['ReadableSetsOut'];
export type RenameBody = components['schemas']['RenameBody'];
export type ResegmentBody = components['schemas']['ResegmentBody'];
export type ResegmentedOut = components['schemas']['ResegmentedOut'];
export type RetrieveBody = components['schemas']['RetrieveBody'];
export type RetrieveResultOut = components['schemas']['RetrieveResultOut'];
export type RetrievedSegmentOut = components['schemas']['RetrievedSegmentOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RuleOut = components['schemas']['RuleOut'];
export type SegmentBody = components['schemas']['SegmentBody'];
export type SegmentOut = components['schemas']['SegmentOut'];
export type SegmentPageOut = components['schemas']['SegmentPageOut'];
export type SetBody = components['schemas']['SetBody'];
export type SetIn = components['schemas']['SetIn'];
export type SetsOut = components['schemas']['SetsOut'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SubjectType = components['schemas']['SubjectType'];
export type SupersedeBody = components['schemas']['SupersedeBody'];
export type SupersedePair = components['schemas']['SupersedePair'];
export type SupersededOut = components['schemas']['SupersededOut'];
export type SupersededRow = components['schemas']['SupersededRow'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type TenantQuotaIn = components['schemas']['TenantQuotaIn'];
export type TenantQuotaOut = components['schemas']['TenantQuotaOut'];
export type TenantUsageOut = components['schemas']['TenantUsageOut'];
export type UsageOut = components['schemas']['UsageOut'];
export type UserStatus = components['schemas']['UserStatus'];
export type UserType = components['schemas']['UserType'];
export type VersionHint = components['schemas']['VersionHint'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
