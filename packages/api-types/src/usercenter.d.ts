// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write usercenter

export interface paths {
    "/api/v1/auth/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description Web 登录：令牌写进 Cookie。凭据不对一律 401（触发锁定的那一次也是）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["LoginBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["LoginOut"];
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
    "/api/v1/auth/refresh": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description Web 刷新：用 uc_refresh 换一对新的（每次都轮换）。401 = 要重新登录。
         *
         *     ★ 前端单飞：同一时刻多个请求撞上 401 只刷新一次，刷新成功后重放原请求。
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
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["LoginOut"];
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
    "/api/v1/auth/token": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 手机登录：令牌用 JSON 返回（App 存安全存储），不写 Cookie。和 Web 登录共用签发逻辑。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["LoginBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TokensOut"];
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
    "/api/v1/auth/token/refresh": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 手机刷新：换一对新的（每次都轮换）。401 = 要重新登录。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RefreshBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TokensOut"];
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
    "/api/v1/auth/token/revoke": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 手机退出登录：作废这个刷新令牌。
         *
         *     它的访问令牌在网关最多再用 15 分钟；用户中心自己的接口立刻不认。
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
                    "application/json": components["schemas"]["RefreshBody"];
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
    "/api/v1/auth/jwks": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 验签公钥集：网关的公钥环每 5 分钟经内部 Ingress 拉一次。 */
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
                        "application/json": components["schemas"]["JwksOut"];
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
    "/api/v1/auth/logout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description Web 登出：作废这次登录的刷新令牌，清掉 Cookie。刷新 Cookie 不在时按访问令牌里的会话作废。 */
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
    "/api/v1/auth/me": {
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
    "/api/v1/auth/password-policy": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 密码规则（不用登录）：自助注册页按它逐条打勾，和登录后改密是同一份。 */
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
                        "application/json": components["schemas"]["PasswordPolicyOut"];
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
    "/api/v1/auth/password": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 改密：别的登录（会话）全部作废，保留这一个。浏览器顺手换一个 mcp=false 的访问令牌；
         *     手机拿刷新令牌换一次即可。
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
                    "application/json": components["schemas"]["PasswordBody"];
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
    "/api/v1/me/login-logs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 本人最近 90 天的登录记录（个人中心「账号安全」）；失败的也列出，便于本人发现异常。 */
        get: {
            parameters: {
                query?: {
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
                        "application/json": components["schemas"]["LoginLogOut"][];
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
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** @description 改自己的资料、语言、时区；只改传了的那几项。浏览器顺手换掉语言 Cookie。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MeBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["UserOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/directory/users": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 通讯录：选人用（数据授权的 Owner 也要能选人），只含未停用用户与姓名、账号、部门名。
         *
         *     digital=true：连数字员工一起（授权时可以选到它，部门名为空、带 user_type 供选人器分组）。
         */
        get: {
            parameters: {
                query?: {
                    q?: string | null;
                    limit?: number;
                    digital?: boolean;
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
                        "application/json": components["schemas"]["DirectoryUserOut"][];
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
    "/api/v1/directory/depts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 通讯录：部门树（选组织用），只含 id、上级、名称。 */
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
                        "application/json": components["schemas"]["DirectoryDeptOut"][];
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
    "/api/v1/auth/tenant-required": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 登录页是否要显示企业代码：只有一个租户的部署不显示，改为展示这家企业的名称。
         *
         *     ★ 多租户时 tenant 为空：不在登录前透露有哪些企业。
         */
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
                        "application/json": components["schemas"]["TenantRequiredOut"];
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
    "/api/v1/auth/locales": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 开放了哪些语言（不用登录）：登录页、个人设置按它给选项，网关按它决定请求能用哪种语言。 */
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
                        "application/json": components["schemas"]["LocalesOut"];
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
    "/api/v1/me/apps": {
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
                        "application/json": components["schemas"]["AppOut"][];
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
    "/api/v1/depts/tree": {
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
                        "application/json": components["schemas"]["DeptNodeOut"][];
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
    "/api/v1/depts/{dept_id}": {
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
                    dept_id: string;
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
                        "application/json": components["schemas"]["DeptDetailOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: {
                    dry_run?: boolean;
                };
                header?: never;
                path: {
                    dept_id: string;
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
                        "application/json": components["schemas"]["DeptImpact"];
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
                    dept_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DeptUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DeptDetailOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/depts": {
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
                    "application/json": components["schemas"]["DeptCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DeptDetailOut"];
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
    "/api/v1/depts/{dept_id}/move": {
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
                query?: {
                    dry_run?: boolean;
                };
                header?: never;
                path: {
                    dept_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MoveBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DeptMovedOut"];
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
    "/api/v1/depts/{dept_id}/members": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    include_sub?: boolean;
                    q?: string | null;
                    page?: number;
                    size?: number;
                };
                header?: never;
                path: {
                    dept_id: string;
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
                        "application/json": components["schemas"]["DeptMemberPageOut"];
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
    "/api/v1/depts/{dept_id}/members/move-in": {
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
                query?: {
                    dry_run?: boolean;
                };
                header?: never;
                path: {
                    dept_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MoveInBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MembersMovedOut"];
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
    "/api/v1/users": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description type=digital：数字员工单独列（不进组织树，与组织架构并列的入口）。 */
        get: {
            parameters: {
                query?: {
                    status?: string | null;
                    dept_id?: string | null;
                    q?: string | null;
                    type?: "human" | "digital";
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
                        "application/json": components["schemas"]["PersonPageOut"];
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
                    "application/json": components["schemas"]["UserCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PersonCreatedOut"];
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
    "/api/v1/users/{user_id}": {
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
                    user_id: string;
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
                        "application/json": components["schemas"]["PersonDetailOut"];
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
                    user_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["UserUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PersonUpdatedOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/users/{user_id}/disable": {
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
                    user_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DisableBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["UserOut"];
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
    "/api/v1/users/{user_id}/enable": {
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
                    user_id: string;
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
                        "application/json": components["schemas"]["UserOut"];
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
    "/api/v1/users/{user_id}/unlock": {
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
                    user_id: string;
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
                        "application/json": components["schemas"]["UserOut"];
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
    "/api/v1/users/{user_id}/reset-password": {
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
                    user_id: string;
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
                        "application/json": components["schemas"]["PasswordResetOut"];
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
    "/api/v1/users/{user_id}/login-logs": {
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
                    user_id: string;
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
                        "application/json": components["schemas"]["LoginLogPageOut"];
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
    "/api/v1/users/{user_id}/apps": {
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
                    user_id: string;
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
                        "application/json": components["schemas"]["AppOut"][];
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
    "/api/v1/users/{user_id}/data": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 他能访问的数据（分页）；types 是整类授权（「全部 xx」）。用户详情「权限」分页用。 */
        get: {
            parameters: {
                query?: {
                    page?: number;
                    size?: number;
                };
                header?: never;
                path: {
                    user_id: string;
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
                        "application/json": components["schemas"]["UserDataOut"];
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
    "/api/v1/users/{user_id}/effective": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 有效权限：角色及来源、各应用的操作码与菜单（用户详情「权限」分页）。数据权限见 /data。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    user_id: string;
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
                        "application/json": components["schemas"]["EffectivePermissionsOut"];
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
    "/api/v1/apps": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 本租户能用的应用：平台在用的、没有对本租户停用的都在。 */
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
                        "application/json": components["schemas"]["TenantAppOut"][];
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
    "/api/v1/apps/{app_id}": {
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
                    app_id: string;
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
                        "application/json": components["schemas"]["TenantAppOut"];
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
    "/api/v1/apps/{app_id}/operations": {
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
                    app_id: string;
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
                        "application/json": components["schemas"]["OperationRow"][];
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
    "/api/v1/apps/{app_id}/menus": {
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
                    app_id: string;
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
                        "application/json": components["schemas"]["MenuRow"][];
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
    "/api/v1/apps/{app_id}/menus/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 按用户预览可见菜单（与开放接口返回的 menus 一致）。 */
        get: {
            parameters: {
                query: {
                    user_id: string;
                };
                header?: never;
                path: {
                    app_id: string;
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
                        "application/json": components["schemas"]["MenuPreviewOut"];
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
    "/api/v1/apps/{app_id}/roles": {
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
                    app_id: string;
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
                        "application/json": components["schemas"]["RoleRowOut"][];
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
                    app_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RoleCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RoleOut"];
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
    "/api/v1/roles": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 本租户看得到的全部角色，按应用分组（角色页、授权弹窗一次取齐，不逐个应用问）。
         *
         *     不分页：角色是人工配的，一个应用几个到十几个；应用数量也有限。
         */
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
                        "application/json": components["schemas"]["AppRolesOut"][];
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
    "/api/v1/roles/{role_id}": {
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
                    role_id: string;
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
                        "application/json": components["schemas"]["RoleDetailOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: {
                    dry_run?: boolean;
                };
                header?: never;
                path: {
                    role_id: string;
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
                        "application/json": components["schemas"]["RoleUsageOut"];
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
                    role_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RoleUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RoleOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/roles/{role_id}/operations": {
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
                    role_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["IdsBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RoleOut"];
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
    "/api/v1/roles/{role_id}/menus": {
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
                    role_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["IdsBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RoleOut"];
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
    "/api/v1/apps/{app_id}/data-types": {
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
                    app_id: string;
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
                        "application/json": components["schemas"]["DataTypeRow"][];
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
    "/api/v1/data-types": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 数据权限页：本租户能用的应用的数据编码（编码、名称、所属应用）。所有登录用户可见。 */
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
                        "application/json": components["schemas"]["AppDataTypeOut"][];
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
    "/api/v1/grants": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    kind?: string | null;
                    subject_type?: string | null;
                    q?: string | null;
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
                        "application/json": components["schemas"]["GrantPageOut"];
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
                    "application/json": components["schemas"]["GrantCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["GrantedOut"];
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
    "/api/v1/subjects/{subject_type}/{subject_id}/grants": {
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
                    subject_type: string;
                    subject_id: string;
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
                        "application/json": components["schemas"]["SubjectGrantsOut"];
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
    "/api/v1/grants/{grant_id}": {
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
                query?: {
                    dry_run?: boolean;
                };
                header?: never;
                path: {
                    grant_id: string;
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
                        "application/json": components["schemas"]["GrantRevokedOut"];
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
                    grant_id: string;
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
    "/api/v1/roles/{role_id}/grants": {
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
                    role_id: string;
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
                        "application/json": components["schemas"]["RoleGrantsOut"];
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
    "/api/v1/roles/{role_id}/holders": {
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
                    role_id: string;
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
                        "application/json": components["schemas"]["RoleHolderPageOut"];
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
    "/api/v1/positions": {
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
                        "application/json": components["schemas"]["PositionOut"][];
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
                    "application/json": components["schemas"]["PositionCreate"];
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
                            [key: string]: string;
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
    "/api/v1/positions/{position_id}": {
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
                    position_id: string;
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
                    position_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["PositionUpdate"];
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
    "/api/v1/data": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    scope?: string;
                    data_code?: string | null;
                    q?: string | null;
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
                        "application/json": components["schemas"]["DataPageOut"];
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
    "/api/v1/data/{data_id}": {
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
                    data_id: string;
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
                        "application/json": components["schemas"]["DataDetailOut"];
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
    "/api/v1/data/{data_id}/holders": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 实际能访问这条数据的人：按授权算出来的，分页。 */
        get: {
            parameters: {
                query?: {
                    page?: number;
                    size?: number;
                };
                header?: never;
                path: {
                    data_id: string;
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
                        "application/json": components["schemas"]["DataHolderPageOut"];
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
    "/api/v1/data/{data_id}/acl": {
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
                    data_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AclCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["GrantedOut"];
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
    "/api/v1/data-acl/{acl_id}": {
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
                    acl_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AclPatch"];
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
    "/api/v1/data-types/{type_id}/acl": {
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
                    type_id: string;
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
                        "application/json": components["schemas"]["TypeGrantsOut"];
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
                    type_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AclCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["GrantedOut"];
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
    "/api/v1/data-type-acl": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description {编码 id: 授权}：「整类授权」表一次取齐。没有授权的编码不在结果里。 */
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
                            [key: string]: components["schemas"]["AclOut"][];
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
    "/api/v1/data-type-acl/{acl_id}": {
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
                    acl_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AclPatch"];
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
    "/open/v1/tenants": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 能用本应用的租户 —— 多租户应用据此知道要服务哪些租户（租户设计 §09）。
         *
         *     默认都能用，停用了本应用的不在里面。
         *     is_system 标出系统租户。admin_id 是超级管理员：替每个租户登记数据的应用拿它当 Owner；
         *     还没设的是空。
         *
         *     ★ 不用带租户：后台任务、部署命令就是来问有哪些租户的，手上还没有。
         *     ★ 只返回能用**本应用**的；租户内的任何数据都不在这里。
         */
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
                        "application/json": components["schemas"]["OpenTenantOut"][];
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
    "/open/v1/users/by-account/{account}": {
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
                    account: string;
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
                        "application/json": components["schemas"]["OpenUserInfoOut"];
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
    "/open/v1/users/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 按 id 取一批人（含已停用的、数字员工）：显示名字、按对方的语言发消息用。查不到的不在结果里。
         *
         *     只有基本资料；要部门路径、直属上级的用 GET /users/{id}。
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
                    "application/json": components["schemas"]["UsersBatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["OpenUserOut"][];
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
    "/open/v1/users/phones": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 按 id 取一批人的手机号：只给系统参数 open.phone_apps 里的应用。
         *
         *     只返回在用的员工，没填手机号的是 null；停用的、数字员工、查不到的不在结果里。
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
                    "application/json": components["schemas"]["UsersBatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["OpenPhoneOut"][];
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
    "/open/v1/users/{user_id}": {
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
                    user_id: string;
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
                        "application/json": components["schemas"]["OpenUserInfoOut"];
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
    "/open/v1/users": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 选人：返回本租户的未停用用户（开通了应用就全员可用）。
         *
         *     types：human（缺省）、digital，逗号分隔 —— 缺省只有人，已接入应用的选人器行为不变，
         *     想选数字员工的应用显式开启。按部门查询（dept_id）永远不返回数字员工。
         *     email、owner_id：代码仓库按邮箱给实例账号找候选成员、显示数字员工的所有者，一次取齐不逐个查。
         */
        get: {
            parameters: {
                query?: {
                    q?: string | null;
                    dept_id?: string | null;
                    include_sub?: boolean;
                    types?: string;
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
                        "application/json": components["schemas"]["OpenUserPageOut"];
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
    "/open/v1/digital-employees": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 按外部引用查本应用建的数字员工（不确定是否已建成时先查，用于补偿）。 */
        get: {
            parameters: {
                query: {
                    external_ref: string;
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
                        "application/json": components["schemas"]["DigitalEmployeeOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description 幂等：(调用应用, external_ref) 已有就返回已有的（200），否则新建（201）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DigitalCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DigitalEmployeeOut"];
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
    "/open/v1/digital-employees/created": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 本应用建过的全部数字员工，按 id 从小到大。
         *
         *     after 是上一页最后一个的 id，不足 size 个就是最后一页。
         *
         *     ★ 跨企业，企业停用、没有开放本应用时也照给：只用来搬数据和清理，不用来判断权限。
         */
        get: {
            parameters: {
                query?: {
                    after?: string | null;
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
                        "application/json": components["schemas"]["CreatedDigital"][];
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
    "/open/v1/digital-employees/granted": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 本应用建的数字员工各有哪些直接授给它的权限，包括别的应用授的。不是本应用建的不在结果里。
         *
         *     ★ 跨企业，企业停用时也照给：只用来搬数据和清理，判断权限用 /data-permissions。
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
                    "application/json": components["schemas"]["UsersBatch"];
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
                            [key: string]: components["schemas"]["DigitalGrants"];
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
    "/open/v1/digital-employees/{user_id}": {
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
                    user_id: string;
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
                        "application/json": components["schemas"]["DigitalEmployeeOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /**
         * @description 注销本应用建的数字员工：删掉它和授给它的全部权限，不可逆。智能体归档请用停用。
         *
         *     retired 为 false：已经停用，但它的 Git 账号还没有关掉，过一会儿再调一次。
         */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    user_id: string;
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
                        "application/json": components["schemas"]["DigitalRetiredOut"];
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
                    user_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DigitalPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DigitalEmployeeOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/open/v1/digital-employees/{user_id}/disable": {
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
                    user_id: string;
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
                        "application/json": components["schemas"]["DigitalEmployeeOut"];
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
    "/open/v1/digital-employees/{user_id}/enable": {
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
                    user_id: string;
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
                        "application/json": components["schemas"]["DigitalEmployeeOut"];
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
    "/open/v1/depts/tree": {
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
                        "application/json": components["schemas"]["OpenDeptOut"][];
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
    "/open/v1/users/{user_id}/authz": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description ★ 租户停用、到期时照常回答：can_access=false，角色、操作码、菜单都为空（无权限）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    user_id: string;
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
                        "application/json": components["schemas"]["OpenAuthzOut"];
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
    "/open/v1/authz/check": {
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
                    "application/json": components["schemas"]["CheckBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PermissionCheckOut"];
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
    "/open/v1/data-permissions": {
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
                    "application/json": components["schemas"]["DataWrite"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["GrantWrittenOut"];
                    };
                };
            };
        };
        delete: {
            parameters: {
                query: {
                    data_code: string;
                    data_id: string;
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
                            [key: string]: number;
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
    "/open/v1/data-permissions/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 给一条数据一次写入多条授权（如新建团队时写入多名管理员与初始成员）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DataBatchWrite"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["GrantWrittenOut"];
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
    "/open/v1/data-permissions/objects/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 给多条数据写授权，在一个事务里：有一条不合规就都不写。规则同 /batch。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ObjectsWrite"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["GrantsWrittenOut"];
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
    "/open/v1/data-permissions/objects/delete": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 清掉多条数据和它们的全部授权（没登记过的跳过）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ObjectsDelete"];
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
                            [key: string]: number;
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
    "/open/v1/data-permissions/acl/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 多条数据各自的授权 → {items: {data_id: [授权]}}；还没登记的是空列表。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AclBatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AclBatchOut"];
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
    "/open/v1/data-permissions/acl/revoke": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 收回多条授权（可以落在不同的数据上）。已经不在的跳过；有一条不能收就都不收。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AclRevoke"];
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
                            [key: string]: number;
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
    "/open/v1/data-permissions/acl": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query: {
                    data_code: string;
                    data_id: string;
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
                        "application/json": components["schemas"]["AclOut"][];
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
    "/open/v1/data-permissions/acl/{acl_id}": {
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
                    operator_id: string;
                };
                header?: never;
                path: {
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
                    acl_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["OpenAclPatch"];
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
    "/open/v1/data-permissions/holders": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query: {
                    data_code: string;
                    data_id: string;
                    min?: "READ" | "WRITE" | "OWNER";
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
                        "application/json": components["schemas"]["HolderOut"][];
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
    "/open/v1/data-permissions/rosters/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 多条数据各有哪些人 → {rosters: {data_id: {用户 id: 级别}}}。
         *
         *     部门授权展开到人，对整类数据有权限的人也算在内，一个人有几处授权取最高的；停用的人不在里面。
         *     ★ 没登记过的数据不在结果里，和「登记过但没有人」（空的）分开。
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
                    "application/json": components["schemas"]["AclBatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RostersOut"];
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
    "/open/v1/data-objects": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DataRename"];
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
    "/open/v1/data-permissions/check": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query: {
                    data_code: string;
                    data_id: string;
                    user_id: string;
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
                        "application/json": components["schemas"]["LevelOut"];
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
    "/open/v1/data-permissions/check/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 一个人对多条数据的有效级别 → {levels: {data_id: 级别}}。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CheckBatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["LevelsOut"];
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
    "/open/v1/data-permissions/type/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 一个人在多个编码上的整类级别 → {levels: {编码: 级别}}。还没登记的编码是 NONE。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TypeBatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["LevelsOut"];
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
    "/open/v1/data-permissions/accessible/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 多个人各自能访问哪些数据。
         *
         *     → {users: {用户 id: {编码: {items: {data_id: 级别}, type_permission}}}}
         *     ★ items 只有授给单条数据的；整类授权看 type_permission（≥ min 就是全部都能访问），不展开。
         *     ★ 用户中心里没有的人不在结果里（没有任何权限）。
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
                    "application/json": components["schemas"]["AccessibleBatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AccessibleBatchOut"];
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
    "/open/v1/data-permissions/type": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 用户对某编码下全部数据的级别（数据编码级授权）。 */
        get: {
            parameters: {
                query: {
                    data_code: string;
                    user_id: string;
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
                        "application/json": components["schemas"]["LevelOut"];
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
    "/open/v1/data-permissions/accessible": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description scope=data：只看授给单条数据的（「我是成员的」），不含编码级授权。 */
        get: {
            parameters: {
                query: {
                    data_code: string;
                    user_id: string;
                    min?: "READ" | "WRITE" | "OWNER";
                    scope?: "all" | "data";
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
                        "application/json": components["schemas"]["AccessiblePageOut"];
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
    "/ops/v1/tenants": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 全部租户：只给运营中心的后台整批处理（逐个补建、找系统租户）。页面用 /tenants/search。 */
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
                        "application/json": components["schemas"]["TenantRow"][];
                    };
                };
            };
        };
        put?: never;
        /**
         * @description 建租户、根部门与首个租户超级管理员。临时密码只在响应里出现。
         *
         *     应用默认都能用，只停掉 blocked_apps 里的；能用的应用设了企业管理员角色的，一起授给首个管理员。
         *
         *     已经建过（同一个 uuid 重做）→ 200；首个管理员还没登录过就重发临时密码，登录过为 null。
         *     带了首个管理员的密码（自助注册）→ 用它，临时密码为 null；密码不合规 422。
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
                    "application/json": components["schemas"]["TenantCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantCreatedOut"];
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
    "/ops/v1/tenants/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 一页租户；ids 给了就只在这几个里找（按 id 取名字）。counts 是各筛选的个数。 */
        get: {
            parameters: {
                query?: {
                    q?: string;
                    state?: components["schemas"]["TenantState"];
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
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/tenants/expired": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 已过到期时间、但还没停用的租户：运营中心据此发起停用。 */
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
                        "application/json": components["schemas"]["TenantOut"][];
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
    "/ops/v1/tenant-codes/{code}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 企业代码有没有被占用（自助注册填表时问）。只回答是或否，不带出这个租户的任何信息。 */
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
                        "application/json": {
                            [key: string]: boolean;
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
    "/ops/v1/tenants/{tenant_id}": {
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
                        "application/json": components["schemas"]["TenantRow"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /**
         * @description 删除租户的全部数据，租户本身标成已关闭：还查得到，企业代码让出来给别的企业用。
         *
         *     只删已停用的；已经关闭了也返回成功（幂等）。
         */
        delete: {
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
                        "application/json": components["schemas"]["TenantDeletedOut"];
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
                    tenant_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TenantUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/ops/v1/tenants/{tenant_id}/block": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 挡住入口：登录、网关校验、各系统调开放接口都被拒。在跑的后台工作由各系统挂起。 */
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
                        "application/json": components["schemas"]["TenantOut"];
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
    "/ops/v1/tenants/{tenant_id}/unblock": {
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
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantOut"];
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
    "/ops/v1/tenants/{tenant_id}/admin-password": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 补发首个管理员的临时密码（旧的作废）。他登录过之后拒绝。 */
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
                        "application/json": components["schemas"]["AdminPasswordOut"];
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
    "/ops/v1/tenants/{tenant_id}/apps": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 这个租户的每个应用能不能用。没停过的都能用；只给系统租户的应用，别的租户看不到。 */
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
                        "application/json": components["schemas"]["TenantAppSwitchOut"][];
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
    "/ops/v1/tenants/{tenant_id}/apps/{app_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 停用、恢复一个租户的一个应用。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_id: string;
                    app_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AppSwitch"];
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
    "/ops/v1/apps": {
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
                        "application/json": components["schemas"]["OpsAppOut"][];
                    };
                };
            };
        };
        put?: never;
        /** @description 接入应用。接入后每个租户都能用；哪家不能用，用 PUT /tenants/{id}/apps/{app_id} 停掉。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AppCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AppSecretOut"];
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
    "/ops/v1/apps/{app_id}": {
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
                    app_id: string;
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
                        "application/json": components["schemas"]["OpsAppOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** @description 改应用的资料。换了企业管理员角色，就授给每家能用它的企业的首个管理员。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    app_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AppUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AppOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/ops/v1/apps/{app_id}/disable": {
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
                    app_id: string;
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
                        "application/json": components["schemas"]["AppOut"];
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
    "/ops/v1/apps/{app_id}/enable": {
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
                    app_id: string;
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
                        "application/json": components["schemas"]["AppOut"];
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
    "/ops/v1/apps/{app_id}/rotate-secret": {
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
                    app_id: string;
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
                        "application/json": components["schemas"]["AppSecretOut"];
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
    "/ops/v1/catalog/apps/{code}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * @description 按编码把一个应用的目录写成声明的样子：没有就建，名字不同就改，没声明的不删。幂等。
         *
         *     运营中心启动时用它同步自己的目录（应用 opscenter、每个模块的数据编码、操作码、内置角色）。
         */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CatalogIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CatalogAppOut"];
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
    "/ops/v1/apps/{app_id}/operations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description roles：绑了这个操作码的应用内置角色（租户自定义的角色看不到）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    app_id: string;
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
                        "application/json": components["schemas"]["OperationRow"][];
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
                    app_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["OpCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["OperationRow"];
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
    "/ops/v1/operations/{op_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** @description 删除后各租户角色上的这个操作码一并去掉；roles 只列应用内置角色。 */
        delete: {
            parameters: {
                query?: {
                    dry_run?: boolean;
                };
                header?: never;
                path: {
                    op_id: string;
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
                        "application/json": components["schemas"]["RolesAffectedOut"];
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
                    op_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["OpUpdate"];
                };
            };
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
        trace?: never;
    };
    "/ops/v1/apps/{app_id}/menus": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description role_count：绑了这个菜单的角色数（含各租户自定义的，只有数字）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    app_id: string;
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
                        "application/json": components["schemas"]["MenuRow"][];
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
                    app_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MenuCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MenuRow"];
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
    "/ops/v1/menus/{menu_id}": {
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
                query?: {
                    dry_run?: boolean;
                };
                header?: never;
                path: {
                    menu_id: string;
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
                        "application/json": components["schemas"]["RolesAffectedOut"];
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
                    menu_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MenuUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MenuOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/ops/v1/menus/{menu_id}/move-up": {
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
                    menu_id: string;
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
    "/ops/v1/apps/{app_id}/data-types": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description data_count：所有租户用这个编码登记的数据条数（只有数字）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    app_id: string;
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
                        "application/json": components["schemas"]["DataTypeRow"][];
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
                    app_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DataTypeCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DataTypeRow"];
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
    "/ops/v1/data-types/{dt_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** @description 还有任何租户的数据在用这个编码就拒绝。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    dt_id: string;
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
                    dt_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DataTypeUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DataTypeOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/ops/v1/apps/{app_id}/roles": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 应用内置角色（所有租户共用）。租户自定义的角色不在这里。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    app_id: string;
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
                        "application/json": components["schemas"]["OpsRoleOut"][];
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
                    app_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["OpsRoleCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RoleOut"];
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
    "/ops/v1/roles/{role_id}": {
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
                    role_id: string;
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
                        "application/json": components["schemas"]["RoleDetailOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /** @description 各租户里这个角色的授权一并删除；影响面只给数字（几条授权、几个岗位）。 */
        delete: {
            parameters: {
                query?: {
                    dry_run?: boolean;
                };
                header?: never;
                path: {
                    role_id: string;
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
                        "application/json": components["schemas"]["RoleUsageNumbers"];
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
                    role_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["OpsRoleUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RoleOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/ops/v1/roles/{role_id}/operations": {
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
                    role_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["IdsBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RoleOut"];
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
    "/ops/v1/roles/{role_id}/menus": {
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
                    role_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["IdsBody"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RoleOut"];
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
        AccessibleBatch: {
            data_codes: components["schemas"]["DataCodes"];
            user_ids: components["schemas"]["Uuids"];
            min?: components["schemas"]["GrantLevel"];
        };
        AccessibleBatchOut: {
            users: {
                [key: string]: {
                    [key: string]: components["schemas"]["AccessibleDataOut"];
                };
            };
        };
        /** @description 一个人在一个编码下能访问什么。 */
        AccessibleDataOut: {
            items: {
                [key: string]: components["schemas"]["GrantLevel"];
            };
            type_permission: components["schemas"]["LevelName"];
        };
        AccessiblePageOut: {
            total: number;
            items: components["schemas"]["AccessibleRow"][];
            type_permission: components["schemas"]["LevelName"];
        };
        AccessibleRow: {
            data_id: string;
            permission: components["schemas"]["GrantLevel"];
        };
        AclBatch: {
            data_code: string;
            data_ids: components["schemas"]["DataIds"];
        };
        AclBatchOut: {
            items: {
                [key: string]: components["schemas"]["AclOut"][];
            };
        };
        AclCreate: {
            level: components["schemas"]["GrantLevel"];
            subjects: components["schemas"]["SubjectRef"][];
            include_sub?: boolean;
        };
        /** @description 一条授权。 */
        AclOut: {
            id: string;
            permission: components["schemas"]["GrantLevel"];
            subject: components["schemas"]["AclSubjectOut"];
            include_sub: boolean;
            source: components["schemas"]["AclSource"];
            granted_at: string;
        };
        AclPatch: {
            level?: components["schemas"]["GrantLevel"] | null;
            include_sub?: boolean | null;
        };
        AclRevoke: {
            acl_ids: components["schemas"]["Uuids"];
            /** Format: uuid */
            operator_id: string;
        };
        /**
         * @description 一条数据权限是怎么来的：人在页面上加的，或接入应用经开放接口加的。
         * @enum {string}
         */
        AclSource: "manual" | "api";
        AclSubjectOut: {
            type: components["schemas"]["AclSubjectType"];
            id: string;
            name: string;
            account?: string;
            status?: components["schemas"]["Status"];
            user_type?: components["schemas"]["UserType"];
        };
        /** @enum {string} */
        AclSubjectType: "USER" | "DEPT";
        AdminIn: {
            account: string;
            name: string;
            email?: string | null;
            password?: string | null;
        };
        AdminPasswordOut: {
            admin: components["schemas"]["TenantAdminOut"];
            temp_password: string;
        };
        AppBriefOut: {
            id: string;
            name: string;
            code: string | null;
            icon: string | null;
            status: components["schemas"]["Status"];
        };
        AppCreate: {
            translations?: components["schemas"]["Names"] | null;
            name: string;
            code?: string | null;
            description?: string | null;
            icon?: string | null;
            home_url?: string | null;
            system_only?: boolean;
        };
        AppDataTypeOut: {
            id: string;
            app_id: string;
            code: string;
            name: string;
            description: string | null;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
            app: string;
        };
        AppOut: {
            id: string;
            name: string;
            code: string | null;
            icon: string | null;
            description: string | null;
            app_key: string | null;
            secret_tail: string | null;
            status: components["schemas"]["Status"];
            is_builtin: boolean;
            is_platform: boolean;
            system_only: boolean;
            home_url: string | null;
            tenant_admin_role_id: string | null;
            created_at: string;
            version: number;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
        };
        AppPermissionsOut: {
            can_access: boolean;
            roles: string[];
            permissions: string[];
            menus: components["schemas"]["MenuNode"][];
            app: components["schemas"]["AppOut"];
        };
        AppRolesOut: {
            app: components["schemas"]["AppOut"];
            roles: components["schemas"]["RoleRowOut"][];
        };
        AppSecretOut: {
            app: components["schemas"]["AppOut"];
            app_secret: string;
        };
        AppSwitch: {
            enabled: boolean;
        };
        AppUpdate: {
            translations?: components["schemas"]["Names"] | null;
            name?: string | null;
            code?: string | null;
            description?: string | null;
            icon?: string | null;
            home_url?: string | null;
            system_only?: boolean | null;
            tenant_admin_role_id?: string | null;
            version?: number | null;
        };
        CatalogAppOut: {
            id: string;
            name: string;
            code: string | null;
            icon: string | null;
            description: string | null;
            app_key: string | null;
            secret_tail: string | null;
            status: components["schemas"]["Status"];
            is_builtin: boolean;
            is_platform: boolean;
            system_only: boolean;
            home_url: string | null;
            tenant_admin_role_id: string | null;
            created_at: string;
            version: number;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
            operations: number;
            menus: number;
            roles: number;
            data_types: number;
        };
        CatalogDataType: {
            translations?: components["schemas"]["Names"] | null;
            code: string;
            name: string;
            description?: string | null;
            readers?: string[] | null;
        };
        CatalogIn: {
            translations?: components["schemas"]["Names"] | null;
            name: string;
            description?: string | null;
            icon?: string | null;
            home_url?: string | null;
            system_only?: boolean;
            operations?: components["schemas"]["CatalogOp"][];
            data_types?: components["schemas"]["CatalogDataType"][];
            roles?: components["schemas"]["CatalogRole"][];
        };
        CatalogOp: {
            translations?: components["schemas"]["Names"] | null;
            module: string;
            code: string;
            name: string;
        };
        CatalogRole: {
            translations?: components["schemas"]["Names"] | null;
            code: string;
            name: string;
            description?: string | null;
            operations?: string[];
            system_only?: boolean;
        };
        /**
         * @description 操作码、菜单是怎么来的：手工加的，或应用内置、随代码同步的。
         * @enum {string}
         */
        CatalogSource: "manual" | "builtin";
        CheckBatch: {
            data_code: string;
            data_ids: components["schemas"]["DataIds"];
            /** Format: uuid */
            user_id: string;
        };
        CheckBody: {
            /** Format: uuid */
            user_id: string;
            permission: string;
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
        /** @description 本应用建过的一个数字员工，不管哪家企业、停没停用。 */
        CreatedDigital: {
            id: string;
            tenant_id: string;
            external_ref: string | null;
            name: string;
            status: components["schemas"]["Status"];
        };
        DataBatchWrite: {
            data_code: string;
            data_id: string;
            data_name?: string | null;
            grants: components["schemas"]["GrantItem"][];
            operator_id?: string | null;
        };
        DataCodes: string[];
        /** @description 数据权限页几个页签后面的数字。 */
        DataCounts: {
            mine: number;
            access: number;
            all?: number;
        };
        DataDetailOut: {
            id: string;
            data_code: string;
            data_type_name: string;
            app: string;
            data_id: string;
            data_name: string | null;
            created_at: string;
            my_level: components["schemas"]["LevelName"];
            my_sources: components["schemas"]["GrantSourceOut"][];
            is_owner: boolean;
            can_manage: boolean;
            acl: components["schemas"]["DataGrantOut"][];
            has_active_owner: boolean;
        };
        /** @description 数据详情里的一条授权：比开放接口多了谁授的。 */
        DataGrantOut: {
            id: string;
            level: components["schemas"]["GrantLevel"];
            subject: components["schemas"]["DataGrantSubject"];
            include_sub: boolean;
            source: components["schemas"]["AclSource"];
            granted_by: string | null;
            granted_app: string | null;
            granted_at: string;
        };
        DataGrantSubject: {
            type: components["schemas"]["SubjectType"];
            id: string;
            name: string;
            account?: string;
            status?: components["schemas"]["Status"];
        };
        DataHolderOut: {
            user: components["schemas"]["DataHolderUser"];
            dept: string;
            level: components["schemas"]["GrantLevel"];
            sources: components["schemas"]["GrantSourceOut"][];
        };
        DataHolderPageOut: {
            items: components["schemas"]["DataHolderOut"][];
            total: number;
        };
        DataHolderUser: {
            id: string;
            name: string;
            account: string;
        };
        DataIds: string[];
        DataPageOut: {
            total: number;
            items: components["schemas"]["DataRowOut"][];
            counts: components["schemas"]["DataCounts"];
        };
        DataRename: {
            data_code: string;
            data_id: string;
            data_name: string;
        };
        /** @description 数据权限页的一行。 */
        DataRowOut: {
            id: string;
            data_code: string;
            data_type_name: string;
            app: string | null;
            data_id: string;
            data_name: string | null;
            my_level: components["schemas"]["LevelName"];
            owners: string[];
            user_grants: number;
            dept_grants: number;
            created_at: string;
        };
        DataTypeCreate: {
            translations?: components["schemas"]["Names"] | null;
            code: string;
            name: string;
            description?: string | null;
            readers?: string[];
        };
        DataTypeOut: {
            id: string;
            app_id: string;
            code: string;
            name: string;
            description: string | null;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
        };
        DataTypeRef: {
            id: string;
            code: string;
            name: string;
            app: string;
        };
        DataTypeRow: {
            id: string;
            app_id: string;
            code: string;
            name: string;
            description: string | null;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
            readers: string[];
            data_count: number;
        };
        DataTypeUpdate: {
            translations?: components["schemas"]["Names"] | null;
            name?: string | null;
            description?: string | null;
            readers?: string[] | null;
        };
        DataWrite: {
            data_code: string;
            data_id: string;
            data_name?: string | null;
            permission: components["schemas"]["GrantLevel"];
            subject_type: components["schemas"]["AclSubjectType"];
            subject_id?: string | null;
            subject_account?: string | null;
            include_sub?: boolean;
            operator_id?: string | null;
        };
        DataWrittenOut: {
            data_id: string;
            data_object_id: string;
            created: boolean;
        };
        DeptCreate: {
            /** Format: uuid */
            parent_id: string;
            name: string;
        };
        DeptDetailOut: {
            id: string;
            parent_id: string | null;
            name: string;
            path: string[];
            depth: number;
            leader: components["schemas"]["UserBrief"] | null;
            direct_count: number;
            total_count: number;
            children: components["schemas"]["DeptRef"][];
            version: number;
        };
        /** @description 删部门的影响面：直接授给它的角色授权、数据授权各有几条。 */
        DeptImpact: {
            grants: number;
            data_acls: number;
        };
        DeptMemberOut: {
            id: string;
            user_type: components["schemas"]["UserType"];
            account: string;
            name: string;
            email: string | null;
            phone: string | null;
            dept_id: string | null;
            external_ref: string | null;
            description: string | null;
            status: components["schemas"]["PersonStatus"];
            must_change_password: boolean;
            last_login_at: string | null;
            created_at: string;
            disabled_reason: string | null;
            version: number;
            is_leader: boolean;
            positions: string[];
        };
        DeptMemberPageOut: {
            total: number;
            items: components["schemas"]["DeptMemberOut"][];
        };
        DeptMovedOut: {
            dept_count: number;
            member_count: number;
            leaders_to_clear: string[];
            path_after: string;
        };
        /** @description 组织树上的一个部门。 */
        DeptNodeOut: {
            id: string;
            parent_id: string | null;
            name: string;
            sort: number;
            depth: number;
            leader: components["schemas"]["UserBrief"] | null;
            direct_count: number;
            total_count: number;
        };
        DeptRef: {
            id: string;
            name: string;
        };
        DeptUpdate: {
            name?: string | null;
            leader_id?: string | null;
            version?: number | null;
        };
        DigitalCreate: {
            external_ref: string;
            name: string;
            /** Format: uuid */
            owner_id: string;
            description?: string | null;
        };
        DigitalEmployeeOut: {
            id: string;
            user_type: components["schemas"]["UserType"];
            account: string;
            name: string;
            description: string | null;
            owner_id: string | null;
            source_app: string | null;
            external_ref: string | null;
            status: components["schemas"]["Status"];
        };
        /** @description 直接授给一个数字员工的全部权限，别的应用授的也在里面。 */
        DigitalGrants: {
            data: components["schemas"]["HeldData"][];
            roles: string[];
        };
        DigitalPatch: {
            name?: string | null;
            description?: string | null;
            owner_id?: string | null;
        };
        DigitalRetiredOut: {
            retired: boolean;
        };
        DirectoryDeptOut: {
            id: string;
            parent_id: string | null;
            name: string;
        };
        DirectoryUserOut: {
            id: string;
            name: string;
            account: string;
            dept: string | null;
            user_type: components["schemas"]["UserType"];
        };
        DisableBody: {
            reason?: string | null;
        };
        EffectivePermissionsOut: {
            roles: components["schemas"]["RoleSourceOut"][];
            apps: components["schemas"]["AppPermissionsOut"][];
            grants: components["schemas"]["SubjectGrantsOut"];
        };
        GrantCreate: {
            kind: components["schemas"]["GrantKind"];
            target_ids: string[];
            subjects: components["schemas"]["SubjectRef"][];
            include_sub?: boolean;
        };
        GrantItem: {
            permission: components["schemas"]["GrantLevel"];
            subject_type: components["schemas"]["AclSubjectType"];
            subject_id?: string | null;
            subject_account?: string | null;
            include_sub?: boolean;
        };
        /**
         * @description 角色授权授的是什么：岗位（带着它的角色）或角色。
         * @enum {string}
         */
        GrantKind: "position" | "role";
        /** @enum {string} */
        GrantLevel: "READ" | "WRITE" | "OWNER";
        /** @description 一条角色授权、岗位授权。 */
        GrantOut: {
            id: string;
            kind: components["schemas"]["GrantKind"];
            target: components["schemas"]["GrantTarget"];
            subject: components["schemas"]["GrantSubject"];
            include_sub: boolean;
            covered: number;
            granted_by: string | null;
            granted_at: string;
        };
        GrantPageOut: {
            total: number;
            items: components["schemas"]["GrantOut"][];
        };
        GrantPatch: {
            include_sub: boolean;
        };
        GrantRevokedOut: {
            covered: number;
        };
        /** @enum {string} */
        GrantScope: "data" | "data_type";
        /** @description 有效级别从哪来。 */
        GrantSourceOut: {
            type: components["schemas"]["AclSubjectType"];
            level: components["schemas"]["GrantLevel"];
            scope: components["schemas"]["GrantScope"];
            dept?: string | null;
            include_sub?: boolean;
        };
        GrantSubject: {
            type: components["schemas"]["SubjectType"];
            id: string;
            name: string;
            account?: string;
            status?: components["schemas"]["Status"];
            path?: string[];
        };
        /** @description 授的是什么：角色（带所属应用）或岗位。 */
        GrantTarget: {
            id: string;
            name: string;
            code: string;
            app?: string | null;
        };
        GrantWrittenOut: {
            data_object_id: string;
            data_object_created: boolean;
            added: number;
            updated: number;
        };
        /** @description 加授权的结果：新加了几条、改了几条已有的。 */
        GrantedOut: {
            added: number;
            updated: number;
        };
        GrantsWrittenOut: {
            added: number;
            updated: number;
            items: components["schemas"]["DataWrittenOut"][];
        };
        HeldData: {
            app: string;
            data_code: string;
            data_id: string;
            data_name: string | null;
            permission: components["schemas"]["GrantLevel"];
        };
        /** @description 实际有权限的一个人（部门授权已经展开到人）。 */
        HolderOut: {
            user: components["schemas"]["HolderUser"];
            permission: components["schemas"]["GrantLevel"];
            sources: components["schemas"]["GrantSourceOut"][];
        };
        HolderUser: {
            id: string;
            account: string;
            name: string;
        };
        IdsBody: {
            ids: string[];
        };
        JwksKey: {
            kty: string;
            crv: string;
            kid: string;
            x: string;
            use: string;
            alg: string;
        };
        JwksOut: {
            keys: components["schemas"]["JwksKey"][];
        };
        /** @enum {string} */
        LevelName: "NONE" | "READ" | "WRITE" | "OWNER";
        /** @description 有效级别和它从哪来。 */
        LevelOut: {
            permission: components["schemas"]["LevelName"];
            sources: components["schemas"]["GrantSourceOut"][];
        };
        LevelsOut: {
            levels: {
                [key: string]: components["schemas"]["LevelName"];
            };
        };
        LocaleOut: {
            code: string;
            name: string;
        };
        LocalesOut: {
            locales: components["schemas"]["LocaleOut"][];
        };
        LoginBody: {
            account: string;
            password: string;
            tenant?: string | null;
            timezone?: string | null;
        };
        LoginLogOut: {
            time: string;
            ip: string | null;
            ok: boolean;
            reason: string | null;
            app: string | null;
        };
        LoginLogPageOut: {
            items: components["schemas"]["LoginLogOut"][];
            total: number;
        };
        LoginOut: {
            must_change_password: boolean;
        };
        /** @description 直属上级。 */
        ManagerOut: {
            id: string;
            name: string;
            account: string;
            status: components["schemas"]["Status"];
            source: components["schemas"]["ManagerSource"] | null;
        };
        /**
         * @description 直属上级是怎么定的：本部门负责人，或往上找到的第一个上级部门负责人。
         * @enum {string}
         */
        ManagerSource: "own_dept" | "ancestor";
        MeBody: {
            email?: string | null;
            phone?: string | null;
            locale?: string | null;
            timezone?: string | null;
        };
        MeOut: {
            password_policy: string;
            password_rules: components["schemas"]["PasswordRules"];
            user: components["schemas"]["MyProfile"];
            must_change_password: boolean;
            first_login: boolean;
            manager: components["schemas"]["ManagerOut"] | null;
            permissions: string[];
            menus: components["schemas"]["MenuNode"][];
            tenant: components["schemas"]["MyTenant"];
        };
        MembersMovedOut: {
            moved: number;
            leaders_to_clear: string[];
        };
        MenuCreate: {
            translations?: components["schemas"]["Names"] | null;
            type: components["schemas"]["MenuType"];
            code: string;
            name: string;
            icon?: string | null;
            path?: string | null;
            is_public?: boolean;
            parent_id?: string | null;
        };
        /** @description 可见菜单树上的一项：目录带 children；菜单带 code、path。 */
        MenuNode: {
            name: string;
            icon: string | null;
            children?: components["schemas"]["MenuNode"][];
            code?: string;
            path?: string | null;
        };
        MenuOut: {
            id: string;
            parent_id: string | null;
            type: components["schemas"]["MenuType"];
            code: string;
            name: string;
            icon: string | null;
            path: string | null;
            is_public: boolean;
            sort: number;
            source: components["schemas"]["CatalogSource"];
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
        };
        MenuPreviewOut: {
            can_access: boolean;
            roles: string[];
            menus: components["schemas"]["MenuNode"][];
            visible_ids: string[];
        };
        MenuRow: {
            id: string;
            parent_id: string | null;
            type: components["schemas"]["MenuType"];
            code: string;
            name: string;
            icon: string | null;
            path: string | null;
            is_public: boolean;
            sort: number;
            source: components["schemas"]["CatalogSource"];
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
            role_count: number;
        };
        /** @enum {string} */
        MenuType: "dir" | "menu";
        MenuUpdate: {
            translations?: components["schemas"]["Names"] | null;
            name?: string | null;
            icon?: string | null;
            path?: string | null;
            is_public?: boolean | null;
            parent_id?: string | null;
        };
        MoveBody: {
            /** Format: uuid */
            parent_id: string;
        };
        MoveInBody: {
            user_ids: string[];
        };
        MyProfile: {
            id: string;
            user_type: components["schemas"]["UserType"];
            account: string;
            name: string;
            email: string | null;
            phone: string | null;
            dept_id: string | null;
            external_ref: string | null;
            description: string | null;
            status: components["schemas"]["PersonStatus"];
            must_change_password: boolean;
            last_login_at: string | null;
            created_at: string;
            disabled_reason: string | null;
            version: number;
            dept_path: string[];
            locale: string;
            timezone: string;
        };
        MyTenant: {
            id: string;
            code: string;
            name: string;
        };
        Names: {
            [key: string]: {
                [key: string]: string;
            };
        };
        ObjectWrite: {
            data_id: string;
            data_name?: string | null;
            grants: components["schemas"]["GrantItem"][];
        };
        ObjectsDelete: {
            data_code: string;
            data_ids: components["schemas"]["DataIds"];
        };
        ObjectsWrite: {
            data_code: string;
            objects: components["schemas"]["ObjectWrite"][];
            operator_id?: string | null;
        };
        OpCreate: {
            translations?: components["schemas"]["Names"] | null;
            module: string;
            code: string;
            name: string;
        };
        OpUpdate: {
            translations?: components["schemas"]["Names"] | null;
            module?: string | null;
            name?: string | null;
        };
        OpenAclPatch: {
            /** Format: uuid */
            operator_id: string;
            permission?: components["schemas"]["GrantLevel"] | null;
            include_sub?: boolean | null;
        };
        OpenAuthzOut: {
            can_access: boolean;
            roles: string[];
            permissions: string[];
            menus: components["schemas"]["MenuNode"][];
            user: components["schemas"]["OpenAuthzUser"];
            computed_at: string;
        };
        OpenAuthzUser: {
            id: string;
            account: string;
            name: string;
            status: components["schemas"]["Status"];
            tenant_id: string;
        };
        OpenDeptOut: {
            id: string;
            parent_id: string | null;
            name: string;
            leader_id: string | null;
        };
        OpenPhoneOut: {
            id: string;
            phone: string | null;
        };
        OpenTenantOut: {
            id: string;
            code: string;
            name: string;
            status: components["schemas"]["TenantStatus"];
            is_system: boolean;
            admin_id: string | null;
        };
        OpenUserDept: {
            id: string;
            path: string;
        };
        OpenUserInfoOut: {
            id: string;
            tenant_id: string;
            user_type: components["schemas"]["UserType"];
            account: string;
            name: string;
            email: string | null;
            status: components["schemas"]["Status"];
            dept: components["schemas"]["OpenUserDept"] | null;
            owner_id: string | null;
            source_app: string | null;
            external_ref: string | null;
            manager: components["schemas"]["OpenUserManager"] | null;
            locale: string;
            timezone: string;
        };
        OpenUserManager: {
            id: string;
            name: string;
            account: string;
            source: components["schemas"]["ManagerSource"] | null;
        };
        OpenUserOut: {
            id: string;
            user_type: components["schemas"]["UserType"];
            account: string;
            name: string;
            email: string | null;
            status: components["schemas"]["Status"];
            dept_id: string | null;
            owner_id: string | null;
            locale: string;
            timezone: string;
        };
        OpenUserPageOut: {
            total: number;
            items: components["schemas"]["OpenUserOut"][];
        };
        OperationOut: {
            id: string;
            module: string;
            code: string;
            name: string;
            source: components["schemas"]["CatalogSource"];
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
        };
        OperationRow: {
            id: string;
            module: string;
            code: string;
            name: string;
            source: components["schemas"]["CatalogSource"];
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
            roles: string[];
        };
        OpsAppOut: {
            id: string;
            name: string;
            code: string | null;
            icon: string | null;
            description: string | null;
            app_key: string | null;
            secret_tail: string | null;
            status: components["schemas"]["Status"];
            is_builtin: boolean;
            is_platform: boolean;
            system_only: boolean;
            home_url: string | null;
            tenant_admin_role_id: string | null;
            created_at: string;
            version: number;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
            operations: number;
            menus: number;
            roles: number;
            data_types: number;
            tenants: number;
        };
        OpsRoleCreate: {
            name: string;
            code: string;
            description?: string | null;
            copy_from?: string | null;
            translations?: components["schemas"]["Names"] | null;
            system_only?: boolean;
        };
        OpsRoleOut: {
            id: string;
            app_id: string;
            code: string;
            name: string;
            description: string | null;
            is_builtin: boolean;
            system_only: boolean;
            shared: boolean;
            version: number;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
            operation_count: number;
        };
        OpsRoleUpdate: {
            name?: string | null;
            description?: string | null;
            translations?: components["schemas"]["Names"] | null;
            system_only?: boolean | null;
        };
        PasswordBody: {
            old_password: string;
            new_password: string;
        };
        PasswordPolicyOut: {
            password_policy: string;
            password_rules: components["schemas"]["PasswordRules"];
        };
        PasswordResetOut: {
            user_id: string;
            temp_password: string;
            temp_expires_at: string | null;
        };
        PasswordRules: {
            min_len: number;
            need_upper: boolean;
            need_digit: boolean;
            need_symbol: boolean;
        };
        PermissionCheckOut: {
            allowed: boolean;
            roles: string[];
        };
        /** @description 每种状态有几个人：状态筛选后面的数字，不随选中的状态变。 */
        PersonCounts: {
            all: number;
            active: number;
            pending: number;
            locked: number;
            disabled: number;
        };
        PersonCreatedOut: {
            user: components["schemas"]["UserOut"];
            temp_password: string;
        };
        PersonDetailOut: {
            id: string;
            user_type: components["schemas"]["UserType"];
            account: string;
            name: string;
            email: string | null;
            phone: string | null;
            dept_id: string | null;
            external_ref: string | null;
            description: string | null;
            status: components["schemas"]["PersonStatus"];
            must_change_password: boolean;
            last_login_at: string | null;
            created_at: string;
            disabled_reason: string | null;
            version: number;
            dept_path: string[];
            positions: string[];
            uc_roles: string[];
            owner?: components["schemas"]["UserBrief"] | null;
            source_app?: components["schemas"]["SourceAppOut"] | null;
            manager: components["schemas"]["ManagerOut"] | null;
        };
        /** @description 人员列表的一行。 */
        PersonOut: {
            id: string;
            user_type: components["schemas"]["UserType"];
            account: string;
            name: string;
            email: string | null;
            phone: string | null;
            dept_id: string | null;
            external_ref: string | null;
            description: string | null;
            status: components["schemas"]["PersonStatus"];
            must_change_password: boolean;
            last_login_at: string | null;
            created_at: string;
            disabled_reason: string | null;
            version: number;
            dept_path: string[];
            positions: string[];
            uc_roles: string[];
            owner?: components["schemas"]["UserBrief"] | null;
            source_app?: components["schemas"]["SourceAppOut"] | null;
        };
        PersonPageOut: {
            total: number;
            counts: components["schemas"]["PersonCounts"];
            items: components["schemas"]["PersonOut"][];
        };
        /**
         * @description 页面上显示的人的状态：由启停、登录锁定、激活推出来的，不存库（见 common.person_status）。
         * @enum {string}
         */
        PersonStatus: "active" | "pending" | "locked" | "disabled";
        PersonUpdatedOut: {
            user: components["schemas"]["UserOut"];
            leaders_cleared: string[];
        };
        PositionCreate: {
            code: string;
            name: string;
            role_ids?: string[];
        };
        PositionOut: {
            id: string;
            code: string;
            name: string;
            version: number;
            roles: components["schemas"]["PositionRoleOut"][];
            grants: components["schemas"]["GrantOut"][];
            holders: number;
        };
        PositionRoleOut: {
            id: string;
            name: string;
            code: string;
            app: string | null;
        };
        PositionUpdate: {
            name?: string | null;
            role_ids?: string[] | null;
            version?: number | null;
        };
        RefreshBody: {
            refresh_token: string;
        };
        RoleCreate: {
            name: string;
            code: string;
            description?: string | null;
            copy_from?: string | null;
            translations?: components["schemas"]["Names"] | null;
        };
        RoleDetailOut: {
            id: string;
            app_id: string;
            code: string;
            name: string;
            description: string | null;
            is_builtin: boolean;
            system_only: boolean;
            shared: boolean;
            version: number;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
            operation_ids: string[];
            menu_ids: string[];
        };
        RoleGrantsOut: {
            grants: components["schemas"]["GrantOut"][];
            positions: components["schemas"]["RolePositionOut"][];
        };
        RoleHolderOut: {
            user: components["schemas"]["RoleHolderUser"];
            dept: string;
            sources: string[];
        };
        RoleHolderPageOut: {
            items: components["schemas"]["RoleHolderOut"][];
            total: number;
        };
        RoleHolderUser: {
            id: string;
            name: string;
            account: string;
            status: components["schemas"]["Status"];
        };
        RoleOut: {
            id: string;
            app_id: string;
            code: string;
            name: string;
            description: string | null;
            is_builtin: boolean;
            system_only: boolean;
            shared: boolean;
            version: number;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
        };
        RolePositionOut: {
            id: string;
            name: string;
            grants: components["schemas"]["GrantOut"][];
        };
        RoleRowOut: {
            id: string;
            app_id: string;
            code: string;
            name: string;
            description: string | null;
            is_builtin: boolean;
            system_only: boolean;
            shared: boolean;
            version: number;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
            operation_count: number;
            holder_count: number;
        };
        /** @description 一个有效角色，和它从哪来（直接授权、部门、岗位）。 */
        RoleSourceOut: {
            id: string;
            name: string;
            code: string;
            app: string;
            sources: string[];
        };
        RoleUpdate: {
            name?: string | null;
            description?: string | null;
            translations?: components["schemas"]["Names"] | null;
        };
        /** @description 删应用内置角色的影响面：各企业一共几条授权、几个岗位。 */
        RoleUsageNumbers: {
            grants: number;
            positions: number;
        };
        RoleUsageOut: {
            grants: number;
            positions: string[];
            holders: number;
        };
        RolesAffectedOut: {
            roles: string[];
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        RostersOut: {
            rosters: {
                [key: string]: {
                    [key: string]: components["schemas"]["GrantLevel"];
                };
            };
        };
        SetIn: {
            value?: unknown | null;
            expected_version: number;
            note?: string;
        };
        SoleTenant: {
            name: string;
        };
        SourceAppOut: {
            id: string;
            name: string;
            code: string | null;
        };
        /**
         * @description 人、应用、企业开通的应用：启用 / 停用。
         * @enum {string}
         */
        Status: "active" | "disabled";
        SubjectGrantsOut: {
            own: components["schemas"]["GrantOut"][];
            inherited: components["schemas"]["GrantOut"][];
        };
        SubjectRef: {
            type: components["schemas"]["SubjectType"];
            /** Format: uuid */
            id: string;
        };
        /**
         * @description 授给谁：人或部门（部门可以含下级）。
         * @enum {string}
         */
        SubjectType: "user" | "dept";
        TenantAdminOut: {
            id: string;
            account: string;
            name: string;
        };
        /** @description 企业里看到的应用。 */
        TenantAppOut: {
            id: string;
            name: string;
            code: string | null;
            icon: string | null;
            description: string | null;
            app_key: string | null;
            secret_tail: string | null;
            status: components["schemas"]["Status"];
            is_builtin: boolean;
            is_platform: boolean;
            system_only: boolean;
            home_url: string | null;
            tenant_admin_role_id: string | null;
            created_at: string;
            version: number;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
            operations: number;
            menus: number;
            roles: number;
            data_types: number;
            enabled: boolean;
        };
        TenantAppSwitchOut: {
            app: components["schemas"]["AppBriefOut"];
            enabled: boolean;
        };
        /** @description 每种筛选有几个租户，见 TenantState。 */
        TenantCounts: {
            all: number;
            active: number;
            expiring: number;
            suspended: number;
            closed: number;
        };
        TenantCreate: {
            /** Format: uuid */
            uuid: string;
            code: string;
            name: string;
            admin: components["schemas"]["AdminIn"];
            max_users?: number | null;
            expires_at?: string | null;
            blocked_apps?: string[];
        };
        TenantCreatedOut: {
            tenant: components["schemas"]["TenantOut"];
            admin: components["schemas"]["TenantAdminOut"];
            temp_password: string | null;
        };
        TenantDeletedOut: {
            deleted: {
                [key: string]: number;
            };
            remaining: boolean;
        };
        TenantOut: {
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
        };
        TenantPageOut: {
            data: components["schemas"]["TenantRow"][];
            total: number;
            counts: components["schemas"]["TenantCounts"];
        };
        TenantRequiredOut: {
            required: boolean;
            tenant: components["schemas"]["SoleTenant"] | null;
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
            users: number;
        };
        /**
         * @description 租户列表的筛选。正常 = 可用；到期 = 启用着、30 天内到期或已经过期。
         * @enum {string}
         */
        TenantState: "all" | "active" | "expiring" | "suspended" | "closed";
        /** @enum {string} */
        TenantStatus: "active" | "suspended" | "closed";
        TenantUpdate: {
            name?: string | null;
            max_users?: number | null;
            expires_at?: string | null;
        };
        TokensOut: {
            access_token: string;
            token_type: string;
            expires_in: number;
            refresh_token: string;
            refresh_expires_in: number;
            must_change_password: boolean;
            locale: string;
        };
        TypeBatch: {
            data_codes: components["schemas"]["DataCodes"];
            /** Format: uuid */
            user_id: string;
        };
        TypeGrantsOut: {
            data_type: components["schemas"]["DataTypeRef"];
            my_level: components["schemas"]["LevelName"];
            my_sources: components["schemas"]["GrantSourceOut"][];
            can_manage: boolean;
            acl: components["schemas"]["AclOut"][];
        };
        /** @description 页面上提到一个人时给的几样。 */
        UserBrief: {
            id: string;
            name: string;
            account: string;
            status: components["schemas"]["Status"];
        };
        UserCreate: {
            name: string;
            account: string;
            email: string;
            phone?: string | null;
            /** Format: uuid */
            dept_id: string;
        };
        UserDataOut: {
            total: number;
            items: components["schemas"]["UserDataRow"][];
            types: components["schemas"]["UserDataType"][];
        };
        UserDataRow: {
            id: string;
            data_code: string;
            data_name: string;
            level: components["schemas"]["GrantLevel"];
        };
        UserDataType: {
            data_code: string;
            name: string;
            level: components["schemas"]["GrantLevel"];
        };
        UserOut: {
            id: string;
            user_type: components["schemas"]["UserType"];
            account: string;
            name: string;
            email: string | null;
            phone: string | null;
            dept_id: string | null;
            external_ref: string | null;
            description: string | null;
            status: components["schemas"]["PersonStatus"];
            must_change_password: boolean;
            last_login_at: string | null;
            created_at: string;
            disabled_reason: string | null;
            version: number;
        };
        /** @enum {string} */
        UserType: "human" | "digital";
        UserUpdate: {
            name?: string | null;
            email?: string | null;
            phone?: string | null;
            dept_id?: string | null;
            version?: number | null;
        };
        UsersBatch: {
            ids: components["schemas"]["Uuids"];
        };
        Uuids: string[];
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AccessibleBatch = components['schemas']['AccessibleBatch'];
export type AccessibleBatchOut = components['schemas']['AccessibleBatchOut'];
export type AccessibleDataOut = components['schemas']['AccessibleDataOut'];
export type AccessiblePageOut = components['schemas']['AccessiblePageOut'];
export type AccessibleRow = components['schemas']['AccessibleRow'];
export type AclBatch = components['schemas']['AclBatch'];
export type AclBatchOut = components['schemas']['AclBatchOut'];
export type AclCreate = components['schemas']['AclCreate'];
export type AclOut = components['schemas']['AclOut'];
export type AclPatch = components['schemas']['AclPatch'];
export type AclRevoke = components['schemas']['AclRevoke'];
export type AclSource = components['schemas']['AclSource'];
export type AclSubjectOut = components['schemas']['AclSubjectOut'];
export type AclSubjectType = components['schemas']['AclSubjectType'];
export type AdminIn = components['schemas']['AdminIn'];
export type AdminPasswordOut = components['schemas']['AdminPasswordOut'];
export type AppBriefOut = components['schemas']['AppBriefOut'];
export type AppCreate = components['schemas']['AppCreate'];
export type AppDataTypeOut = components['schemas']['AppDataTypeOut'];
export type AppOut = components['schemas']['AppOut'];
export type AppPermissionsOut = components['schemas']['AppPermissionsOut'];
export type AppRolesOut = components['schemas']['AppRolesOut'];
export type AppSecretOut = components['schemas']['AppSecretOut'];
export type AppSwitch = components['schemas']['AppSwitch'];
export type AppUpdate = components['schemas']['AppUpdate'];
export type CatalogAppOut = components['schemas']['CatalogAppOut'];
export type CatalogDataType = components['schemas']['CatalogDataType'];
export type CatalogIn = components['schemas']['CatalogIn'];
export type CatalogOp = components['schemas']['CatalogOp'];
export type CatalogRole = components['schemas']['CatalogRole'];
export type CatalogSource = components['schemas']['CatalogSource'];
export type CheckBatch = components['schemas']['CheckBatch'];
export type CheckBody = components['schemas']['CheckBody'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type CreatedDigital = components['schemas']['CreatedDigital'];
export type DataBatchWrite = components['schemas']['DataBatchWrite'];
export type DataCodes = components['schemas']['DataCodes'];
export type DataCounts = components['schemas']['DataCounts'];
export type DataDetailOut = components['schemas']['DataDetailOut'];
export type DataGrantOut = components['schemas']['DataGrantOut'];
export type DataGrantSubject = components['schemas']['DataGrantSubject'];
export type DataHolderOut = components['schemas']['DataHolderOut'];
export type DataHolderPageOut = components['schemas']['DataHolderPageOut'];
export type DataHolderUser = components['schemas']['DataHolderUser'];
export type DataIds = components['schemas']['DataIds'];
export type DataPageOut = components['schemas']['DataPageOut'];
export type DataRename = components['schemas']['DataRename'];
export type DataRowOut = components['schemas']['DataRowOut'];
export type DataTypeCreate = components['schemas']['DataTypeCreate'];
export type DataTypeOut = components['schemas']['DataTypeOut'];
export type DataTypeRef = components['schemas']['DataTypeRef'];
export type DataTypeRow = components['schemas']['DataTypeRow'];
export type DataTypeUpdate = components['schemas']['DataTypeUpdate'];
export type DataWrite = components['schemas']['DataWrite'];
export type DataWrittenOut = components['schemas']['DataWrittenOut'];
export type DeptCreate = components['schemas']['DeptCreate'];
export type DeptDetailOut = components['schemas']['DeptDetailOut'];
export type DeptImpact = components['schemas']['DeptImpact'];
export type DeptMemberOut = components['schemas']['DeptMemberOut'];
export type DeptMemberPageOut = components['schemas']['DeptMemberPageOut'];
export type DeptMovedOut = components['schemas']['DeptMovedOut'];
export type DeptNodeOut = components['schemas']['DeptNodeOut'];
export type DeptRef = components['schemas']['DeptRef'];
export type DeptUpdate = components['schemas']['DeptUpdate'];
export type DigitalCreate = components['schemas']['DigitalCreate'];
export type DigitalEmployeeOut = components['schemas']['DigitalEmployeeOut'];
export type DigitalGrants = components['schemas']['DigitalGrants'];
export type DigitalPatch = components['schemas']['DigitalPatch'];
export type DigitalRetiredOut = components['schemas']['DigitalRetiredOut'];
export type DirectoryDeptOut = components['schemas']['DirectoryDeptOut'];
export type DirectoryUserOut = components['schemas']['DirectoryUserOut'];
export type DisableBody = components['schemas']['DisableBody'];
export type EffectivePermissionsOut = components['schemas']['EffectivePermissionsOut'];
export type GrantCreate = components['schemas']['GrantCreate'];
export type GrantItem = components['schemas']['GrantItem'];
export type GrantKind = components['schemas']['GrantKind'];
export type GrantLevel = components['schemas']['GrantLevel'];
export type GrantOut = components['schemas']['GrantOut'];
export type GrantPageOut = components['schemas']['GrantPageOut'];
export type GrantPatch = components['schemas']['GrantPatch'];
export type GrantRevokedOut = components['schemas']['GrantRevokedOut'];
export type GrantScope = components['schemas']['GrantScope'];
export type GrantSourceOut = components['schemas']['GrantSourceOut'];
export type GrantSubject = components['schemas']['GrantSubject'];
export type GrantTarget = components['schemas']['GrantTarget'];
export type GrantWrittenOut = components['schemas']['GrantWrittenOut'];
export type GrantedOut = components['schemas']['GrantedOut'];
export type GrantsWrittenOut = components['schemas']['GrantsWrittenOut'];
export type HeldData = components['schemas']['HeldData'];
export type HolderOut = components['schemas']['HolderOut'];
export type HolderUser = components['schemas']['HolderUser'];
export type IdsBody = components['schemas']['IdsBody'];
export type JwksKey = components['schemas']['JwksKey'];
export type JwksOut = components['schemas']['JwksOut'];
export type LevelName = components['schemas']['LevelName'];
export type LevelOut = components['schemas']['LevelOut'];
export type LevelsOut = components['schemas']['LevelsOut'];
export type LocaleOut = components['schemas']['LocaleOut'];
export type LocalesOut = components['schemas']['LocalesOut'];
export type LoginBody = components['schemas']['LoginBody'];
export type LoginLogOut = components['schemas']['LoginLogOut'];
export type LoginLogPageOut = components['schemas']['LoginLogPageOut'];
export type LoginOut = components['schemas']['LoginOut'];
export type ManagerOut = components['schemas']['ManagerOut'];
export type ManagerSource = components['schemas']['ManagerSource'];
export type MeBody = components['schemas']['MeBody'];
export type MeOut = components['schemas']['MeOut'];
export type MembersMovedOut = components['schemas']['MembersMovedOut'];
export type MenuCreate = components['schemas']['MenuCreate'];
export type MenuNode = components['schemas']['MenuNode'];
export type MenuOut = components['schemas']['MenuOut'];
export type MenuPreviewOut = components['schemas']['MenuPreviewOut'];
export type MenuRow = components['schemas']['MenuRow'];
export type MenuType = components['schemas']['MenuType'];
export type MenuUpdate = components['schemas']['MenuUpdate'];
export type MoveBody = components['schemas']['MoveBody'];
export type MoveInBody = components['schemas']['MoveInBody'];
export type MyProfile = components['schemas']['MyProfile'];
export type MyTenant = components['schemas']['MyTenant'];
export type Names = components['schemas']['Names'];
export type ObjectWrite = components['schemas']['ObjectWrite'];
export type ObjectsDelete = components['schemas']['ObjectsDelete'];
export type ObjectsWrite = components['schemas']['ObjectsWrite'];
export type OpCreate = components['schemas']['OpCreate'];
export type OpUpdate = components['schemas']['OpUpdate'];
export type OpenAclPatch = components['schemas']['OpenAclPatch'];
export type OpenAuthzOut = components['schemas']['OpenAuthzOut'];
export type OpenAuthzUser = components['schemas']['OpenAuthzUser'];
export type OpenDeptOut = components['schemas']['OpenDeptOut'];
export type OpenPhoneOut = components['schemas']['OpenPhoneOut'];
export type OpenTenantOut = components['schemas']['OpenTenantOut'];
export type OpenUserDept = components['schemas']['OpenUserDept'];
export type OpenUserInfoOut = components['schemas']['OpenUserInfoOut'];
export type OpenUserManager = components['schemas']['OpenUserManager'];
export type OpenUserOut = components['schemas']['OpenUserOut'];
export type OpenUserPageOut = components['schemas']['OpenUserPageOut'];
export type OperationOut = components['schemas']['OperationOut'];
export type OperationRow = components['schemas']['OperationRow'];
export type OpsAppOut = components['schemas']['OpsAppOut'];
export type OpsRoleCreate = components['schemas']['OpsRoleCreate'];
export type OpsRoleOut = components['schemas']['OpsRoleOut'];
export type OpsRoleUpdate = components['schemas']['OpsRoleUpdate'];
export type PasswordBody = components['schemas']['PasswordBody'];
export type PasswordPolicyOut = components['schemas']['PasswordPolicyOut'];
export type PasswordResetOut = components['schemas']['PasswordResetOut'];
export type PasswordRules = components['schemas']['PasswordRules'];
export type PermissionCheckOut = components['schemas']['PermissionCheckOut'];
export type PersonCounts = components['schemas']['PersonCounts'];
export type PersonCreatedOut = components['schemas']['PersonCreatedOut'];
export type PersonDetailOut = components['schemas']['PersonDetailOut'];
export type PersonOut = components['schemas']['PersonOut'];
export type PersonPageOut = components['schemas']['PersonPageOut'];
export type PersonStatus = components['schemas']['PersonStatus'];
export type PersonUpdatedOut = components['schemas']['PersonUpdatedOut'];
export type PositionCreate = components['schemas']['PositionCreate'];
export type PositionOut = components['schemas']['PositionOut'];
export type PositionRoleOut = components['schemas']['PositionRoleOut'];
export type PositionUpdate = components['schemas']['PositionUpdate'];
export type RefreshBody = components['schemas']['RefreshBody'];
export type RoleCreate = components['schemas']['RoleCreate'];
export type RoleDetailOut = components['schemas']['RoleDetailOut'];
export type RoleGrantsOut = components['schemas']['RoleGrantsOut'];
export type RoleHolderOut = components['schemas']['RoleHolderOut'];
export type RoleHolderPageOut = components['schemas']['RoleHolderPageOut'];
export type RoleHolderUser = components['schemas']['RoleHolderUser'];
export type RoleOut = components['schemas']['RoleOut'];
export type RolePositionOut = components['schemas']['RolePositionOut'];
export type RoleRowOut = components['schemas']['RoleRowOut'];
export type RoleSourceOut = components['schemas']['RoleSourceOut'];
export type RoleUpdate = components['schemas']['RoleUpdate'];
export type RoleUsageNumbers = components['schemas']['RoleUsageNumbers'];
export type RoleUsageOut = components['schemas']['RoleUsageOut'];
export type RolesAffectedOut = components['schemas']['RolesAffectedOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RostersOut = components['schemas']['RostersOut'];
export type SetIn = components['schemas']['SetIn'];
export type SoleTenant = components['schemas']['SoleTenant'];
export type SourceAppOut = components['schemas']['SourceAppOut'];
export type Status = components['schemas']['Status'];
export type SubjectGrantsOut = components['schemas']['SubjectGrantsOut'];
export type SubjectRef = components['schemas']['SubjectRef'];
export type SubjectType = components['schemas']['SubjectType'];
export type TenantAdminOut = components['schemas']['TenantAdminOut'];
export type TenantAppOut = components['schemas']['TenantAppOut'];
export type TenantAppSwitchOut = components['schemas']['TenantAppSwitchOut'];
export type TenantCounts = components['schemas']['TenantCounts'];
export type TenantCreate = components['schemas']['TenantCreate'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantDeletedOut = components['schemas']['TenantDeletedOut'];
export type TenantOut = components['schemas']['TenantOut'];
export type TenantPageOut = components['schemas']['TenantPageOut'];
export type TenantRequiredOut = components['schemas']['TenantRequiredOut'];
export type TenantRow = components['schemas']['TenantRow'];
export type TenantState = components['schemas']['TenantState'];
export type TenantStatus = components['schemas']['TenantStatus'];
export type TenantUpdate = components['schemas']['TenantUpdate'];
export type TokensOut = components['schemas']['TokensOut'];
export type TypeBatch = components['schemas']['TypeBatch'];
export type TypeGrantsOut = components['schemas']['TypeGrantsOut'];
export type UserBrief = components['schemas']['UserBrief'];
export type UserCreate = components['schemas']['UserCreate'];
export type UserDataOut = components['schemas']['UserDataOut'];
export type UserDataRow = components['schemas']['UserDataRow'];
export type UserDataType = components['schemas']['UserDataType'];
export type UserOut = components['schemas']['UserOut'];
export type UserType = components['schemas']['UserType'];
export type UserUpdate = components['schemas']['UserUpdate'];
export type UsersBatch = components['schemas']['UsersBatch'];
export type Uuids = components['schemas']['Uuids'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
