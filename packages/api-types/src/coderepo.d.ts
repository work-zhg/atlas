// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write coderepo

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
    "/v1/directory": {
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
                    kind?: components["schemas"]["MemberKind"] | null;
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
                        "application/json": components["schemas"]["SubjectOut"][];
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
    "/v1/instances": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 全部实例都列（只有名字、类型、连接状态）：项目维护者没有实例权限，也要先选实例再找他的项目。 */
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
                        "application/json": components["schemas"]["InstanceOut"][];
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
                    "application/json": components["schemas"]["ConnectIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InstanceOut"];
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
    "/v1/instances/test": {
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
                    "application/json": components["schemas"]["TestIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["HostInfoOut"];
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
    "/v1/instances/{instance_uuid}": {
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
                    instance_uuid: string;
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
                        "application/json": components["schemas"]["InstanceOut"];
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
                    instance_uuid: string;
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
                    instance_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["PatchIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InstanceOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/instances/{instance_uuid}/credential": {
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
                    instance_uuid: string;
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
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["HostInfoOut"];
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
    "/v1/instances/{instance_uuid}/test": {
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
                    instance_uuid: string;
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
                        "application/json": components["schemas"]["HostInfoOut"];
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
    "/v1/instances/{instance_uuid}/projects": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    kind?: components["schemas"]["ProjectKind"];
                    q?: string | null;
                    page?: number;
                };
                header?: never;
                path: {
                    instance_uuid: string;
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
                        "application/json": components["schemas"]["ProjectsOut"];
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
    "/v1/instances/{instance_uuid}/{kind}/{project_id}/members": {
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
                    instance_uuid: string;
                    kind: "projects" | "groups";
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
                        "application/json": components["schemas"]["MembersOut"];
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
                    instance_uuid: string;
                    kind: "projects" | "groups";
                    project_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AddMembersIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AddResultOut"][];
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
    "/v1/instances/{instance_uuid}/{kind}/{project_id}/members/{remote_user_id}": {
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
                    instance_uuid: string;
                    kind: "projects" | "groups";
                    project_id: string;
                    remote_user_id: string;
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
                    instance_uuid: string;
                    kind: "projects" | "groups";
                    project_id: string;
                    remote_user_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ChangeMemberIn"];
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
        trace?: never;
    };
    "/v1/instances/{instance_uuid}/members": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 用户中心里的人和数字员工，以及他们在这个实例上的账号（只查库，不调实例）。分页。
         *
         *     成员目录按租户缓存着（见 MemberDirectory），筛选、分页在内存里做。
         */
        get: {
            parameters: {
                query?: {
                    q?: string | null;
                    kind?: components["schemas"]["MemberKind"] | null;
                    without_account?: boolean;
                    page?: number;
                    size?: number;
                };
                header?: never;
                path: {
                    instance_uuid: string;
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
                        "application/json": components["schemas"]["DirectoryPageOut"];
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
    "/v1/instances/{instance_uuid}/members/{uid}": {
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
                    instance_uuid: string;
                    uid: string;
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
                        "application/json": components["schemas"]["MemberDetailOut"];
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
    "/v1/instances/{instance_uuid}/members/{uid}/account": {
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
                    instance_uuid: string;
                    uid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CreateAccountIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AccountOut"];
                    };
                };
            };
        };
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    instance_uuid: string;
                    uid: string;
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
    "/v1/instances/{instance_uuid}/members/{uid}/account/link": {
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
                    instance_uuid: string;
                    uid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["LinkIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AccountOut"];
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
    "/v1/instances/{instance_uuid}/members/{uid}/account/invite": {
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
                    instance_uuid: string;
                    uid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["InviteIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AccountOut"];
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
    "/v1/instances/{instance_uuid}/members/{uid}/account/block": {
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
                    instance_uuid: string;
                    uid: string;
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
    "/v1/instances/{instance_uuid}/members/{uid}/keys": {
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
                    instance_uuid: string;
                    uid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AddKeyIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyOut"];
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
    "/v1/instances/{instance_uuid}/members/{uid}/keys/{key_id}": {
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
                    instance_uuid: string;
                    uid: string;
                    key_id: string;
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
    "/v1/instances/{instance_uuid}/candidates": {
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
                    instance_uuid: string;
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
                        "application/json": components["schemas"]["CandidateOut"][];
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
    "/v1/instances/{instance_uuid}/candidates/confirm": {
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
                    instance_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ConfirmIn"];
                };
            };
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
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/instances/{instance_uuid}/candidates/reject": {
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
                    instance_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["PairIn"];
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
    "/v1/instances/{instance_uuid}/unmatched": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    /** @description 用户名或邮箱里有这几个字 */
                    q?: string | null;
                    /** @description 上一页的 next_cursor */
                    cursor?: number;
                };
                header?: never;
                path: {
                    instance_uuid: string;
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
                        "application/json": components["schemas"]["UnmatchedPageOut"];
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
    "/v1/instances/{instance_uuid}/unmatched/{remote_user_id}/link": {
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
                    instance_uuid: string;
                    remote_user_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["LinkSubjectIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AccountOut"];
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
    "/v1/instances/{instance_uuid}/unmatched/{remote_user_id}/block": {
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
                    instance_uuid: string;
                    remote_user_id: string;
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
    "/v1/members/{uid}/offboard": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 按对应关系找出他在每台实例上的账号逐个停用；只停我有读写的实例，其余如实标「跳过」。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    uid: string;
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
                        "application/json": components["schemas"]["BlockResultOut"][];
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
    "/internal/v1/instances": {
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
                        "application/json": components["schemas"]["InternalInstanceOut"][];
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
    "/internal/v1/subjects/{uid}/accounts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 账号以本系统为准，Agent 平台每次现问、不存。是不是外部用户从实例现取（连不上时为空）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    uid: string;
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
                        "application/json": components["schemas"]["InternalAccountOut"][];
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
                    uid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["InternalCreateAccountIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InternalAccountOut"];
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
    "/internal/v1/subjects/{uid}/keys": {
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
                    uid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["InternalAddKeyIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InternalKeyOut"];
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
    "/internal/v1/subjects/{uid}/keys/{remote_key_id}": {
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
                    instance_id: string;
                };
                header?: never;
                path: {
                    uid: string;
                    remote_key_id: string;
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
    "/internal/v1/git-accounts/sync": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 用户中心新建、停用、重新启用用户以后调：在平台 Gitea 上开通、停用、恢复账号。
         *
         *     可以重复调。一个用户没成不影响别的，各自的结果在返回里。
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
                    "application/json": components["schemas"]["GitAccountsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["GitAccountOut"][];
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
    "/internal/v1/subjects/{uid}/git-tokens": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 智能体每轮开始时，Agent 平台按身份（使用者本人或数字员工）取平台分配的令牌。
         *
         *     只在 path_prefix 开头的地址上使用。还没开通、已停用时返回空列表。
         */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    uid: string;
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
                        "application/json": components["schemas"]["GitTokenOut"][];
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
    "/internal/v1/repos": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 在平台提供的 Git 服务上新建仓库，登记成由调用方管。
         *
         *     key 由调用方定，之后都用它指这个仓库。同一个 key 再调一次，返回同一个仓库。
         *     重名的自动加数字后缀。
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
                    "application/json": components["schemas"]["CreateRepoIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RepoOut"];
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
    "/internal/v1/repos/choices": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 企业自己接入的代码仓库里，这个人是 Owner 的仓库，看的是仓库里现在的角色。
         *
         *     used_by_key 是占用它的登记：自己登记的给 key，别的系统登记的给空字符串，没被占用是 null。
         *     notices 是哪些实例没列出来、为什么。
         */
        get: {
            parameters: {
                query: {
                    uid: string;
                    q?: string;
                    page?: number;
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
                        "application/json": components["schemas"]["ChoicesOut"];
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
    "/internal/v1/repos/plan": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 登记一个已有的仓库之前看一眼：现在有哪些成员、默认分支能不能直接推送、文件是不是太多。
         *
         *     成员带上从上级群组来的，uid 为空的是对不上平台成员的账号。这个人不是 Owner 时回 403。
         */
        get: {
            parameters: {
                query: {
                    uid: string;
                    instance_id: string;
                    remote_id: string;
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
                        "application/json": components["schemas"]["PlanOut"];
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
    "/internal/v1/repos/adopt": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 登记一个已有的仓库，之后和新建的一样用。不改仓库里的任何东西。
         *
         *     同一个 key 和仓库再调一次，返回同一条登记；仓库已经被占用回 409 REPO_USED。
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
                    "application/json": components["schemas"]["AdoptIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RepoOut"];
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
    "/internal/v1/repos/heads": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 一次问多个仓库默认分支的最新提交。
         *
         *     commit 为空、error 也为空，是还没有任何提交；error 是问不到的原因（错误码），不影响别的仓库。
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
                    "application/json": components["schemas"]["HeadsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["HeadOut"][];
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
    "/internal/v1/repos/{key}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 仓库的路径和拉取地址。 */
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
                        "application/json": components["schemas"]["RepoOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /** @description 不再管这个仓库。只删登记，仓库和里面的文件不动。 */
        delete: {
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
    "/internal/v1/repos/{key}/push-rule": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 默认分支能不能直接推送：write 有读写权限就行，owner 要 Owner，blocked 谁都不行。 */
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
                        "application/json": components["schemas"]["PushRuleOut"];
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
    "/internal/v1/repos/{key}/accounts/{uid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * @description 这个人第一次要拉取时调：他在仓库所在的实例上还没有账号，就建一个。
         *
         *     没建成时 reason 说明原因，例如邮箱已经被另一个账号用了，要找管理员关联。
         *     平台提供的实例上，账号随用户开通，这里不建。
         */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                    uid: string;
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
                        "application/json": components["schemas"]["SetMemberOut"];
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
    "/internal/v1/repos/{key}/unlinked/{username}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** @description 把一个对不上平台成员的账号从仓库里移除。从上级群组来的移除不了，回 409。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                    username: string;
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
    "/internal/v1/repos/{key}/tree": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 某次提交里的全部文件。用 Git LFS 存的，给真正那一份的内容编号和大小。 */
        get: {
            parameters: {
                query: {
                    commit: string;
                };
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
                        "application/json": components["schemas"]["FileOut"][];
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
    "/internal/v1/repos/{key}/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 某次提交里一个文件的原文，按字节流给。 */
        get: {
            parameters: {
                query: {
                    commit: string;
                    path: string;
                };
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
    "/internal/v1/repos/{key}/changes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 两次提交之间变了哪些文件。内容没变、只换了位置的算改名。 */
        get: {
            parameters: {
                query: {
                    old: string;
                    new: string;
                };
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
                        "application/json": components["schemas"]["ChangeOut"][];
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
    "/internal/v1/repos/{key}/commits": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 从 start 往前的提交，新的在前，一页 50 条；给了 path 就只要改过这个文件的。
         *
         *     翻页时 start 不变，中间有人提交也不会错位。
         */
        get: {
            parameters: {
                query: {
                    start: string;
                    path?: string | null;
                    page?: number;
                };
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
                        "application/json": components["schemas"]["HistoryOut"];
                    };
                };
            };
        };
        put?: never;
        /**
         * @description 把一组改动提交到默认分支，全部成功或全部不做。
         *
         *     expected 是操作的人看到的那一份的内容编号，新文件不填；对不上回 409 FILE_STALE。
         *     content 不填：有 from_path 是改名，没有是删除。同一个 request_id 再调一次，返回同一次提交。
         */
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
                    "application/json": components["schemas"]["CommitIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CommitDoneOut"];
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
    "/internal/v1/repos/{key}/large-files/{sha256}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * @description 存一个大文件（Git LFS），请求体就是文件内容，边收边转。
         *
         *     只是存下来，要让它出现在仓库里，还要提交指向它的指针文件。已经存过的直接返回。
         */
        put: {
            parameters: {
                query: {
                    size: number;
                };
                header?: never;
                path: {
                    key: string;
                    sha256: string;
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
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/internal/v1/repos/{key}/members": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 仓库现在的直接成员；inherited 时也带上从上级群组来的。uid 为空的是对不上平台成员的账号。 */
        get: {
            parameters: {
                query?: {
                    inherited?: boolean;
                };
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
                        "application/json": components["schemas"]["RepoMemberOut"][];
                    };
                };
            };
        };
        /** @description 按名单设成员的级别，NONE 是移除；没列出来的人不动。各人的结果分开给。 */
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
                    "application/json": components["schemas"]["SetMembersIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SetMemberOut"][];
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
    "/internal/v1/repos/{key}/everyone": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 给不给「全体成员」只读。企业自己接入的代码仓库没有这个团队，回 409 NOT_SUPPORTED。 */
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
                    "application/json": components["schemas"]["ShareIn"];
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
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/hooks/v1/{tenant}/{repo_uuid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 代码托管实例在有人推送时调。先核对签名，再把默认分支的最新提交转给登记这个仓库的系统。
         *
         *     只在集群内。转没转到都回 204：通知丢了，对方会自己来问。
         */
        post: {
            parameters: {
                query?: never;
                header?: {
                    "x-gitea-signature"?: string;
                };
                path: {
                    tenant: string;
                    repo_uuid: string;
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
        AccountOut: {
            /** Format: uuid */
            account_uuid: string;
            /** Format: uuid */
            instance_uuid: string;
            remote_user_id: string;
            username: string;
            state: components["schemas"]["LinkState"];
            created_by_platform: boolean;
            linked_by: string | null;
            linked_at: string | null;
        };
        AddKeyIn: {
            public_key: string;
            title?: string | null;
        };
        AddMembersIn: {
            subjects: string[];
            role: string;
            expires_on?: string | null;
        };
        AddResultOut: {
            subject_uid: string;
            username: string;
            created_account: boolean;
        };
        AdoptIn: {
            key: components["schemas"]["Key"];
            /** Format: uuid */
            uid: string;
            /** Format: uuid */
            instance_id: string;
            remote_id: string;
        };
        AuthorIn: {
            name: string;
            email: string;
        };
        BlockResultOut: {
            /** Format: uuid */
            instance_uuid: string;
            instance_name: string;
            username: string;
            /** @enum {string} */
            outcome: "done" | "skipped" | "failed";
            reason: string | null;
        };
        CandidateOut: {
            remote: components["schemas"]["RemoteUserOut"];
            subject: components["schemas"]["SubjectOut"];
        };
        /** @enum {string} */
        Capability: "create_user" | "manage_keys" | "grant" | "expire" | "block_user" | "filter_by_user";
        CapabilityOut: {
            key: components["schemas"]["Capability"];
            name: string;
            supported: boolean;
            reason: string | null;
        };
        /** @enum {string} */
        ChangeKind: "added" | "modified" | "renamed" | "deleted";
        ChangeMemberIn: {
            role: string;
            expires_on?: string | null;
        };
        ChangeOut: {
            kind: components["schemas"]["ChangeKind"];
            path: string;
            blob_id: string | null;
            old_path: string | null;
            old_blob_id: string | null;
        };
        ChoiceOut: {
            /** Format: uuid */
            instance_id: string;
            instance_name: string;
            remote_id: string;
            path: string;
            name: string;
            description: string;
            open_to_all: boolean;
            used_by_key: string | null;
        };
        ChoicesOut: {
            items: components["schemas"]["ChoiceOut"][];
            has_more: boolean;
            notices: string[];
        };
        CommitDoneOut: {
            commit: string;
        };
        CommitIn: {
            /** Format: uuid */
            request_id: string;
            author: components["schemas"]["AuthorIn"];
            message: string;
            writes: components["schemas"]["WriteIn"][];
        };
        CommitOut: {
            commit: string;
            parents: string[];
            author_name: string;
            author_email: string;
            /** Format: date-time */
            at: string;
            message: string;
            request_id: string | null;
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
        ConfirmIn: {
            pairs: components["schemas"]["PairIn"][];
        };
        ConnectIn: {
            kind: components["schemas"]["HostKind"];
            base_url: string;
            /** Format: password */
            secret: string;
            github_app_id?: number | null;
            github_installation_id?: number | null;
            name?: string;
            human_username_rule?: components["schemas"]["HumanUsernameRule"];
            agent_prefix?: string;
            agent_mail_domain?: string;
        };
        CreateAccountIn: {
            username?: string | null;
        };
        CreateRepoIn: {
            key: components["schemas"]["Key"];
            name: string;
            description?: string;
        };
        CredentialIn: {
            /** Format: password */
            secret: string;
            github_installation_id?: number | null;
        };
        DirectoryPageOut: {
            items: components["schemas"]["DirectoryRowOut"][];
            total: number;
            without_account: number;
        };
        DirectoryRowOut: {
            subject: components["schemas"]["SubjectOut"];
            account: components["schemas"]["AccountOut"] | null;
        };
        FileOut: {
            path: string;
            blob_id: string;
            size: number;
        };
        FilePath: string;
        GitAccountOut: {
            /** Format: uuid */
            uid: string;
            outcome: components["schemas"]["Outcome"];
            reason: string | null;
        };
        GitAccountsIn: {
            tenant_code: string;
            tenant_name: string;
            subjects: components["schemas"]["GitSubjectIn"][];
        };
        GitSubjectIn: {
            /** Format: uuid */
            uid: string;
            account: string;
            name: string;
            active: boolean;
        };
        GitTokenOut: {
            /** Format: uuid */
            instance_id: string;
            base_url: string;
            path_prefix: string;
            username: string;
            token: string;
        };
        GroupRefOut: {
            path: string;
            max_role: string | null;
        };
        HeadOut: {
            key: string;
            commit: string | null;
            error: string | null;
        };
        HeadsIn: {
            keys: components["schemas"]["Key"][];
        };
        /** @enum {string} */
        Health: "ok" | "unauthorized" | "unreachable";
        HistoryOut: {
            items: components["schemas"]["CommitOut"][];
            has_more: boolean;
        };
        HostInfoOut: {
            kind: components["schemas"]["HostKind"];
            version: string;
            holder: string;
            is_admin: boolean;
            scopes: string[] | null;
            ssh_endpoint: string | null;
            expires_at: string | null;
            problems: string[];
            warnings: string[];
            capabilities: components["schemas"]["CapabilityOut"][];
        };
        /** @enum {string} */
        HostKind: "gitlab" | "github" | "gitea";
        /**
         * @description 在实例上为人建账号时的用户名：和平台账号相同，或用邮箱前缀。
         * @enum {string}
         */
        HumanUsernameRule: "same_as_account" | "email_prefix";
        InstanceOut: {
            /** Format: uuid */
            instance_uuid: string;
            kind: components["schemas"]["HostKind"];
            kind_title: string;
            name: string;
            base_url: string;
            ssh_endpoint: string | null;
            health: components["schemas"]["Health"];
            health_text: string;
            health_reason: string | null;
            health_since: string | null;
            level: components["schemas"]["LevelName"];
            capabilities: components["schemas"]["CapabilityOut"][];
            roles: components["schemas"]["RoleOut"][];
            manage_role: string;
            credential_hint: string | null;
            credential_expires_at: string | null;
            github_app_id: number | null;
            github_installation_id: number | null;
            human_username_rule: components["schemas"]["HumanUsernameRule"] | null;
            agent_prefix: string | null;
            agent_mail_domain: string | null;
            created_by: string | null;
            created_at: string | null;
        };
        InternalAccountOut: {
            /** Format: uuid */
            account_uuid: string;
            /** Format: uuid */
            instance_id: string;
            instance_name: string;
            username: string;
            state: components["schemas"]["LinkState"];
            created_by_platform: boolean;
            external: boolean | null;
        };
        InternalAddKeyIn: {
            /** Format: uuid */
            instance_id: string;
            public_key: string;
            title?: string | null;
        };
        InternalCreateAccountIn: {
            /** Format: uuid */
            instance_id: string;
            username?: string | null;
        };
        InternalInstanceOut: {
            /** Format: uuid */
            instance_id: string;
            name: string;
            kind: string;
            base_url: string;
            ssh_endpoint: string | null;
            can_create: boolean;
            can_manage_keys: boolean;
            healthy: boolean;
        };
        InternalKeyOut: {
            remote_key_id: string;
            title: string;
            fingerprint: string | null;
        };
        InviteIn: {
            username: string;
        };
        Key: string;
        KeyOut: {
            id: string;
            title: string;
            fingerprint: string | null;
            type: string | null;
            created_at: string | null;
            from_atlas: boolean;
        };
        /** @enum {string} */
        LevelName: "NONE" | "READ" | "WRITE" | "OWNER";
        LinkIn: {
            remote_user_id: string;
        };
        /** @enum {string} */
        LinkState: "linked" | "invited" | "rejected";
        LinkSubjectIn: {
            subject_uid: string;
        };
        MeOut: {
            uid: string;
            name: string;
            all_level: components["schemas"]["LevelName"];
            can_connect: boolean;
        };
        MemberDetailOut: {
            subject: components["schemas"]["SubjectOut"];
            account: components["schemas"]["AccountOut"] | null;
            remote: components["schemas"]["RemoteUserOut"] | null;
            keys: components["schemas"]["KeyOut"][] | null;
            error: string | null;
            unreachable: boolean;
        };
        /** @enum {string} */
        MemberKind: "human" | "digital";
        /** @enum {string} */
        MemberOutcome: "done" | "no_account" | "failed";
        MemberRowOut: {
            remote_user_id: string;
            username: string;
            role: string;
            expires_on: string | null;
            source: components["schemas"]["MemberSource"];
            source_path: string | null;
            direct_role: string | null;
            blocked: boolean;
            subject: components["schemas"]["SubjectOut"] | null;
        };
        /** @enum {string} */
        MemberSource: "direct" | "inherited" | "shared";
        MembersOut: {
            project: components["schemas"]["ProjectDetailOut"];
            members: components["schemas"]["MemberRowOut"][];
            unmatched: components["schemas"]["MemberRowOut"][];
            can_manage: boolean;
            max_role: string | null;
            my_role: string | null;
            roles: components["schemas"]["RoleOut"][];
            manage_role: string;
        };
        /** @enum {string} */
        Outcome: "ready" | "suspended" | "failed";
        PairIn: {
            remote_user_id: string;
            subject_uid: string;
        };
        PatchIn: {
            name?: string | null;
            human_username_rule?: components["schemas"]["HumanUsernameRule"] | null;
            agent_prefix?: string | null;
            agent_mail_domain?: string | null;
        };
        PlanOut: {
            path: string;
            name: string;
            open_to_all: boolean;
            push_rule: components["schemas"]["PushRule"];
            too_many_files: boolean;
            used_by_key: string | null;
            members: components["schemas"]["RepoMemberOut"][];
        };
        ProjectDetailOut: {
            kind: components["schemas"]["ProjectKind"];
            id: string;
            path: string;
            name: string;
            description: string;
            web_url: string;
            ancestors: components["schemas"]["GroupRefOut"][];
            shares: components["schemas"]["GroupRefOut"][];
        };
        /** @enum {string} */
        ProjectKind: "project" | "group";
        ProjectOut: {
            kind: components["schemas"]["ProjectKind"];
            id: string;
            path: string;
            name: string;
            description: string;
            web_url: string;
        };
        ProjectsOut: {
            items: components["schemas"]["ProjectOut"][];
            page: number;
            has_more: boolean;
            filtered: boolean;
            notice: string | null;
        };
        /** @enum {string} */
        PushRule: "write" | "owner" | "blocked";
        PushRuleOut: {
            push_rule: components["schemas"]["PushRule"];
        };
        RemoteUserOut: {
            id: string;
            username: string;
            name: string;
            email: string | null;
            blocked: boolean;
            external: boolean;
        };
        RepoMemberOut: {
            uid: string | null;
            username: string;
            level: components["schemas"]["LevelName"];
            role: string;
            inherited: boolean;
        };
        RepoOut: {
            key: string;
            /** Format: uuid */
            instance_id: string;
            kind: components["schemas"]["HostKind"];
            provided: boolean;
            path: string;
            default_branch: string;
            web_url: string;
            clone_url: string;
            ssh_url: string;
            empty: boolean;
            archived: boolean;
            open_to_all: boolean;
            rules_url: string;
        };
        RoleOut: {
            key: string;
            name: string;
            en: string;
            hint: string;
            grantable: boolean;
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
        SetMemberIn: {
            /** Format: uuid */
            uid: string;
            level: components["schemas"]["LevelName"];
        };
        SetMemberOut: {
            uid: string;
            outcome: components["schemas"]["MemberOutcome"];
            reason: string | null;
        };
        SetMembersIn: {
            members: components["schemas"]["SetMemberIn"][];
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
        ShareIn: {
            on: boolean;
        };
        /** @description 平台成员。 */
        SubjectOut: {
            uid: string;
            kind: components["schemas"]["MemberKind"];
            name: string;
            account: string;
            email: string | null;
            dept: string | null;
            owner_uid: string | null;
            owner_name: string | null;
            active: boolean;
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
        TestIn: {
            kind: components["schemas"]["HostKind"];
            base_url: string;
            /** Format: password */
            secret: string;
            github_app_id?: number | null;
            github_installation_id?: number | null;
        };
        UnmatchedPageOut: {
            items: components["schemas"]["RemoteUserOut"][];
            next_cursor: number | null;
        };
        WriteIn: {
            path: components["schemas"]["FilePath"];
            content?: string | null;
            expected?: string | null;
            from_path?: components["schemas"]["FilePath"] | null;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AccountOut = components['schemas']['AccountOut'];
export type AddKeyIn = components['schemas']['AddKeyIn'];
export type AddMembersIn = components['schemas']['AddMembersIn'];
export type AddResultOut = components['schemas']['AddResultOut'];
export type AdoptIn = components['schemas']['AdoptIn'];
export type AuthorIn = components['schemas']['AuthorIn'];
export type BlockResultOut = components['schemas']['BlockResultOut'];
export type CandidateOut = components['schemas']['CandidateOut'];
export type Capability = components['schemas']['Capability'];
export type CapabilityOut = components['schemas']['CapabilityOut'];
export type ChangeKind = components['schemas']['ChangeKind'];
export type ChangeMemberIn = components['schemas']['ChangeMemberIn'];
export type ChangeOut = components['schemas']['ChangeOut'];
export type ChoiceOut = components['schemas']['ChoiceOut'];
export type ChoicesOut = components['schemas']['ChoicesOut'];
export type CommitDoneOut = components['schemas']['CommitDoneOut'];
export type CommitIn = components['schemas']['CommitIn'];
export type CommitOut = components['schemas']['CommitOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type ConfirmIn = components['schemas']['ConfirmIn'];
export type ConnectIn = components['schemas']['ConnectIn'];
export type CreateAccountIn = components['schemas']['CreateAccountIn'];
export type CreateRepoIn = components['schemas']['CreateRepoIn'];
export type CredentialIn = components['schemas']['CredentialIn'];
export type DirectoryPageOut = components['schemas']['DirectoryPageOut'];
export type DirectoryRowOut = components['schemas']['DirectoryRowOut'];
export type FileOut = components['schemas']['FileOut'];
export type FilePath = components['schemas']['FilePath'];
export type GitAccountOut = components['schemas']['GitAccountOut'];
export type GitAccountsIn = components['schemas']['GitAccountsIn'];
export type GitSubjectIn = components['schemas']['GitSubjectIn'];
export type GitTokenOut = components['schemas']['GitTokenOut'];
export type GroupRefOut = components['schemas']['GroupRefOut'];
export type HeadOut = components['schemas']['HeadOut'];
export type HeadsIn = components['schemas']['HeadsIn'];
export type Health = components['schemas']['Health'];
export type HistoryOut = components['schemas']['HistoryOut'];
export type HostInfoOut = components['schemas']['HostInfoOut'];
export type HostKind = components['schemas']['HostKind'];
export type HumanUsernameRule = components['schemas']['HumanUsernameRule'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type InternalAccountOut = components['schemas']['InternalAccountOut'];
export type InternalAddKeyIn = components['schemas']['InternalAddKeyIn'];
export type InternalCreateAccountIn = components['schemas']['InternalCreateAccountIn'];
export type InternalInstanceOut = components['schemas']['InternalInstanceOut'];
export type InternalKeyOut = components['schemas']['InternalKeyOut'];
export type InviteIn = components['schemas']['InviteIn'];
export type Key = components['schemas']['Key'];
export type KeyOut = components['schemas']['KeyOut'];
export type LevelName = components['schemas']['LevelName'];
export type LinkIn = components['schemas']['LinkIn'];
export type LinkState = components['schemas']['LinkState'];
export type LinkSubjectIn = components['schemas']['LinkSubjectIn'];
export type MeOut = components['schemas']['MeOut'];
export type MemberDetailOut = components['schemas']['MemberDetailOut'];
export type MemberKind = components['schemas']['MemberKind'];
export type MemberOutcome = components['schemas']['MemberOutcome'];
export type MemberRowOut = components['schemas']['MemberRowOut'];
export type MemberSource = components['schemas']['MemberSource'];
export type MembersOut = components['schemas']['MembersOut'];
export type Outcome = components['schemas']['Outcome'];
export type PairIn = components['schemas']['PairIn'];
export type PatchIn = components['schemas']['PatchIn'];
export type PlanOut = components['schemas']['PlanOut'];
export type ProjectDetailOut = components['schemas']['ProjectDetailOut'];
export type ProjectKind = components['schemas']['ProjectKind'];
export type ProjectOut = components['schemas']['ProjectOut'];
export type ProjectsOut = components['schemas']['ProjectsOut'];
export type PushRule = components['schemas']['PushRule'];
export type PushRuleOut = components['schemas']['PushRuleOut'];
export type RemoteUserOut = components['schemas']['RemoteUserOut'];
export type RepoMemberOut = components['schemas']['RepoMemberOut'];
export type RepoOut = components['schemas']['RepoOut'];
export type RoleOut = components['schemas']['RoleOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type SetIn = components['schemas']['SetIn'];
export type SetMemberIn = components['schemas']['SetMemberIn'];
export type SetMemberOut = components['schemas']['SetMemberOut'];
export type SetMembersIn = components['schemas']['SetMembersIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type ShareIn = components['schemas']['ShareIn'];
export type SubjectOut = components['schemas']['SubjectOut'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type TestIn = components['schemas']['TestIn'];
export type UnmatchedPageOut = components['schemas']['UnmatchedPageOut'];
export type WriteIn = components['schemas']['WriteIn'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
