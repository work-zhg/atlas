// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write teamflow

export interface paths {
    "/api/v1/teams": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    q?: string | null;
                    archived?: boolean;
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
                        "application/json": components["schemas"]["TeamPageOut"];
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
                    "application/json": components["schemas"]["TeamIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TeamOut"];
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
    "/api/v1/teams/{team_id}": {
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
                    team_id: string;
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
                        "application/json": components["schemas"]["TeamOut"];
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
                    team_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TeamPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TeamOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/teams/{team_id}/archive": {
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
                    team_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ArchiveIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TeamOut"];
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
    "/api/v1/teams/{team_id}/members": {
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
                    team_id: string;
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
                        "application/json": components["schemas"]["TeamMembersOut"];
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
                    team_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MembersIn"];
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
    "/api/v1/teams/{team_id}/members/{acl_id}": {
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
                    team_id: string;
                    acl_id: string;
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
                    team_id: string;
                    acl_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["LevelIn"];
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
    "/api/v1/teams/{team_id}/agents": {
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
                    team_id: string;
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
                        "application/json": components["schemas"]["AgentOut"][];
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
                    team_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AgentIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AgentOut"];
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
    "/api/v1/teams/{team_id}/agents/cards": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 团队的数字员工在 Agent 平台里现在的样子（技能、模型）：{数字员工 id: 卡片}。
         *
         *     我在 Agent 平台里看不到的、已经删了的不在里面。单独一个接口：要问 Agent 平台，不拖慢列表。
         */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    team_id: string;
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
                            [key: string]: components["schemas"]["AgentCardOut"];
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
    "/api/v1/teams/{team_id}/agents/candidates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    q?: string | null;
                };
                header?: never;
                path: {
                    team_id: string;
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
                        "application/json": components["schemas"]["AgentCandidateOut"][];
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
    "/api/v1/teams/{team_id}/agents/sync": {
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
                    team_id: string;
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
                        "application/json": components["schemas"]["AgentOut"][];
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
    "/api/v1/teams/{team_id}/agents/{agent_id}": {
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
                    team_id: string;
                    agent_id: string;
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
    "/api/v1/teams/{team_id}/channels": {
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
                    team_id: string;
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
                        "application/json": components["schemas"]["TeamChannelsOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    team_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ChannelsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TeamChannelsOut"];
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
    "/api/v1/teams/{team_id}/templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    archived?: boolean;
                };
                header?: never;
                path: {
                    team_id: string;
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
                        "application/json": components["schemas"]["TemplateCardOut"][];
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
                    team_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TemplateIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TemplateOut"];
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
    "/api/v1/templates/{template_id}": {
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
                    template_id: string;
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
                        "application/json": components["schemas"]["TemplateOut"];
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
                    template_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TemplatePatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TemplateOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/templates/{template_id}/draft": {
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
                    template_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DraftIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DraftSavedOut"];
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
    "/api/v1/templates/{template_id}/validate": {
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
                    template_id: string;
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
                        "application/json": components["schemas"]["ValidationOut"];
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
    "/api/v1/templates/{template_id}/publish": {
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
                    template_id: string;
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
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TemplatePublishedOut"];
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
    "/api/v1/templates/{template_id}/versions/{version_no}": {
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
                    template_id: string;
                    version_no: number;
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
                        "application/json": components["schemas"]["TemplateVersionOut"];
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
    "/api/v1/market": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    category?: string | null;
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
                        "application/json": components["schemas"]["MarketListingOut"];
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
                    "application/json": components["schemas"]["MarketIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MarketOut"];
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
    "/api/v1/market/{template_id}": {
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
                    template_id: string;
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
                        "application/json": components["schemas"]["MarketOut"];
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
    "/api/v1/market/{template_id}/draft": {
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
                    template_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MarketDraftIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MarketDraftSavedOut"];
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
    "/api/v1/market/{template_id}/publish": {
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
                    template_id: string;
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
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MarketPublishedOut"];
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
    "/api/v1/market/{template_id}/listing": {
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
                    template_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ListedIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MarketOut"];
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
    "/api/v1/teams/{team_id}/projects": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    archived?: boolean;
                };
                header?: never;
                path: {
                    team_id: string;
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
                        "application/json": components["schemas"]["ProjectRow"][];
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
                    team_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ProjectIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ProjectOut"];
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
    "/api/v1/projects/{project_id}": {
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
                    project_id: string;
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
                        "application/json": components["schemas"]["ProjectDetailOut"];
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
                    project_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ProjectPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ProjectOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/projects/{project_id}/templates": {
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
                    project_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["BindTemplateIn"];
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
    "/api/v1/projects/{project_id}/templates/{template_id}": {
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
                    project_id: string;
                    template_id: string;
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
    "/api/v1/projects/{project_id}/templates/{template_id}/roles/{role_key}": {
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
                    project_id: string;
                    template_id: string;
                    role_key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AssignIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RoleAssignedOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** @description 只改请求里给了的那一样：只给 members 就不动数字员工，只给 agent 就不动成员。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    project_id: string;
                    template_id: string;
                    role_key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AssignPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RoleAssignedOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/projects/{project_id}/launchable": {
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
                    project_id: string;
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
                        "application/json": components["schemas"]["TemplateOut"][];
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
    "/api/v1/people": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    q?: string | null;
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
    "/api/v1/depts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 本企业的部门，平铺；添加团队成员时按部门选。 */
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
                        "application/json": components["schemas"]["DeptOut"][];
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
    "/api/v1/people/names": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    ids?: string;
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
                        "application/json": {
                            [key: string]: components["schemas"]["NameOut"];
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
    "/api/v1/projects/{project_id}/processes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 一页流程：等我评审的排最前，其余按编号倒序。
         *
         *     mine = 只看和我有关的：我发起的、等我评审的、我担任执行角色的。
         */
        get: {
            parameters: {
                query?: {
                    status?: string | null;
                    q?: string | null;
                    template_id?: string | null;
                    mine?: boolean;
                    limit?: number;
                    offset?: number;
                };
                header?: never;
                path: {
                    project_id: string;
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
                        "application/json": components["schemas"]["ProcessPageOut"];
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
                    project_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["StartIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ProcessOut"];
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
    "/api/v1/processes/{process_id}": {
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
                    process_id: string;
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
                        "application/json": components["schemas"]["ProcessDetailOut"];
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
    "/api/v1/processes/{process_id}/nodes/{node_id}": {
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
                    process_id: string;
                    node_id: string;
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
                        "application/json": components["schemas"]["NodeDetailOut"];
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
    "/api/v1/processes/{process_id}/form": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 读表单：字段（定义 + value 存的值、input 接口写法、text 给人看的）、规则、进行中的节点还缺
         *     哪些（missing）、交过不能清空的（locked）；带了阶段再给这个阶段要填和能改的（stage）。
         */
        get: {
            parameters: {
                query?: {
                    node?: string | null;
                };
                header?: never;
                path: {
                    process_id: string;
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
                        "application/json": components["schemas"]["FormOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** @description 改表单：只交改了的字段，按字段合并；按表单规则查，有一条不过整次不改（422，details.violations）。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    process_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["FormIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["FormOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/processes/{process_id}/nodes/{node_id}/begin": {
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
                    process_id: string;
                    node_id: string;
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
                        "application/json": components["schemas"]["NodeOut"];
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
    "/api/v1/processes/{process_id}/nodes/{node_id}/submissions": {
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
                    process_id: string;
                    node_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SubmitIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ReviewOut"];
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
    "/api/v1/processes/{process_id}/nodes/{node_id}/votes": {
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
                    process_id: string;
                    node_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["VoteIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["NodeOut"];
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
    "/api/v1/processes/{process_id}/terminate": {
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
                    process_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TerminateIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ProcessOut"];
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
    "/api/v1/processes/{process_id}/events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    after?: number;
                    node?: string | null;
                    type?: string[] | null;
                };
                header?: never;
                path: {
                    process_id: string;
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
                        "application/json": components["schemas"]["EventOut"][];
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
    "/api/v1/processes/{process_id}/stream": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 本流程的实时事件（SSE）：有新事件（PROCESS_CHANGED，哪个副本写的都一样）就按游标从库里取；
         *     没有通知时每 15 秒自己取一次，顺便发心跳。鉴权完先还数据库连接。
         *
         *     ★ 本副本要停了就结束这条流：浏览器带着游标自己重连，落到别的副本。
         */
        get: {
            parameters: {
                query?: {
                    after?: number;
                };
                header?: never;
                path: {
                    process_id: string;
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
    "/api/v1/processes/{process_id}/space": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    dir?: string;
                };
                header?: never;
                path: {
                    process_id: string;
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
                        "application/json": components["schemas"]["SpaceOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query: {
                    path: string;
                };
                header?: never;
                path: {
                    process_id: string;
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
                        "application/json": components["schemas"]["UploadedOut"];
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
    "/api/v1/processes/{process_id}/space/download": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query: {
                    path: string;
                };
                header?: never;
                path: {
                    process_id: string;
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
    "/api/v1/todos": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    project_id?: string | null;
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
                        "application/json": components["schemas"]["TodoOut"][];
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
    "/api/v1/notifications": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 我的通知，最近改过的在前。unread（数字）是全部未读的条数，和翻到第几页无关。 */
        get: {
            parameters: {
                query?: {
                    unread?: boolean;
                    limit?: number;
                    /** @description 上一页的 next_cursor */
                    cursor?: string | null;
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
                        "application/json": components["schemas"]["NotificationPageOut"];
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
    "/api/v1/notifications/read": {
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
                    "application/json": components["schemas"]["ReadIn"];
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
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/me/channels": {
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
                        "application/json": {
                            [key: string]: string;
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
    "/api/v1/me/channels/{channel}": {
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
                    channel: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["BindAccountIn"];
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
                            [key: string]: string;
                        };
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
    "/api/v1/processes/{process_id}/nodes/{node_id}/messages": {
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
                    "Idempotency-Key"?: string | null;
                };
                path: {
                    process_id: string;
                    node_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MessageIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                202: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MessageSentOut"];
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
    "/api/v1/processes/{process_id}/nodes/{node_id}/takeover": {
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
                    process_id: string;
                    node_id: string;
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
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/processes/{process_id}/nodes/{node_id}/handback": {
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
                    process_id: string;
                    node_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["HandbackIn"];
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
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/jobs": {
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
        AgentCandidateOut: {
            atlas_agent_id: string;
            name: string;
            kind: string;
            model: string | null;
            description: string | null;
            skills: string[];
            available: boolean;
            added: boolean;
        };
        AgentCardOut: {
            atlas_agent_id: string;
            name: string;
            kind: string;
            model: string | null;
            description: string | null;
            skills: string[];
            available: boolean;
        };
        AgentIn: {
            atlas_agent_id: string;
        };
        AgentOut: {
            id: string;
            atlas_agent_id: string;
            name: string;
            kind: string | null;
            model: string | null;
            description: string | null;
            available: boolean;
            added_by: string;
            synced_at: string | null;
            stats: components["schemas"]["AgentStats"];
        };
        /** @description 一个数字员工在团队里：正在做的节点、完成的节点、平均几轮通过。 */
        AgentStats: {
            working: number;
            passed: number;
            avg_rounds: number | null;
        };
        ArchiveIn: {
            archived: boolean;
        };
        /** @enum {string} */
        ArchiveStatus: "active" | "archived";
        AssignIn: {
            members?: string[];
            agent?: string | null;
        };
        AssignPatch: {
            members?: string[] | null;
            agent?: string | null;
        };
        BindAccountIn: {
            account: string;
        };
        BindTemplateIn: {
            /** Format: uuid */
            template_id: string;
        };
        /** @description 项目绑定的一个模板：最新发布版、角色分配、配齐了没有。 */
        BindingOut: {
            template: components["schemas"]["TemplateOut"];
            version_no: number;
            structure: components["schemas"]["StructureOut"] | null;
            roles_of_template: {
                [key: string]: string;
            };
            exec_roles: string[];
            assignments: {
                [key: string]: components["schemas"]["RoleAssignmentOut"];
            };
            ready: boolean;
            missing: components["schemas"]["MissingRole"][];
            running: number;
        };
        /**
         * @description 市场的分类，左侧二级菜单按它分。
         * @enum {string}
         */
        Category: "rd" | "content" | "legal" | "data";
        ChannelsIn: {
            wecom?: boolean;
            dingtalk?: boolean;
            email_digest?: boolean;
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
        Decision: "approve" | "reject";
        DeptOut: {
            id: string;
            parent_id: string | null;
            name: string;
        };
        DraftIn: {
            structure: {
                [key: string]: unknown;
            };
            rev: number;
        };
        DraftSavedOut: {
            structure: components["schemas"]["StructureOut"];
            rev: number;
            errors: components["schemas"]["Issue"][];
            warnings: components["schemas"]["Issue"][];
        };
        EventOut: {
            seq: number;
            type: string;
            node_id: string | null;
            actor: string | null;
            data: {
                [key: string]: unknown;
            };
            at: string;
        };
        /** @description 一个字段：只写这个类型有的设置（TYPE_PROPS）。 */
        FieldOut: {
            key: string;
            label: string;
            type: components["schemas"]["FieldType"];
            help?: string;
            default?: unknown;
            max_length?: number;
            unit?: string;
            min?: number | null;
            max?: number | null;
            precision?: number;
            options?: string[];
            multiple?: boolean;
        };
        /** @enum {string} */
        FieldType: "text" | "textarea" | "number" | "date" | "select" | "multiselect" | "boolean" | "member" | "url" | "file";
        /** @description 表单定义：字段 + 规则。 */
        FormDef: {
            fields: components["schemas"]["FieldOut"][];
            rules: components["schemas"]["RuleOut"][];
        };
        FormFieldOut: {
            key: string;
            label: string;
            type: components["schemas"]["FieldType"];
            help?: string;
            default?: unknown;
            max_length?: number;
            unit?: string;
            min?: number | null;
            max?: number | null;
            precision?: number;
            options?: string[];
            multiple?: boolean;
            value: unknown;
            input: unknown;
            text: string | null;
        };
        FormIn: {
            changes: {
                [key: string]: unknown;
            };
            node?: string | null;
        };
        FormOut: {
            fields: components["schemas"]["FormFieldOut"][];
            rules: components["schemas"]["RuleOut"][];
            missing: {
                [key: string]: string[];
            };
            locked: {
                [key: string]: string;
            };
            stage: components["schemas"]["FormStageOut"] | null;
        };
        FormStageOut: components["schemas"]["StartFormStage"] | components["schemas"]["NodeFormStage"];
        /** @enum {string} */
        GrantLevel: "READ" | "WRITE" | "OWNER";
        /** @description 一条授权（可以是人或部门）：改级别、移除按它的 id。 */
        GrantOut: {
            id: string;
            subject: components["schemas"]["GrantSubject"];
            permission: components["schemas"]["GrantLevel"];
            include_sub: boolean;
        };
        GrantSubject: {
            type: components["schemas"]["SubjectType"];
            id: string;
            name: string;
        };
        HandbackIn: {
            note?: string;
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
        /** @enum {string} */
        InstructionKind: "kickoff" | "revise" | "human" | "handback";
        InstructionOut: {
            id: string;
            kind: components["schemas"]["InstructionKind"];
            round: number;
            author: string | null;
            note: string | null;
            status: components["schemas"]["InstructionStatus"];
            run_id: string | null;
            sent_at: string | null;
            last_error: string | null;
            created_at: string;
        };
        /** @enum {string} */
        InstructionStatus: "queued" | "sent" | "cancelled";
        /** @description 发布校验查出的一个问题。 */
        Issue: {
            level: components["schemas"]["IssueLevel"];
            message: string;
            node: string | null;
            field: string | null;
            form_field?: string | null;
        };
        /** @enum {string} */
        IssueLevel: "error" | "warn";
        JobsOut: {
            /** @description 回应这个请求的实例 */
            instance: string;
            /** @description 回应这个请求的实例上的情况 */
            jobs: components["schemas"]["InstanceJobOut"][];
            /** @description 全部实例，含回应这个请求的 */
            instances: components["schemas"]["InstanceOut"][];
        };
        LevelIn: {
            level: components["schemas"]["GrantLevel"];
        };
        /** @enum {string} */
        LevelName: "NONE" | "READ" | "WRITE" | "OWNER";
        ListedIn: {
            listed: boolean;
        };
        MarketDraftIn: {
            structure?: {
                [key: string]: unknown;
            } | null;
            name?: string | null;
            category?: components["schemas"]["Category"] | null;
            description?: string | null;
            who?: string | null;
            icon?: string | null;
            color?: string | null;
        };
        MarketDraftSavedOut: {
            id: string;
            name: string;
            category: components["schemas"]["Category"];
            category_name: string;
            description: string;
            who: string | null;
            icon: string | null;
            color: string | null;
            status: components["schemas"]["MarketStatus"];
            latest_version: number;
            tenants?: number;
            copies?: number;
            version?: number;
            draft?: components["schemas"]["StructureOut"];
            published_at?: string;
            structure?: components["schemas"]["StructureOut"];
            errors: components["schemas"]["Issue"][];
            warnings: components["schemas"]["Issue"][];
        };
        MarketIn: {
            name: string;
            category: components["schemas"]["Category"];
        };
        /** @enum {string} */
        MarketLevel: "maintain" | "view";
        MarketListingOut: {
            maintainer: boolean;
            items: components["schemas"]["MarketOut"][];
        };
        MarketOut: {
            id: string;
            name: string;
            category: components["schemas"]["Category"];
            category_name: string;
            description: string;
            who: string | null;
            icon: string | null;
            color: string | null;
            status: components["schemas"]["MarketStatus"];
            latest_version: number;
            tenants?: number;
            copies?: number;
            version?: number;
            draft?: components["schemas"]["StructureOut"];
            published_at?: string;
            structure?: components["schemas"]["StructureOut"];
        };
        MarketPublishedOut: {
            id: string;
            version: number;
        };
        /** @enum {string} */
        MarketStatus: "draft" | "listed" | "unlisted";
        MeOut: {
            id: string;
            name: string;
            tenant_id: string;
            operations: string[];
            all_teams_level: components["schemas"]["LevelName"];
            market: components["schemas"]["MarketLevel"];
        };
        MembersIn: {
            subjects: components["schemas"]["Subject"][];
            level?: components["schemas"]["GrantLevel"];
        };
        MessageIn: {
            content: {
                [key: string]: unknown;
            }[];
            idempotency_key?: string | null;
        };
        MessageSentOut: {
            run_id: string;
        };
        MissingRole: {
            role: string;
            what: components["schemas"]["MissingWhat"];
        };
        /** @enum {string} */
        MissingWhat: "no_member" | "no_agent" | "not_published";
        NameOut: {
            id: string;
            name: string;
            account: string | null;
        };
        NodeDetailOut: {
            id: string;
            name: string;
            exec_role: string;
            status: components["schemas"]["NodeStatus"];
            round: number;
            atlas_agent_id: string | null;
            started_at: string | null;
            passed_at: string | null;
            process: components["schemas"]["ProcessOut"];
            executors: string[];
            i_am_executor: boolean;
            session: components["schemas"]["SessionOut"];
            submissions: components["schemas"]["SubmissionOut"][];
            reviews: components["schemas"]["ReviewWithFilesOut"][];
            instructions: components["schemas"]["InstructionOut"][];
        };
        NodeFormStage: {
            /** @constant */
            stage: "node";
            node: string;
            required: string[];
            editable: string[] | null;
        };
        NodeOut: {
            id: string;
            name: string;
            exec_role: string;
            status: components["schemas"]["NodeStatus"];
            round: number;
            atlas_agent_id: string | null;
            started_at: string | null;
            passed_at: string | null;
        };
        NodeRuleOut: {
            /** @constant */
            stage: "node";
            node: string;
            type: string;
            fields: string[];
        };
        NodeSpec: {
            name: string;
            instructions: string;
            exec_role: string;
            admit: components["schemas"]["ReviewSpec"] | null;
            exit: components["schemas"]["ReviewSpec"];
        };
        /** @enum {string} */
        NodeStatus: "pending" | "working" | "exit_review" | "exited" | "admit_review" | "passed" | "returned";
        NodeStep: {
            /** @constant */
            type: "node";
            id: string;
        };
        NotificationOut: {
            id: string;
            text: string;
            link: string;
            read: boolean;
            at: string;
        };
        NotificationPageOut: {
            unread: number;
            items: components["schemas"]["NotificationOut"][];
            next_cursor: string | null;
        };
        OpenReviewOut: {
            stage: components["schemas"]["ReviewStage"];
            reviewers: string[];
            i_can_vote: boolean;
        };
        ParallelStep: {
            /** @constant */
            type: "parallel";
            tracks: components["schemas"]["Track"][];
        };
        PersonOut: {
            id: string;
            name: string;
            account: string;
        };
        ProcessDetailOut: {
            id: string;
            no: number;
            code: string;
            title: string;
            team_id: string;
            project_id: string;
            template_id: string;
            template_version_id: string;
            space_id: string;
            status: components["schemas"]["ProcessStatus"];
            started_by: string;
            started_at: string;
            finished_at: string | null;
            structure: components["schemas"]["StructureOut"];
            nodes: components["schemas"]["ProcessNodeOut"][];
            roles: {
                [key: string]: string[];
            };
            can_run: boolean;
            can_terminate: boolean;
            materials_dir: string;
        };
        ProcessNodeOut: {
            id: string;
            name: string;
            exec_role: string;
            status: components["schemas"]["NodeStatus"];
            round: number;
            atlas_agent_id: string | null;
            started_at: string | null;
            passed_at: string | null;
            executors: string[];
            i_am_executor: boolean;
            session: components["schemas"]["SessionOut"];
            open_review: components["schemas"]["OpenReviewOut"] | null;
            latest_submission: components["schemas"]["SubmissionOut"] | null;
        };
        ProcessOut: {
            id: string;
            no: number;
            code: string;
            title: string;
            team_id: string;
            project_id: string;
            template_id: string;
            template_version_id: string;
            space_id: string;
            status: components["schemas"]["ProcessStatus"];
            started_by: string;
            started_at: string;
            finished_at: string | null;
        };
        ProcessPageOut: {
            data: components["schemas"]["ProcessRow"][];
            total: number;
        };
        ProcessRow: {
            id: string;
            no: number;
            code: string;
            title: string;
            team_id: string;
            project_id: string;
            template_id: string;
            template_version_id: string;
            space_id: string;
            status: components["schemas"]["ProcessStatus"];
            started_by: string;
            started_at: string;
            finished_at: string | null;
            nodes: components["schemas"]["StepBrief"][];
            todos: components["schemas"]["WaitingStep"][];
            updated_at: string | null;
        };
        /** @enum {string} */
        ProcessStatus: "running" | "completed" | "terminated";
        ProjectDetailOut: {
            id: string;
            team_id: string;
            name: string;
            description: string | null;
            status: components["schemas"]["ArchiveStatus"];
            version: number;
            created_at: string;
            bindings: components["schemas"]["BindingOut"][];
        };
        ProjectIn: {
            name: string;
            description?: string | null;
        };
        ProjectOut: {
            id: string;
            team_id: string;
            name: string;
            description: string | null;
            status: components["schemas"]["ArchiveStatus"];
            version: number;
            created_at: string;
        };
        ProjectPatch: {
            name?: string | null;
            description?: string | null;
            archived?: boolean | null;
        };
        ProjectRow: {
            id: string;
            team_id: string;
            name: string;
            description: string | null;
            status: components["schemas"]["ArchiveStatus"];
            version: number;
            created_at: string;
            running: number;
            todos: number;
        };
        PublishIn: {
            note?: string | null;
        };
        ReadIn: {
            ids?: string[] | null;
        };
        ReviewOut: {
            id: string;
            stage: components["schemas"]["ReviewStage"];
            round: number;
            roles: string[];
            rule: components["schemas"]["ReviewRule"];
            reviewers: string[];
            submissions: string[];
            status: components["schemas"]["ReviewStatus"];
            opened_at: string;
            closed_at: string | null;
            votes: components["schemas"]["VoteOut"][];
        };
        /** @enum {string} */
        ReviewRule: "any" | "all";
        /** @description 一次评审：哪些角色审、怎么算过。 */
        ReviewSpec: {
            roles: string[];
            rule: components["schemas"]["ReviewRule"];
        };
        /** @enum {string} */
        ReviewStage: "exit" | "admit";
        /** @enum {string} */
        ReviewStatus: "open" | "approved" | "rejected" | "cancelled";
        ReviewWithFilesOut: {
            id: string;
            stage: components["schemas"]["ReviewStage"];
            round: number;
            roles: string[];
            rule: components["schemas"]["ReviewRule"];
            reviewers: string[];
            submissions: string[];
            status: components["schemas"]["ReviewStatus"];
            opened_at: string;
            closed_at: string | null;
            votes: components["schemas"]["VoteOut"][];
            files: string[];
        };
        RoleAssignedOut: {
            ok: boolean;
            warnings: string[];
        };
        RoleAssignmentOut: {
            members: string[];
            agent: string | null;
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        RuleOut: components["schemas"]["StartRuleOut"] | components["schemas"]["NodeRuleOut"];
        SessionOut: {
            thread_id: string | null;
            atlas_agent_id: string | null;
            state: components["schemas"]["SessionState"] | null;
            taken_by: string | null;
            last_run_id: string | null;
            can_send: boolean;
        };
        /** @enum {string} */
        SessionState: "active" | "taken_over" | "frozen" | "stopped";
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
        SpaceEntryOut: {
            path: string;
            name: string;
            is_dir: boolean;
            size: number | null;
            modified_at: string | null;
            node: string | null;
            uploaded_by: string | null;
        };
        SpaceOut: {
            dir: string;
            truncated: boolean;
            upload_max_bytes: number;
            entries: components["schemas"]["SpaceEntryOut"][];
        };
        StartFormStage: {
            /** @constant */
            stage: "start";
            required: string[];
            editable: string[] | null;
        };
        StartIn: {
            /** Format: uuid */
            template_id: string;
            title: string;
            form?: {
                [key: string]: unknown;
            };
        };
        StartRuleOut: {
            /** @constant */
            stage: "start";
            type: string;
            fields: string[];
        };
        Step: components["schemas"]["NodeStep"] | components["schemas"]["ParallelStep"];
        StepBrief: {
            id: string;
            name: string;
            status: components["schemas"]["NodeStatus"];
            round: number;
            executors: string[];
            atlas_agent_id: string | null;
        };
        /** @description 一份流程结构，形状见文件开头。 */
        StructureOut: {
            roles: {
                [key: string]: string;
            };
            flow: components["schemas"]["Step"][];
            nodes: {
                [key: string]: components["schemas"]["NodeSpec"];
            };
            form?: components["schemas"]["FormDef"];
        };
        Subject: {
            type?: components["schemas"]["SubjectType"];
            id: string;
            include_sub?: boolean;
            level?: components["schemas"]["GrantLevel"];
        };
        /** @enum {string} */
        SubjectType: "USER" | "DEPT";
        SubmissionOut: {
            id: string;
            round: number;
            paths: string[];
            submitted_by: string;
            submitted_at: string;
        };
        SubmitIn: {
            paths: string[];
        };
        /** @description 团队的通知往哪些渠道发。 */
        TeamChannelsOut: {
            wecom: boolean;
            dingtalk: boolean;
            email_digest: boolean;
        };
        TeamIn: {
            name: string;
            description?: string | null;
            members?: components["schemas"]["Subject"][];
        };
        TeamMemberOut: {
            id: string;
            name: string;
            account: string;
            level: components["schemas"]["GrantLevel"];
        };
        TeamMembersOut: {
            grants: components["schemas"]["GrantOut"][];
            members: components["schemas"]["TeamMemberOut"][];
        };
        TeamOut: {
            id: string;
            name: string;
            description: string | null;
            status: components["schemas"]["ArchiveStatus"];
            version: number;
            my_level: components["schemas"]["LevelName"] | null;
            created_at: string;
        };
        TeamPageOut: {
            data: components["schemas"]["TeamOut"][];
            total: number;
        };
        TeamPatch: {
            name?: string | null;
            description?: string | null;
            version?: number | null;
        };
        TemplateCardOut: {
            id: string;
            team_id: string;
            name: string;
            description: string | null;
            icon: string | null;
            status: components["schemas"]["ArchiveStatus"];
            latest_version_no: number;
            origin: components["schemas"]["TemplateOrigin"] | null;
            updated_at: string;
            versions?: components["schemas"]["TemplateVersionBrief"][];
            draft?: components["schemas"]["TemplateDraftOut"];
            summary: components["schemas"]["TemplateSummary"];
        };
        TemplateDraftOut: {
            structure: components["schemas"]["StructureOut"];
            rev: number;
            base_version_no: number;
            editor: string | null;
            updated_at: string;
            changed: boolean;
        };
        TemplateIn: {
            name?: string | null;
            market_template_id?: string | null;
        };
        TemplateOrigin: {
            market_template_id: string;
            version: number;
        };
        TemplateOut: {
            id: string;
            team_id: string;
            name: string;
            description: string | null;
            icon: string | null;
            status: components["schemas"]["ArchiveStatus"];
            latest_version_no: number;
            origin: components["schemas"]["TemplateOrigin"] | null;
            updated_at: string;
            versions?: components["schemas"]["TemplateVersionBrief"][];
            draft?: components["schemas"]["TemplateDraftOut"];
        };
        TemplatePatch: {
            name?: string | null;
            description?: string | null;
            icon?: string | null;
            archived?: boolean | null;
        };
        TemplatePublishedOut: {
            id: string;
            version_no: number;
        };
        /** @description 卡片上的概要：按最新发布版，没发布过的按草稿。 */
        TemplateSummary: {
            steps: string[];
            has_form: boolean;
            projects: string[];
        };
        TemplateVersionBrief: {
            id: string;
            version_no: number;
            note: string | null;
            published_by: string;
            published_at: string;
        };
        TemplateVersionOut: {
            id: string;
            version_no: number;
            structure: components["schemas"]["StructureOut"];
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
        TerminateIn: {
            reason?: string | null;
        };
        TodoOut: {
            kind: components["schemas"]["ReviewStage"];
            process_id: string;
            process_code: string;
            process_title: string;
            project_id: string;
            team_id: string;
            node_id: string;
            node_name: string;
            since: string;
        };
        Track: {
            nodes: string[];
        };
        UploadedOut: {
            path: string;
            size: number;
        };
        ValidationOut: {
            errors: components["schemas"]["Issue"][];
            warnings: components["schemas"]["Issue"][];
        };
        VoteIn: {
            decision: components["schemas"]["Decision"];
            comment?: string | null;
            return_to?: string | null;
        };
        VoteOut: {
            reviewer: string;
            decision: components["schemas"]["Decision"];
            comment: string | null;
            return_to: string | null;
            at: string;
        };
        WaitingStep: {
            node_id: string;
            kind: components["schemas"]["ReviewStage"];
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AgentCandidateOut = components['schemas']['AgentCandidateOut'];
export type AgentCardOut = components['schemas']['AgentCardOut'];
export type AgentIn = components['schemas']['AgentIn'];
export type AgentOut = components['schemas']['AgentOut'];
export type AgentStats = components['schemas']['AgentStats'];
export type ArchiveIn = components['schemas']['ArchiveIn'];
export type ArchiveStatus = components['schemas']['ArchiveStatus'];
export type AssignIn = components['schemas']['AssignIn'];
export type AssignPatch = components['schemas']['AssignPatch'];
export type BindAccountIn = components['schemas']['BindAccountIn'];
export type BindTemplateIn = components['schemas']['BindTemplateIn'];
export type BindingOut = components['schemas']['BindingOut'];
export type Category = components['schemas']['Category'];
export type ChannelsIn = components['schemas']['ChannelsIn'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type Decision = components['schemas']['Decision'];
export type DeptOut = components['schemas']['DeptOut'];
export type DraftIn = components['schemas']['DraftIn'];
export type DraftSavedOut = components['schemas']['DraftSavedOut'];
export type EventOut = components['schemas']['EventOut'];
export type FieldOut = components['schemas']['FieldOut'];
export type FieldType = components['schemas']['FieldType'];
export type FormDef = components['schemas']['FormDef'];
export type FormFieldOut = components['schemas']['FormFieldOut'];
export type FormIn = components['schemas']['FormIn'];
export type FormOut = components['schemas']['FormOut'];
export type FormStageOut = components['schemas']['FormStageOut'];
export type GrantLevel = components['schemas']['GrantLevel'];
export type GrantOut = components['schemas']['GrantOut'];
export type GrantSubject = components['schemas']['GrantSubject'];
export type HandbackIn = components['schemas']['HandbackIn'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type InstructionKind = components['schemas']['InstructionKind'];
export type InstructionOut = components['schemas']['InstructionOut'];
export type InstructionStatus = components['schemas']['InstructionStatus'];
export type Issue = components['schemas']['Issue'];
export type IssueLevel = components['schemas']['IssueLevel'];
export type JobsOut = components['schemas']['JobsOut'];
export type LevelIn = components['schemas']['LevelIn'];
export type LevelName = components['schemas']['LevelName'];
export type ListedIn = components['schemas']['ListedIn'];
export type MarketDraftIn = components['schemas']['MarketDraftIn'];
export type MarketDraftSavedOut = components['schemas']['MarketDraftSavedOut'];
export type MarketIn = components['schemas']['MarketIn'];
export type MarketLevel = components['schemas']['MarketLevel'];
export type MarketListingOut = components['schemas']['MarketListingOut'];
export type MarketOut = components['schemas']['MarketOut'];
export type MarketPublishedOut = components['schemas']['MarketPublishedOut'];
export type MarketStatus = components['schemas']['MarketStatus'];
export type MeOut = components['schemas']['MeOut'];
export type MembersIn = components['schemas']['MembersIn'];
export type MessageIn = components['schemas']['MessageIn'];
export type MessageSentOut = components['schemas']['MessageSentOut'];
export type MissingRole = components['schemas']['MissingRole'];
export type MissingWhat = components['schemas']['MissingWhat'];
export type NameOut = components['schemas']['NameOut'];
export type NodeDetailOut = components['schemas']['NodeDetailOut'];
export type NodeFormStage = components['schemas']['NodeFormStage'];
export type NodeOut = components['schemas']['NodeOut'];
export type NodeRuleOut = components['schemas']['NodeRuleOut'];
export type NodeSpec = components['schemas']['NodeSpec'];
export type NodeStatus = components['schemas']['NodeStatus'];
export type NodeStep = components['schemas']['NodeStep'];
export type NotificationOut = components['schemas']['NotificationOut'];
export type NotificationPageOut = components['schemas']['NotificationPageOut'];
export type OpenReviewOut = components['schemas']['OpenReviewOut'];
export type ParallelStep = components['schemas']['ParallelStep'];
export type PersonOut = components['schemas']['PersonOut'];
export type ProcessDetailOut = components['schemas']['ProcessDetailOut'];
export type ProcessNodeOut = components['schemas']['ProcessNodeOut'];
export type ProcessOut = components['schemas']['ProcessOut'];
export type ProcessPageOut = components['schemas']['ProcessPageOut'];
export type ProcessRow = components['schemas']['ProcessRow'];
export type ProcessStatus = components['schemas']['ProcessStatus'];
export type ProjectDetailOut = components['schemas']['ProjectDetailOut'];
export type ProjectIn = components['schemas']['ProjectIn'];
export type ProjectOut = components['schemas']['ProjectOut'];
export type ProjectPatch = components['schemas']['ProjectPatch'];
export type ProjectRow = components['schemas']['ProjectRow'];
export type PublishIn = components['schemas']['PublishIn'];
export type ReadIn = components['schemas']['ReadIn'];
export type ReviewOut = components['schemas']['ReviewOut'];
export type ReviewRule = components['schemas']['ReviewRule'];
export type ReviewSpec = components['schemas']['ReviewSpec'];
export type ReviewStage = components['schemas']['ReviewStage'];
export type ReviewStatus = components['schemas']['ReviewStatus'];
export type ReviewWithFilesOut = components['schemas']['ReviewWithFilesOut'];
export type RoleAssignedOut = components['schemas']['RoleAssignedOut'];
export type RoleAssignmentOut = components['schemas']['RoleAssignmentOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RuleOut = components['schemas']['RuleOut'];
export type SessionOut = components['schemas']['SessionOut'];
export type SessionState = components['schemas']['SessionState'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SpaceEntryOut = components['schemas']['SpaceEntryOut'];
export type SpaceOut = components['schemas']['SpaceOut'];
export type StartFormStage = components['schemas']['StartFormStage'];
export type StartIn = components['schemas']['StartIn'];
export type StartRuleOut = components['schemas']['StartRuleOut'];
export type Step = components['schemas']['Step'];
export type StepBrief = components['schemas']['StepBrief'];
export type StructureOut = components['schemas']['StructureOut'];
export type Subject = components['schemas']['Subject'];
export type SubjectType = components['schemas']['SubjectType'];
export type SubmissionOut = components['schemas']['SubmissionOut'];
export type SubmitIn = components['schemas']['SubmitIn'];
export type TeamChannelsOut = components['schemas']['TeamChannelsOut'];
export type TeamIn = components['schemas']['TeamIn'];
export type TeamMemberOut = components['schemas']['TeamMemberOut'];
export type TeamMembersOut = components['schemas']['TeamMembersOut'];
export type TeamOut = components['schemas']['TeamOut'];
export type TeamPageOut = components['schemas']['TeamPageOut'];
export type TeamPatch = components['schemas']['TeamPatch'];
export type TemplateCardOut = components['schemas']['TemplateCardOut'];
export type TemplateDraftOut = components['schemas']['TemplateDraftOut'];
export type TemplateIn = components['schemas']['TemplateIn'];
export type TemplateOrigin = components['schemas']['TemplateOrigin'];
export type TemplateOut = components['schemas']['TemplateOut'];
export type TemplatePatch = components['schemas']['TemplatePatch'];
export type TemplatePublishedOut = components['schemas']['TemplatePublishedOut'];
export type TemplateSummary = components['schemas']['TemplateSummary'];
export type TemplateVersionBrief = components['schemas']['TemplateVersionBrief'];
export type TemplateVersionOut = components['schemas']['TemplateVersionOut'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type TerminateIn = components['schemas']['TerminateIn'];
export type TodoOut = components['schemas']['TodoOut'];
export type Track = components['schemas']['Track'];
export type UploadedOut = components['schemas']['UploadedOut'];
export type ValidationOut = components['schemas']['ValidationOut'];
export type VoteIn = components['schemas']['VoteIn'];
export type VoteOut = components['schemas']['VoteOut'];
export type WaitingStep = components['schemas']['WaitingStep'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
