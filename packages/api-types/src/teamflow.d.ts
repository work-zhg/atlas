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
                    "application/json": components["schemas"]["TemplatePublishIn"];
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
    "/api/v1/outlines/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 按关键词找我能看的团队、项目、模板，和流程市场里的模板；不写关键词只列我的团队。 */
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
                        "application/json": components["schemas"]["SearchOut"];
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
    "/api/v1/outlines/template": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 读一份模板的草稿，全部写名称；template 是模板名称或编排页的链接。 */
        get: {
            parameters: {
                query: {
                    template: string;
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
                        "application/json": components["schemas"]["TemplateOutlineOut"];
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
                    "application/json": components["schemas"]["TemplateEditIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TemplateChangedOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/outlines/templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 新建模板并一次写好内容，存成草稿；或从流程市场拷贝一份。
         *
         *     同一段对话里已经建过同名的，返回那一份。
         */
        post: {
            parameters: {
                query?: never;
                header?: {
                    "X-Thread-Id"?: string | null;
                };
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TemplateNewIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TemplateCreatedOut"];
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
    "/api/v1/outlines/template/publish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 发布草稿。只发布 rev 那一版；还有错误、草稿又被改过就不发布，写明原因。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TemplateReleaseIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TemplateReleasedOut"];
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
    "/api/v1/outlines/project": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 读一个项目：用着哪些模板，每个角色配了谁、还缺什么，发起要填什么，可以选谁。 */
        get: {
            parameters: {
                query: {
                    project: string;
                    team?: string | null;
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
                        "application/json": components["schemas"]["ProjectOutlineOut"];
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
    "/api/v1/outlines/project/roles": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 让项目用上这个模板，并给几个角色配人；有一个不行就整次不改。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ProjectStaffIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ProjectConfiguredOut"];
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
    "/api/v1/outlines/processes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 发起流程。同一段对话里，同项目、同模板、同标题的已经发起过，返回那一条。 */
        post: {
            parameters: {
                query?: never;
                header?: {
                    "X-Thread-Id"?: string | null;
                };
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["FlowStartIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["FlowStartedOut"];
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
        /** @enum {string} */
        Ability: "configure" | "start";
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
        AgentChoiceOut: {
            name: string;
            description: string | null;
            skills: string[];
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
        /** @description 项目里用着的一个模板。ready 才能发起，missing 是还缺什么。 */
        BoundOut: {
            template: string;
            version_no: number;
            ready: boolean;
            missing: components["schemas"]["MissingRoleOut"][];
            roles: components["schemas"]["RoleStaffOut"][];
            form: components["schemas"]["StartFieldOut"][];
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
        /** @description 表单的一个字段。改已有的字段只写要改的几项，按 name 找到它。 */
        FieldIn: {
            name: string;
            new_name?: string | null;
            type?: components["schemas"]["FieldType"] | null;
            help?: string | null;
            options?: string[] | null;
            unit?: string | null;
            min?: number | null;
            max?: number | null;
            precision?: number | null;
            max_length?: number | null;
            multiple?: boolean | null;
            default?: unknown;
            required_at?: string[] | null;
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
        /** @description 表单的一个字段。required_at 是在哪几步之前必须填好。 */
        FieldOutlineOut: {
            name: string;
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
            required_at: string[];
        };
        /** @enum {string} */
        FieldType: "text" | "textarea" | "number" | "date" | "select" | "multiselect" | "boolean" | "member" | "url" | "file";
        /** @description 第一步：要由 members 里的人在流程页点「开始」。 */
        FirstStepOut: {
            step: string;
            role: string;
            members: string[];
        };
        FlowStartIn: {
            project: string;
            template: string;
            title: string;
            team?: string | null;
            form?: {
                [key: string]: unknown;
            };
        };
        /** @description 发起的流程。already 表示这段对话里已经发起过，返回的是原来那一条。 */
        FlowStartedOut: {
            code: string;
            title: string;
            already: boolean;
            status: components["schemas"]["ProcessStatus"];
            first_steps: components["schemas"]["FirstStepOut"][];
            upload_after_start: string[];
            link: string | null;
        };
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
        MarketFoundOut: {
            name: string;
            category: string;
            description: string;
            who: string | null;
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
        MissingRoleOut: {
            role: string;
            needs: components["schemas"]["MissingWhat"];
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
        /** @enum {string} */
        NotPublished: "draft_changed" | "has_errors";
        /** @constant */
        NotSaved: "draft_changed";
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
        PersonNameOut: {
            name: string;
            account: string;
        };
        PersonOut: {
            id: string;
            name: string;
            account: string;
        };
        /** @description 完整顺序里的一个位置。 */
        PlaceIn: {
            step: string;
            track?: string | null;
        };
        ProblemOut: {
            level: components["schemas"]["IssueLevel"];
            step?: string;
            field?: string;
            message: string;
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
        /** @description 配好以后的样子。warnings 是配好了但还有要处理的事。 */
        ProjectConfiguredOut: {
            project: string;
            created: boolean;
            template: components["schemas"]["BoundOut"];
            warnings: string[];
            link: string | null;
        };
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
        ProjectFoundOut: {
            name: string;
            team: string;
            description: string | null;
            templates: string[];
            link: string | null;
        };
        /** @description 用着这个模板的一个项目。missing 是按草稿发布以后，它还要配哪些角色。 */
        ProjectImpactOut: {
            project: string;
            missing: components["schemas"]["MissingRoleOut"][];
            link: string | null;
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
        /** @description 一个项目：用着哪些模板，可以选的人和数字员工。 */
        ProjectOutlineOut: {
            name: string;
            team: string;
            description: string | null;
            can: components["schemas"]["Ability"][];
            templates: components["schemas"]["BoundOut"][];
            other_templates: string[];
            members: components["schemas"]["PersonNameOut"][];
            agents: components["schemas"]["AgentChoiceOut"][];
            link: string | null;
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
        ProjectStaffIn: {
            project: string;
            template: string;
            roles?: components["schemas"]["RoleIn"][];
            create_project?: boolean;
            description?: string | null;
        };
        PublishIn: {
            note?: string | null;
        };
        ReadIn: {
            ids?: string[] | null;
        };
        RenameIn: {
            name: string;
            new_name: string;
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
        /** @description 一个角色配谁：成员和数字员工只写要改的，没写的不变。 */
        RoleIn: {
            role: string;
            members?: string[] | null;
            agent?: string | null;
        };
        /** @description 一个角色现在是谁。needs_agent 表示它要执行步骤，除了成员还要一个数字员工。 */
        RoleStaffOut: {
            role: string;
            needs_agent: boolean;
            members: string[];
            agent: string | null;
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        RuleOut: components["schemas"]["StartRuleOut"] | components["schemas"]["NodeRuleOut"];
        /** @description 查找的结果。more 里是没列全的类别，换更具体的关键词再找。 */
        SearchOut: {
            teams: components["schemas"]["TeamFoundOut"][];
            templates: components["schemas"]["TemplateFoundOut"][];
            projects: components["schemas"]["ProjectFoundOut"][];
            market: components["schemas"]["MarketFoundOut"][];
            more?: string[];
        };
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
        StageFieldsOut: {
            step: string;
            fields: string[];
        };
        /** @description 发起时要填的一个字段。 */
        StartFieldOut: {
            name: string;
            type: components["schemas"]["FieldType"];
            required: boolean;
            help?: string;
            options?: string[];
            unit?: string;
            default?: unknown;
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
        /** @description 一个步骤。改已有的步骤只写要改的几项，按 name 找到它。 */
        StepIn: {
            name: string;
            new_name?: string | null;
            role?: string | null;
            instructions?: string | null;
            reviewers?: string[] | null;
            review_rule?: components["schemas"]["ReviewRule"] | null;
            entry_reviewers?: string[] | null;
            entry_rule?: components["schemas"]["ReviewRule"] | null;
            track?: string | null;
        };
        /** @description 一个步骤。track 是「第几组-第几条线」，同一组里不同的线同时进行；没有 track 的按先后做。 */
        StepOut: {
            name: string;
            track?: string;
            role: string;
            instructions: string;
            reviewers: string[];
            review_rule: components["schemas"]["ReviewRule"];
            entry_reviewers?: string[];
            entry_rule?: components["schemas"]["ReviewRule"];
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
        /** @description 一个团队：能在里面做什么，管理员是谁。 */
        TeamFoundOut: {
            name: string;
            description: string | null;
            can: components["schemas"]["Ability"][];
            admins: string[];
            link: string | null;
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
        /** @description 没有保存时 reason 写原因，内容是最新的草稿。 */
        TemplateChangedOut: {
            steps: components["schemas"]["StepOut"][];
            fields: components["schemas"]["FieldOutlineOut"][];
            editable_only?: components["schemas"]["StageFieldsOut"][];
            unused_roles?: string[];
            name: string;
            team: string;
            description: string | null;
            can: components["schemas"]["Ability"][];
            rev: number;
            version_no: number;
            unpublished_changes: boolean;
            problems: components["schemas"]["ProblemOut"][];
            projects: components["schemas"]["ProjectImpactOut"][];
            link: string | null;
            saved: boolean;
            reason?: components["schemas"]["NotSaved"];
            removed_steps?: string[];
            removed_roles?: string[];
        };
        /** @description already 表示这段对话里已经建过，返回的是原来那一份。 */
        TemplateCreatedOut: {
            steps: components["schemas"]["StepOut"][];
            fields: components["schemas"]["FieldOutlineOut"][];
            editable_only?: components["schemas"]["StageFieldsOut"][];
            unused_roles?: string[];
            name: string;
            team: string;
            description: string | null;
            can: components["schemas"]["Ability"][];
            rev: number;
            version_no: number;
            unpublished_changes: boolean;
            problems: components["schemas"]["ProblemOut"][];
            projects: components["schemas"]["ProjectImpactOut"][];
            link: string | null;
            already: boolean;
        };
        TemplateDraftOut: {
            structure: components["schemas"]["StructureOut"];
            rev: number;
            base_version_no: number;
            editor: string | null;
            updated_at: string;
            changed: boolean;
        };
        TemplateEditIn: {
            steps?: components["schemas"]["StepIn"][];
            order?: components["schemas"]["PlaceIn"][] | null;
            fields?: components["schemas"]["FieldIn"][];
            remove_fields?: string[];
            rename_roles?: components["schemas"]["RenameIn"][];
            template: string;
            rev: number;
            name?: string | null;
            description?: string | null;
        };
        /** @description 一份流程模板。version_no 是最新发布的版本，0 是还没发布过。 */
        TemplateFoundOut: {
            name: string;
            team: string;
            description: string | null;
            version_no: number;
            steps: string[];
            projects: string[];
            link: string | null;
        };
        TemplateIn: {
            name?: string | null;
            market_template_id?: string | null;
        };
        TemplateNewIn: {
            team: string;
            name?: string | null;
            description?: string | null;
            from_market?: string | null;
            steps?: components["schemas"]["StepIn"][];
            fields?: components["schemas"]["FieldIn"][];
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
        /** @description 一份流程模板的草稿。rev 是草稿第几版，改和发布时要带上。 */
        TemplateOutlineOut: {
            steps: components["schemas"]["StepOut"][];
            fields: components["schemas"]["FieldOutlineOut"][];
            editable_only?: components["schemas"]["StageFieldsOut"][];
            unused_roles?: string[];
            name: string;
            team: string;
            description: string | null;
            can: components["schemas"]["Ability"][];
            rev: number;
            version_no: number;
            unpublished_changes: boolean;
            problems: components["schemas"]["ProblemOut"][];
            projects: components["schemas"]["ProjectImpactOut"][];
            link: string | null;
        };
        TemplatePatch: {
            name?: string | null;
            description?: string | null;
            icon?: string | null;
            archived?: boolean | null;
        };
        /** @description rev 是用户看着的那一版草稿：和现在的不一样就不发布。 */
        TemplatePublishIn: {
            note?: string | null;
            rev?: number | null;
        };
        TemplatePublishedOut: {
            id: string;
            version_no: number;
        };
        TemplateReleaseIn: {
            template: string;
            rev: number;
            note?: string | null;
        };
        /** @description already 表示内容和已发布的那一版一样，没有再发一版。 */
        TemplateReleasedOut: {
            steps: components["schemas"]["StepOut"][];
            fields: components["schemas"]["FieldOutlineOut"][];
            editable_only?: components["schemas"]["StageFieldsOut"][];
            unused_roles?: string[];
            name: string;
            team: string;
            description: string | null;
            can: components["schemas"]["Ability"][];
            rev: number;
            version_no: number;
            unpublished_changes: boolean;
            problems: components["schemas"]["ProblemOut"][];
            projects: components["schemas"]["ProjectImpactOut"][];
            link: string | null;
            published: boolean;
            already?: boolean;
            reason?: components["schemas"]["NotPublished"];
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
export type Ability = components['schemas']['Ability'];
export type AgentCandidateOut = components['schemas']['AgentCandidateOut'];
export type AgentCardOut = components['schemas']['AgentCardOut'];
export type AgentChoiceOut = components['schemas']['AgentChoiceOut'];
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
export type BoundOut = components['schemas']['BoundOut'];
export type Category = components['schemas']['Category'];
export type ChannelsIn = components['schemas']['ChannelsIn'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type Decision = components['schemas']['Decision'];
export type DeptOut = components['schemas']['DeptOut'];
export type DraftIn = components['schemas']['DraftIn'];
export type DraftSavedOut = components['schemas']['DraftSavedOut'];
export type EventOut = components['schemas']['EventOut'];
export type FieldIn = components['schemas']['FieldIn'];
export type FieldOut = components['schemas']['FieldOut'];
export type FieldOutlineOut = components['schemas']['FieldOutlineOut'];
export type FieldType = components['schemas']['FieldType'];
export type FirstStepOut = components['schemas']['FirstStepOut'];
export type FlowStartIn = components['schemas']['FlowStartIn'];
export type FlowStartedOut = components['schemas']['FlowStartedOut'];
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
export type MarketFoundOut = components['schemas']['MarketFoundOut'];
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
export type MissingRoleOut = components['schemas']['MissingRoleOut'];
export type MissingWhat = components['schemas']['MissingWhat'];
export type NameOut = components['schemas']['NameOut'];
export type NodeDetailOut = components['schemas']['NodeDetailOut'];
export type NodeFormStage = components['schemas']['NodeFormStage'];
export type NodeOut = components['schemas']['NodeOut'];
export type NodeRuleOut = components['schemas']['NodeRuleOut'];
export type NodeSpec = components['schemas']['NodeSpec'];
export type NodeStatus = components['schemas']['NodeStatus'];
export type NodeStep = components['schemas']['NodeStep'];
export type NotPublished = components['schemas']['NotPublished'];
export type NotSaved = components['schemas']['NotSaved'];
export type NotificationOut = components['schemas']['NotificationOut'];
export type NotificationPageOut = components['schemas']['NotificationPageOut'];
export type OpenReviewOut = components['schemas']['OpenReviewOut'];
export type ParallelStep = components['schemas']['ParallelStep'];
export type PersonNameOut = components['schemas']['PersonNameOut'];
export type PersonOut = components['schemas']['PersonOut'];
export type PlaceIn = components['schemas']['PlaceIn'];
export type ProblemOut = components['schemas']['ProblemOut'];
export type ProcessDetailOut = components['schemas']['ProcessDetailOut'];
export type ProcessNodeOut = components['schemas']['ProcessNodeOut'];
export type ProcessOut = components['schemas']['ProcessOut'];
export type ProcessPageOut = components['schemas']['ProcessPageOut'];
export type ProcessRow = components['schemas']['ProcessRow'];
export type ProcessStatus = components['schemas']['ProcessStatus'];
export type ProjectConfiguredOut = components['schemas']['ProjectConfiguredOut'];
export type ProjectDetailOut = components['schemas']['ProjectDetailOut'];
export type ProjectFoundOut = components['schemas']['ProjectFoundOut'];
export type ProjectImpactOut = components['schemas']['ProjectImpactOut'];
export type ProjectIn = components['schemas']['ProjectIn'];
export type ProjectOut = components['schemas']['ProjectOut'];
export type ProjectOutlineOut = components['schemas']['ProjectOutlineOut'];
export type ProjectPatch = components['schemas']['ProjectPatch'];
export type ProjectRow = components['schemas']['ProjectRow'];
export type ProjectStaffIn = components['schemas']['ProjectStaffIn'];
export type PublishIn = components['schemas']['PublishIn'];
export type ReadIn = components['schemas']['ReadIn'];
export type RenameIn = components['schemas']['RenameIn'];
export type ReviewOut = components['schemas']['ReviewOut'];
export type ReviewRule = components['schemas']['ReviewRule'];
export type ReviewSpec = components['schemas']['ReviewSpec'];
export type ReviewStage = components['schemas']['ReviewStage'];
export type ReviewStatus = components['schemas']['ReviewStatus'];
export type ReviewWithFilesOut = components['schemas']['ReviewWithFilesOut'];
export type RoleAssignedOut = components['schemas']['RoleAssignedOut'];
export type RoleAssignmentOut = components['schemas']['RoleAssignmentOut'];
export type RoleIn = components['schemas']['RoleIn'];
export type RoleStaffOut = components['schemas']['RoleStaffOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RuleOut = components['schemas']['RuleOut'];
export type SearchOut = components['schemas']['SearchOut'];
export type SessionOut = components['schemas']['SessionOut'];
export type SessionState = components['schemas']['SessionState'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SpaceEntryOut = components['schemas']['SpaceEntryOut'];
export type SpaceOut = components['schemas']['SpaceOut'];
export type StageFieldsOut = components['schemas']['StageFieldsOut'];
export type StartFieldOut = components['schemas']['StartFieldOut'];
export type StartFormStage = components['schemas']['StartFormStage'];
export type StartIn = components['schemas']['StartIn'];
export type StartRuleOut = components['schemas']['StartRuleOut'];
export type Step = components['schemas']['Step'];
export type StepBrief = components['schemas']['StepBrief'];
export type StepIn = components['schemas']['StepIn'];
export type StepOut = components['schemas']['StepOut'];
export type StructureOut = components['schemas']['StructureOut'];
export type Subject = components['schemas']['Subject'];
export type SubjectType = components['schemas']['SubjectType'];
export type SubmissionOut = components['schemas']['SubmissionOut'];
export type SubmitIn = components['schemas']['SubmitIn'];
export type TeamChannelsOut = components['schemas']['TeamChannelsOut'];
export type TeamFoundOut = components['schemas']['TeamFoundOut'];
export type TeamIn = components['schemas']['TeamIn'];
export type TeamMemberOut = components['schemas']['TeamMemberOut'];
export type TeamMembersOut = components['schemas']['TeamMembersOut'];
export type TeamOut = components['schemas']['TeamOut'];
export type TeamPageOut = components['schemas']['TeamPageOut'];
export type TeamPatch = components['schemas']['TeamPatch'];
export type TemplateCardOut = components['schemas']['TemplateCardOut'];
export type TemplateChangedOut = components['schemas']['TemplateChangedOut'];
export type TemplateCreatedOut = components['schemas']['TemplateCreatedOut'];
export type TemplateDraftOut = components['schemas']['TemplateDraftOut'];
export type TemplateEditIn = components['schemas']['TemplateEditIn'];
export type TemplateFoundOut = components['schemas']['TemplateFoundOut'];
export type TemplateIn = components['schemas']['TemplateIn'];
export type TemplateNewIn = components['schemas']['TemplateNewIn'];
export type TemplateOrigin = components['schemas']['TemplateOrigin'];
export type TemplateOut = components['schemas']['TemplateOut'];
export type TemplateOutlineOut = components['schemas']['TemplateOutlineOut'];
export type TemplatePatch = components['schemas']['TemplatePatch'];
export type TemplatePublishIn = components['schemas']['TemplatePublishIn'];
export type TemplatePublishedOut = components['schemas']['TemplatePublishedOut'];
export type TemplateReleaseIn = components['schemas']['TemplateReleaseIn'];
export type TemplateReleasedOut = components['schemas']['TemplateReleasedOut'];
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
