// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write skill

export interface paths {
    "/internal/skills/catalog": {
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
                        "application/json": components["schemas"]["SkillCatalogItem"][];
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
    "/internal/skills/revoked": {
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
                        "application/json": components["schemas"]["RevokedSkill"][];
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
    "/internal/skills/{slug}/versions": {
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
                    slug: string;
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
                        "application/json": components["schemas"]["SkillVersionOut"][];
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
    "/internal/skills/{slug}/versions/{version}": {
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
                    slug: string;
                    version: number;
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
                        "application/json": components["schemas"]["SkillVersionOut"];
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
    "/internal/skills/versions/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 一次取多个技能版本（一个智能体装的技能、它和全部 SubAgent 引用的技能）。
         *
         *     没有的不在结果里，不报 404：由调用方决定缺哪个该怎么说。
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
                    "application/json": components["schemas"]["SkillVersionsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SkillVersionOut"][];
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
    "/internal/market/install": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 按清单从市场装进当前租户（slug = 最新的已发布版本）：一个装不上不影响别的，逐个说明原因；
         *     已经装过的版本不再装一遍。
         */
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
                    "application/json": components["schemas"]["MarketInstallIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MarketInstallReport"];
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
    "/api/v1/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 前端据此决定显不显示「技能」入口和各个按钮（只是体验，权限在各接口上）。 */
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
    "/api/v1/check-items": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 安全检查有哪些项，每项查什么、发现以后怎么处理。 */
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
                        "application/json": components["schemas"]["CheckItemOut"][];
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
    "/api/v1/sample": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 示例技能包，第一次上传的人照着改。 */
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
    "/api/v1/skills": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 技能列表：每个技能一条摘要，带上自己能看到的草稿。不分页：一个企业几十个，页面要整份排序、计数。 */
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
                        "application/json": components["schemas"]["SkillListOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description 上传技能包，存成草稿，在后台检查。自己已经有草稿时换成这一份。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "multipart/form-data": components["schemas"]["Body_upload_api_v1_skills_post"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DraftOut"];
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
    "/api/v1/skills/{slug}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 一个技能的全部已发布版本，带文件清单和检查结果；people 是里面各个用户编号的名字。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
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
                        "application/json": components["schemas"]["SkillDetailOut"];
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
    "/api/v1/skills/{slug}/versions/{version}/files/{path}": {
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
                    slug: string;
                    version: number;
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
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/{slug}/description": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 写描述、测描述要看的内容。本人有草稿时给草稿的，否则给正在使用的版本的。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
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
                        "application/json": components["schemas"]["DescriptionSourceOut"];
                    };
                };
            };
        };
        /** @description 改描述。没有草稿时从正在使用的版本建一份，只改描述，其余文件不变。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DescriptionIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DraftOut"];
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
    "/api/v1/skills/{slug}/versions/{version}/{action}": {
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
                    slug: string;
                    version: number;
                    action: "disable" | "enable" | "revoke";
                };
                cookie?: never;
            };
            requestBody?: {
                content: {
                    "application/json": components["schemas"]["StatusChangeIn"] | null;
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SkillVersionAdminOut"];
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
    "/api/v1/market/skills": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 技能市场里能装的技能（产品自带的），带上本租户已经装了哪些版本。 */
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
                        "application/json": components["schemas"]["MarketSkillOut"][];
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
    "/api/v1/market/skills/{slug}/install": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 把市场里的一个版本（缺省 = 最新的已发布版本）拷进本租户：之后就是本租户的技能。 */
        post: {
            parameters: {
                query?: {
                    version?: number | null;
                };
                header?: never;
                path: {
                    slug: string;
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
                        "application/json": components["schemas"]["MarketInstalled"];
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
    "/api/v1/audit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    target_kind?: string | null;
                    target_id?: string | null;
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
                        "application/json": components["schemas"]["AuditOut"][];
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
    "/api/v1/skills/{slug}/draft": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 自己的草稿，或者技能管理员要审批的草稿。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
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
                        "application/json": components["schemas"]["DraftOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /** @description 删除自己的草稿；技能管理员可以删除别人的。没有发布过的技能一起删除。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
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
    "/api/v1/skills/{slug}/draft/files/{path}": {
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
                    slug: string;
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
        /** @description 改草稿里的一个文件，保存后只重新检查它。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
                    path: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["FileTextIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DraftOut"];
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
    "/api/v1/skills/{slug}/draft/fixes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 按建议修改几处风险。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["FixesIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DraftOut"];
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
    "/api/v1/skills/{slug}/draft/recheck": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 把没有查完的几项再查一次；已经有结果的不重做。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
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
                        "application/json": components["schemas"]["DraftOut"];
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
    "/api/v1/skills/{slug}/draft/submit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 有风险但不修改，写明理由申请审批。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ReasonIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DraftOut"];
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
    "/api/v1/skills/{slug}/draft/withdraw": {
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
                    slug: string;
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
                        "application/json": components["schemas"]["DraftOut"];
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
    "/api/v1/skills/{slug}/draft/approve": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 批准没有修改的风险，由上传人发布。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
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
    "/api/v1/skills/{slug}/draft/reject": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 不通过，写明要修改什么；草稿回到上传人手里。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ReasonIn"];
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
    "/api/v1/skills/{slug}/draft/publish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 发布：没有风险，或者风险都批准了才行。发布以后下一轮对话用新版本。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    slug: string;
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
                        "application/json": components["schemas"]["SkillVersionAdminOut"];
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
    "/ops/v1/market/skills": {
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
                        "application/json": components["schemas"]["MarketSkillOut"][];
                    };
                };
            };
        };
        put?: never;
        /**
         * @description 表单：file（技能包 zip）。
         *
         *     ★ 表单自己解析，不声明 File/Form 参数：FastAPI 会在依赖之前先把表单读完，验签时就拿不到原始
         *       请求体了（Stream consumed）。验签读过的请求体有缓存，之后再解析表单没问题。
         */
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
                        "application/json": components["schemas"]["MarketVersionOut"];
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
    "/ops/v1/market/skills/{slug}/versions/{version}/revoke": {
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
                    slug: string;
                    version: number;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RevokeIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MarketVersionOut"];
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
        AuditOut: {
            /** Format: uuid */
            id: string;
            /** Format: date-time */
            at: string;
            actor: string;
            action: string;
            target_kind: string;
            target_id: string;
            detail: {
                [key: string]: unknown;
            };
        };
        Body_upload_api_v1_skills_post: {
            /** @description 技能包 zip */
            file: string;
            /** @description 更新哪个技能；新技能不填 */
            slug?: string | null;
        };
        /** @description 一个检查项。hint 只提示，没有后面三段。 */
        CheckItemOut: {
            id: string;
            /** @enum {string} */
            kind: "risk" | "hint";
            name: string;
            /** @description 检查内容 */
            covers: string;
            /** @description 发现以后怎么说 */
            title: string | null;
            /** @description 会造成什么后果 */
            consequence: string | null;
            /** @description 修改建议 */
            advice: string | null;
        };
        /** @description 安全检查的结果。上线这套检查之前发布的版本没有记录，各项都是空的。 */
        CheckOut: {
            risks: components["schemas"]["FindingOut"][];
            approved: components["schemas"]["FindingOut"][];
            hints: components["schemas"]["FindingOut"][];
            unfinished: components["schemas"]["UnfinishedOut"][];
            passed: string[];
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
        DescriptionIn: {
            text: string;
        };
        /** @description 写描述、测描述要看的内容。本人有草稿时是草稿的，否则是正在使用的版本的。 */
        DescriptionSourceOut: {
            slug: string;
            description: string;
            draft: boolean;
            /** @description 说明文件的正文，不含开头的名称和描述 */
            manual: string;
            /** @description 其他文件的路径 */
            files: string[];
            editable: boolean;
        };
        /** @description 列表里的一份草稿。别人的草稿只有 by 和 updated_at，stage 是空的。 */
        DraftBrief: {
            by: string;
            mine: boolean;
            /** Format: date-time */
            updated_at: string;
            stage: ("checking" | "risky" | "unfinished" | "ready" | "in_review") | null;
            description: string | null;
            /** @description 有风险的检查项 */
            risks: string[];
            risk_count: number;
            /** @description 没有查完的检查项 */
            unfinished: string[];
            reason: string | null;
            submitted_at: string | null;
            reviewed_by: string | null;
            /** @description 审批没有通过时写的话 */
            review_note: string | null;
        };
        /** @description 一份草稿：走到哪一步、检查结果、文件清单。 */
        DraftOut: {
            slug: string;
            /** @enum {string} */
            stage: "checking" | "risky" | "unfinished" | "ready" | "in_review";
            /** @enum {string} */
            origin: "upload" | "description";
            description: string;
            files: components["schemas"]["SkillFile"][];
            uploaded_by: string;
            /** Format: date-time */
            updated_at: string;
            mine: boolean;
            /** @description 正在使用的版本；没有发布过是空的 */
            in_use: number | null;
            reason: string | null;
            submitted_at: string | null;
            reviewed_by: string | null;
            reviewed_at: string | null;
            /** @description 审批没有通过时写的话 */
            review_note: string | null;
            /** @description 已经查完几个文件 */
            checked: number;
            to_check: number;
            check: components["schemas"]["CheckOut"];
            /** @description 上面出现的用户编号 → 名字；查不到的不在里面 */
            people: {
                [key: string]: string;
            };
        };
        FileTextIn: {
            text: string;
        };
        /** @description 检查发现的一处。text、fix 里的密钥和个人信息已经遮住；按建议修改时用服务端存的原文。 */
        FindingOut: {
            id: string;
            item: string;
            kind: string;
            path: string;
            line: number;
            text: string;
            fix: string | null;
            why: string | null;
            /** @enum {string} */
            by: "rule" | "model";
        };
        FixIn: {
            path: string;
            id: string;
        };
        FixesIn: {
            fixes: components["schemas"]["FixIn"][];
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
        MarketInstallIn: {
            skills: string[];
        };
        /** @description 按清单装的结果：装上的（含早就装过的）、装不上的和原因。 */
        MarketInstallReport: {
            installed: components["schemas"]["MarketInstalled"][];
            skipped: components["schemas"]["MarketSkipped"][];
        };
        MarketInstalled: {
            slug: string;
            version: number;
            copied: boolean;
        };
        MarketSkillOut: {
            slug: string;
            latest: number | null;
            description: string | null;
            versions: components["schemas"]["MarketVersionOut"][];
            installed: number[];
        };
        MarketSkipped: {
            ref: string;
            reason: string;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
        };
        /** @description 技能市场里的一个版本。 */
        MarketVersionOut: {
            slug: string;
            version: number;
            /** @enum {string} */
            status: "published" | "revoked";
            description: string;
            content_hash: string;
            size_bytes: number;
            file_count: number;
            has_scripts: boolean;
            files: components["schemas"]["SkillFile"][];
            check: components["schemas"]["CheckOut"];
            status_reason: string | null;
            published_by: string;
            /** Format: date-time */
            published_at: string;
        };
        /** @description 当前登录人能做什么：页面据此显不显示入口和按钮（权限仍在各接口上判）。 */
        MeOut: {
            uid: string;
            can_upload: boolean;
            can_review: boolean;
            can_audit: boolean;
        };
        ReasonIn: {
            reason: string;
        };
        RevokeIn: {
            reason: string;
        };
        RevokedSkill: {
            slug: string;
            version: number;
            reason: string | null;
            at: string | null;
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
        /** @description 技能目录里的一项（编辑器选择器）。latest 只看 published。 */
        SkillCatalogItem: {
            slug: string;
            /** @enum {string} */
            source: "builtin" | "tenant" | "imported" | "market";
            latest: number | null;
            description: string | null;
            has_scripts: boolean | null;
            versions: components["schemas"]["SkillVersionBrief"][];
        };
        SkillDetailOut: {
            slug: string;
            /** @enum {string} */
            source: "builtin" | "tenant" | "imported" | "market";
            origin_url: string | null;
            created_by: string;
            /** Format: date-time */
            created_at: string;
            latest: number | null;
            versions: components["schemas"]["SkillVersionAdminOut"][];
            /** @description 上面出现的用户编号 → 名字；查不到的不在里面 */
            people: {
                [key: string]: string;
            };
        };
        SkillFile: {
            path: string;
            size: number;
            sha256: string;
            executable: boolean;
            kind: string;
        };
        SkillListOut: {
            skills: components["schemas"]["SkillSummaryOut"][];
            /** @description 上面出现的用户编号 → 名字；查不到的不在里面 */
            people: {
                [key: string]: string;
            };
        };
        /** @description 技能列表里的一项。全部版本、文件清单、检查结果用 GET /skills/{slug} 取。 */
        SkillSummaryOut: {
            slug: string;
            /** @enum {string} */
            source: "builtin" | "tenant" | "imported" | "market";
            latest: components["schemas"]["SkillVersionSummary"] | null;
            draft: components["schemas"]["DraftBrief"] | null;
            mine: boolean;
            /** @description 能不能更新它、优化它的描述 */
            editable: boolean;
            created_by: string;
        };
        /** @description 管理页看到的一个已发布版本。 */
        SkillVersionAdminOut: {
            /** Format: uuid */
            id: string;
            slug: string;
            version: number;
            /** @enum {string} */
            status: "published" | "disabled" | "revoked";
            description: string;
            content_hash: string;
            size_bytes: number;
            file_count: number;
            has_scripts: boolean;
            files: components["schemas"]["SkillFile"][];
            check: components["schemas"]["CheckOut"];
            uploaded_by: string;
            reviewed_by: string | null;
            reviewed_at: string | null;
            status_reason: string | null;
            published_by: string | null;
            published_at: string | null;
            /** Format: date-time */
            created_at: string;
        };
        SkillVersionBrief: {
            version: number;
            /** @enum {string} */
            status: "published" | "disabled" | "revoked";
        };
        /**
         * @description 一个已发布（含已停用 / 已下架）的技能版本。
         *
         *     ★ 除 status / status_reason 外全部不可变：运行时据此永久缓存。
         */
        SkillVersionOut: {
            slug: string;
            version: number;
            /** @enum {string} */
            status: "published" | "disabled" | "revoked";
            description: string;
            content_hash: string;
            size_bytes: number;
            file_count: number;
            has_scripts: boolean;
            files: components["schemas"]["SkillFile"][];
            /** @enum {string} */
            source: "builtin" | "tenant" | "imported" | "market";
            reviewed_by: string | null;
            reviewed_at: string | null;
            published_by: string | null;
            published_at: string | null;
            status_reason: string | null;
            storage_key: string | null;
        };
        SkillVersionRef: {
            slug: string;
            version: number;
        };
        /** @description 列表里显示一个版本要用的几项（文件清单、检查结果在详情里）。 */
        SkillVersionSummary: {
            /** Format: uuid */
            id: string;
            version: number;
            /** @enum {string} */
            status: "published" | "disabled" | "revoked";
            description: string;
            has_scripts: boolean;
            published_at: string | null;
        };
        SkillVersionsIn: {
            refs: components["schemas"]["SkillVersionRef"][];
        };
        StatusChangeIn: {
            reason?: string | null;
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
        /** @description 没有查完的一项：文件太大，或者大模型不能用（reason 写明原因）。 */
        UnfinishedOut: {
            item: string;
            path: string;
            too_large: boolean;
            reason: string | null;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AuditOut = components['schemas']['AuditOut'];
export type Body_upload_api_v1_skills_post = components['schemas']['Body_upload_api_v1_skills_post'];
export type CheckItemOut = components['schemas']['CheckItemOut'];
export type CheckOut = components['schemas']['CheckOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type DescriptionIn = components['schemas']['DescriptionIn'];
export type DescriptionSourceOut = components['schemas']['DescriptionSourceOut'];
export type DraftBrief = components['schemas']['DraftBrief'];
export type DraftOut = components['schemas']['DraftOut'];
export type FileTextIn = components['schemas']['FileTextIn'];
export type FindingOut = components['schemas']['FindingOut'];
export type FixIn = components['schemas']['FixIn'];
export type FixesIn = components['schemas']['FixesIn'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type JobsOut = components['schemas']['JobsOut'];
export type MarketInstallIn = components['schemas']['MarketInstallIn'];
export type MarketInstallReport = components['schemas']['MarketInstallReport'];
export type MarketInstalled = components['schemas']['MarketInstalled'];
export type MarketSkillOut = components['schemas']['MarketSkillOut'];
export type MarketSkipped = components['schemas']['MarketSkipped'];
export type MarketVersionOut = components['schemas']['MarketVersionOut'];
export type MeOut = components['schemas']['MeOut'];
export type ReasonIn = components['schemas']['ReasonIn'];
export type RevokeIn = components['schemas']['RevokeIn'];
export type RevokedSkill = components['schemas']['RevokedSkill'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SkillCatalogItem = components['schemas']['SkillCatalogItem'];
export type SkillDetailOut = components['schemas']['SkillDetailOut'];
export type SkillFile = components['schemas']['SkillFile'];
export type SkillListOut = components['schemas']['SkillListOut'];
export type SkillSummaryOut = components['schemas']['SkillSummaryOut'];
export type SkillVersionAdminOut = components['schemas']['SkillVersionAdminOut'];
export type SkillVersionBrief = components['schemas']['SkillVersionBrief'];
export type SkillVersionOut = components['schemas']['SkillVersionOut'];
export type SkillVersionRef = components['schemas']['SkillVersionRef'];
export type SkillVersionSummary = components['schemas']['SkillVersionSummary'];
export type SkillVersionsIn = components['schemas']['SkillVersionsIn'];
export type StatusChangeIn = components['schemas']['StatusChangeIn'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type UnfinishedOut = components['schemas']['UnfinishedOut'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
