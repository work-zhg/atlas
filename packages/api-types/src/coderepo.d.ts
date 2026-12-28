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
        ChangeMemberIn: {
            role: string;
            expires_on?: string | null;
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
        GroupRefOut: {
            path: string;
            max_role: string | null;
        };
        /** @enum {string} */
        Health: "ok" | "unauthorized" | "unreachable";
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
        RemoteUserOut: {
            id: string;
            username: string;
            name: string;
            email: string | null;
            blocked: boolean;
            external: boolean;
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
export type BlockResultOut = components['schemas']['BlockResultOut'];
export type CandidateOut = components['schemas']['CandidateOut'];
export type Capability = components['schemas']['Capability'];
export type CapabilityOut = components['schemas']['CapabilityOut'];
export type ChangeMemberIn = components['schemas']['ChangeMemberIn'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type ConfirmIn = components['schemas']['ConfirmIn'];
export type ConnectIn = components['schemas']['ConnectIn'];
export type CreateAccountIn = components['schemas']['CreateAccountIn'];
export type CredentialIn = components['schemas']['CredentialIn'];
export type DirectoryPageOut = components['schemas']['DirectoryPageOut'];
export type DirectoryRowOut = components['schemas']['DirectoryRowOut'];
export type GroupRefOut = components['schemas']['GroupRefOut'];
export type Health = components['schemas']['Health'];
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
export type KeyOut = components['schemas']['KeyOut'];
export type LevelName = components['schemas']['LevelName'];
export type LinkIn = components['schemas']['LinkIn'];
export type LinkState = components['schemas']['LinkState'];
export type LinkSubjectIn = components['schemas']['LinkSubjectIn'];
export type MeOut = components['schemas']['MeOut'];
export type MemberDetailOut = components['schemas']['MemberDetailOut'];
export type MemberKind = components['schemas']['MemberKind'];
export type MemberRowOut = components['schemas']['MemberRowOut'];
export type MemberSource = components['schemas']['MemberSource'];
export type MembersOut = components['schemas']['MembersOut'];
export type PairIn = components['schemas']['PairIn'];
export type PatchIn = components['schemas']['PatchIn'];
export type ProjectDetailOut = components['schemas']['ProjectDetailOut'];
export type ProjectKind = components['schemas']['ProjectKind'];
export type ProjectOut = components['schemas']['ProjectOut'];
export type ProjectsOut = components['schemas']['ProjectsOut'];
export type RemoteUserOut = components['schemas']['RemoteUserOut'];
export type RoleOut = components['schemas']['RoleOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SubjectOut = components['schemas']['SubjectOut'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type TestIn = components['schemas']['TestIn'];
export type UnmatchedPageOut = components['schemas']['UnmatchedPageOut'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
