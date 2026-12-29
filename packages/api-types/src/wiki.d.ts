// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write wiki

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
    "/v1/projects": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 能看到的项目。mine 只列单独授过权的和自己新建的；archived 只列自己是 Owner 的。
         *
         *     写了 ids 就只取这几个。agent_uid 是数字员工时，只列本人和它都看得到的，level、editable
         *     也按两边都有的算。editable 按 30 秒内的权限判断，真正修改之前再用 checkout 确认。
         */
        get: {
            parameters: {
                query?: {
                    scope?: "all" | "mine" | "archived";
                    q?: string;
                    ids?: string[] | null;
                    agent_uid?: string | null;
                    offset?: number;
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
                        "application/json": components["schemas"]["ProjectsOut"];
                    };
                };
            };
        };
        put?: never;
        /**
         * @description 马上返回「创建中」，建仓库在后台做；断了会自动接着做。
         *
         *     给 repo 就不建仓库，用企业已经接入的那一个：仓库里的成员按角色写进授权，文件不动。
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
                    "application/json": components["schemas"]["ProjectIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                202: {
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
    "/v1/projects/counts": {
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
                        "application/json": components["schemas"]["CountsOut"];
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
    "/v1/projects/{project_id}": {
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
                        "application/json": components["schemas"]["ProjectOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        /** @description 仓库已经不存在的、使用已有仓库没成的才能移除：只删 Wiki 和用户中心里的记录。 */
        delete: {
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
    "/v1/projects/{project_id}/retry": {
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
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                202: {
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
    "/v1/projects/{project_id}/archive": {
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
    "/v1/projects/{project_id}/checkout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 准备修改：当场确认本人能改这个项目，给出仓库地址和分支。不能改时说明原因。
         *
         *     signature 是提交时的署名：作者是提出要求的人；以数字员工为权限的智能体，edited_by 是它的名字。
         *     从对话里来的，记下是哪段对话，之后按对话列出它改了什么。
         */
        post: {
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
                        "application/json": components["schemas"]["PreparedOut"];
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
    "/v1/projects/{project_id}/clone": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 在本机拉取用的地址。能看就能拉取，能不能推送由仓库判断。
         *
         *     企业自己接入的仓库，第一次取地址时给本人开通账号和角色；没开通成回 409，message 是原因。
         */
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
                        "application/json": components["schemas"]["CheckoutOut"];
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
    "/v1/repo-choices": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 企业已经接入的代码仓库里，本人是 Owner 的仓库。
         *
         *     used 是已经被使用，不能再选；used_by 是用它的项目，看不到那个项目时为空。
         *     notices 是哪些代码仓库没列出来、为什么。
         */
        get: {
            parameters: {
                query?: {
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
                        "application/json": components["schemas"]["RepoChoicesOut"];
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
    "/v1/repo-choices/{instance_id}/{remote_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 使用一个已有的仓库之前看一眼：会导入哪些成员，哪些账号对不上企业成员、不导入。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    instance_id: string;
                    remote_id: string;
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
                        "application/json": components["schemas"]["RepoPreviewOut"];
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
    "/v1/projects/{project_id}/tree": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 最新的目录，和本人能不能改。Git 连不上时 stale 为真，给上次读到的，at 是当时的时间。 */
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
                        "application/json": components["schemas"]["TreeOut"];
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
    "/v1/projects/{project_id}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 一个文件怎么看。state 为 running 时正在生成，过一会儿再取。
         *
         *     view 为 pdf：Word、PPT 取 converted，PDF 取 raw。为 none 的不能预览，只能下载。
         */
        get: {
            parameters: {
                query: {
                    path: string;
                    commit?: string | null;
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
                        "application/json": components["schemas"]["PreviewOut"];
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
    "/v1/projects/{project_id}/raw": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 原文件。只有 PDF 和图片能在页面里显示，其他的一律作为附件。 */
        get: {
            parameters: {
                query: {
                    path: string;
                    commit?: string | null;
                    download?: boolean;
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
    "/v1/projects/{project_id}/converted": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description Word、PPT 转好的 PDF。先取 preview，state 为 ready 才有。 */
        get: {
            parameters: {
                query: {
                    path: string;
                    commit?: string | null;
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
    "/v1/projects/{project_id}/text": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 一个文件的文字，给智能体读：Word、Excel、PPT、PDF 是提取出来的。长的分段取。 */
        get: {
            parameters: {
                query: {
                    path: string;
                    commit?: string | null;
                    offset?: number;
                    limit?: number;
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
                        "application/json": components["schemas"]["TextOut"];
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
    "/v1/uploads": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 把请求体原样存成一个临时文件，还没进项目；用返回的 id 提交。一天没用就删掉。 */
        put: {
            parameters: {
                query: {
                    name: string;
                };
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
                        "application/json": components["schemas"]["StagedOut"];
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
    "/v1/uploads/discard": {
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
                    "application/json": components["schemas"]["DiscardIn"];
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
    "/v1/projects/{project_id}/files/upload": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 几个文件算一次提交。同名的作为新版本，expected 写它现在的 blob_id；新文件不写。 */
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
                    "application/json": components["schemas"]["UploadIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DoneOut"];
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
    "/v1/projects/{project_id}/files/replace": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 上传新版本：名称不变，扩展名要一致。 */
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
                    "application/json": components["schemas"]["ReplaceIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DoneOut"];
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
    "/v1/projects/{project_id}/files/rename": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 只改文件名，不换文件夹；其他 Markdown 里指向它的链接一起改。 */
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
                    "application/json": components["schemas"]["RenameIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DoneOut"];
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
    "/v1/projects/{project_id}/files/delete": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 其他 Markdown 里指向它的链接去掉，文字保留。 */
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
                    "application/json": components["schemas"]["DeleteIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DoneOut"];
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
    "/v1/projects/{project_id}/history": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 整个项目或一个文件的修改记录，新的在前；改过名的接着给改名以前的。next 交回来取下一页。 */
        get: {
            parameters: {
                query?: {
                    path?: string | null;
                    cursor?: string | null;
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
                        "application/json": components["schemas"]["HistoryPageOut"];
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
    "/v1/projects/{project_id}/commits/{commit}/diff": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 一次修改改了什么：文字按行，CSV、Excel 按单元格，Word 按段落，PPT 按页，其他只给大小。
         *
         *     CSV、Excel 先把两边的行对上：对得上的给改过的单元格（cell 是改以后的位置），对不上的在 rows 里，
         *     是新增或删除的整行。parent 是修改之前的那次提交，看删除的文件用它。
         */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    commit: string;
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
                        "application/json": components["schemas"]["DiffOut"];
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
    "/v1/projects/{project_id}/commits/{commit}/standing": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 这次修改现在是不是已撤销。undone_by 是撤销它的那次提交，要恢复就撤销那一次。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    commit: string;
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
                        "application/json": components["schemas"]["StandingOut"];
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
    "/v1/projects/{project_id}/commits/{commit}/revert": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * @description 撤销一次修改：再提交一次，内容反过来；撤销一次「撤销」就是恢复。
         *
         *     之后又改过同样内容的，回 409 REVERT_BLOCKED，details.blocked_by 是要先撤销的那几次。
         */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    commit: string;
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
                        "application/json": components["schemas"]["DoneOut"];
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
    "/v1/conversations/{thread_id}/changes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 一段对话改了哪些文件，旧的在前，最多最近 200 次修改。
         *
         *     projects 是它准备修改过的项目，最近的在前。改动来自仓库的提交记录，不经过智能体。
         *     本人看不到的项目不给名称和内容，只在 hidden 里给改动的时间。
         */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    thread_id: string;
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
                        "application/json": components["schemas"]["ConversationChangesOut"];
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
    "/v1/projects/{project_id}/members": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 用户中心里的授权，和还没同步到 Git 的人。leaving 是移除了、Git 里还在的。 */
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
                        "application/json": components["schemas"]["MembersOut"];
                    };
                };
            };
        };
        put?: never;
        /** @description 授权先写用户中心，写成功马上生效，再在后台同步到 Git。部门包括下级部门。 */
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
                    "application/json": components["schemas"]["MembersIn"];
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
    "/v1/projects/{project_id}/members/{member_id}": {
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
                    member_id: string;
                    project_id: string;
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
                    member_id: string;
                    project_id: string;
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
    "/v1/projects/{project_id}/members/sync": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 马上再同步一次 Git，不等自动重试。 */
        post: {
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
    "/v1/projects/{project_id}/members/git": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 仓库里现在的成员，只列要 Owner 留意的，当场去仓库里看。
         *
         *     unlinked 是对不上企业成员的账号；inherited 是上级群组给的角色比这里的级别高的人，
         *     他们在本机的权限要到群组里改。rules_url 是改默认分支推送规则的页面。
         */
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
                        "application/json": components["schemas"]["GitMembersOut"];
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
    "/v1/projects/{project_id}/members/git/{username}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** @description 把一个未关联的账号从仓库里移除。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    username: string;
                    project_id: string;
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
    "/v1/directory/users": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query: {
                    q: string;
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
    "/v1/directory/depts": {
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
    "/v1/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 搜项目名、文件名和文件里的文字，只搜看得到的项目。
         *
         *     Wiki 的页面、对话页的 Wiki 目录、智能体的「查找」用同一个接口。agent_uid 是数字员工时，
         *     只给本人和它都看得到的。editable 按 30 秒内的权限判断，真正修改之前再用 checkout 确认。
         *     q 为空时只列项目。写了 project_id 时，indexing 为真表示这个项目的搜索还没建好，结果不全；
         *     已归档的项目只有写了 project_id 才搜得到。
         */
        get: {
            parameters: {
                query?: {
                    q?: string;
                    project_id?: string | null;
                    agent_uid?: string | null;
                    offset?: number;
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
    "/internal/v1/pushes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 代码仓库服务核对过推送通知的来源再转来。只记下要更新到哪次提交，后台去做；重复、乱序都没关系。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["PushIn"];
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
        ArchiveIn: {
            archived: boolean;
        };
        CellOut: {
            sheet: string;
            cell: string;
            old: string;
            new: string;
        };
        /** @enum {string} */
        ChangeKind: "added" | "modified" | "renamed" | "deleted";
        ChangedFile: {
            path: string;
            old_path: string | null;
            kind: components["schemas"]["FileKind"];
            change: components["schemas"]["ChangeKind"];
            added: number;
            removed: number;
            label: string | null;
            sample: components["schemas"]["SamplePart"][];
        };
        CheckoutOut: {
            /** Format: uuid */
            project_id: string;
            name: string;
            level: components["schemas"]["LevelName"];
            clone_url: string;
            ssh_url: string;
            branch: string;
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
        ConversationChangeOut: {
            /** Format: uuid */
            project_id: string;
            commit: string;
            /** Format: date-time */
            at: string;
            title: string;
            author: string;
            edited_by: string | null;
            source: string | null;
            reverts: string | null;
            undone_by: string | null;
            files: components["schemas"]["ChangedFile"][];
            total: number;
        };
        ConversationChangesOut: {
            projects: components["schemas"]["TouchedProjectOut"][];
            changes: components["schemas"]["ConversationChangeOut"][];
            hidden: string[];
        };
        CountsOut: {
            all: number;
            mine: number;
            archived: number;
        };
        DeleteIn: {
            path: components["schemas"]["Text"];
            expected: components["schemas"]["Text"];
        };
        DeptOut: {
            id: string;
            parent_id: string | null;
            name: string;
        };
        DiffOut: {
            commit: components["schemas"]["HistoryOut"];
            parent: string | null;
            files: components["schemas"]["FileDiffOut"][];
            total: number;
        };
        DiscardIn: {
            ids: components["schemas"]["Text"][];
        };
        DoneOut: {
            commit: string;
            path: string | null;
            updated_links: string[];
        };
        EditOut: {
            allowed: boolean;
            reason: string | null;
            message: string | null;
        };
        FileDiffOut: {
            path: string;
            old_path: string | null;
            kind: components["schemas"]["FileKind"];
            change: components["schemas"]["ChangeKind"];
            way: components["schemas"]["Way"];
            old_size: number | null;
            new_size: number | null;
            added: number;
            removed: number;
            hunks: components["schemas"]["HunkOut"][];
            cells: components["schemas"]["CellOut"][];
            rows: components["schemas"]["RowOut"][];
            truncated: boolean;
            format_only: boolean;
        };
        /** @enum {string} */
        FileKind: "markdown" | "csv" | "text" | "word" | "slides" | "sheet" | "old_office" | "pdf" | "image" | "other";
        FileOut: {
            path: string;
            kind: components["schemas"]["FileKind"];
            size: number;
            blob_id: string;
        };
        GitMembersOut: {
            rules_url: string;
            unlinked: components["schemas"]["UnlinkedOut"][];
            inherited: components["schemas"]["InheritedOut"][];
        };
        /** @enum {string} */
        GrantLevel: "READ" | "WRITE" | "OWNER";
        HistoryOut: {
            commit: string;
            author: string;
            /** Format: date-time */
            at: string;
            title: string;
            edited_by: string | null;
            source: string | null;
            local: boolean;
            reverts: string | null;
        };
        HistoryPageOut: {
            items: components["schemas"]["HistoryOut"][];
            next: string | null;
        };
        HitOut: {
            /** Format: uuid */
            project_id: string;
            project_name: string;
            path: string;
            kind: components["schemas"]["FileKind"];
            snippet: string;
            in_name: boolean;
            editable: boolean;
        };
        HunkOut: {
            label: string | null;
            old_start: number;
            new_start: number;
            lines: components["schemas"]["LineOut"][];
        };
        InheritedOut: {
            /** Format: uuid */
            uid: string;
            name: string;
            level: components["schemas"]["LevelName"];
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
        IssueOut: {
            /** Format: uuid */
            uid: string;
            name: string;
            leaving: boolean;
            error: string | null;
        };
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
        LineOut: {
            op: components["schemas"]["PartOp"];
            text: string;
            marks: [
                number,
                number
            ][];
        };
        MeOut: {
            uid: string;
            name: string;
            can_create: boolean;
            max_file_bytes: number;
        };
        MemberOut: {
            id: string;
            type: components["schemas"]["MemberType"];
            subject_id: string;
            name: string;
            account: string | null;
            user_type: components["schemas"]["UserType"] | null;
            level: components["schemas"]["GrantLevel"];
            include_sub: boolean;
        };
        /** @enum {string} */
        MemberType: "user" | "dept";
        MembersIn: {
            subjects: components["schemas"]["SubjectIn"][];
            level: components["schemas"]["GrantLevel"];
        };
        MembersOut: {
            items: components["schemas"]["MemberOut"][];
            issues: components["schemas"]["IssueOut"][];
        };
        NewcomerOut: {
            uid: string;
            name: string;
            digital: boolean;
            level: components["schemas"]["LevelName"];
            inherited: boolean;
        };
        /** @enum {string} */
        PartOp: " " | "+" | "-";
        PersonOut: {
            id: string;
            name: string;
            account: string;
            type: components["schemas"]["UserType"];
        };
        PreparedOut: {
            /** Format: uuid */
            project_id: string;
            name: string;
            level: components["schemas"]["LevelName"];
            clone_url: string;
            ssh_url: string;
            branch: string;
            signature: components["schemas"]["SignatureOut"];
        };
        PreviewOut: {
            path: string;
            kind: components["schemas"]["FileKind"];
            size: number;
            blob_id: string;
            commit: string;
            state: components["schemas"]["PreviewState"];
            view: components["schemas"]["View"];
            text: string | null;
            sheets: components["schemas"]["SheetOut"][] | null;
            truncated: boolean;
            reason: string | null;
        };
        /** @enum {string} */
        PreviewState: "ready" | "running" | "failed";
        ProjectHitOut: {
            /** Format: uuid */
            id: string;
            name: string;
            description: string;
            editable: boolean;
        };
        ProjectIn: {
            name: string;
            description?: string;
            visibility?: components["schemas"]["Visibility"];
            repo?: components["schemas"]["RepoIn"] | null;
        };
        ProjectOut: {
            /** Format: uuid */
            id: string;
            name: string;
            description: string;
            visibility: components["schemas"]["Visibility"];
            status: components["schemas"]["ProjectStatus"];
            error: string | null;
            archived: boolean;
            push_rule: components["schemas"]["PushRule"];
            level: components["schemas"]["LevelName"];
            editable: boolean;
            created_by_me: boolean;
            adopted: boolean;
            removable: boolean;
            files: number;
            /** Format: date-time */
            changed_at: string;
        };
        ProjectPatch: {
            name?: string | null;
            description?: string | null;
            visibility?: components["schemas"]["Visibility"] | null;
        };
        /** @enum {string} */
        ProjectStatus: "creating" | "ready" | "missing";
        ProjectsOut: {
            items: components["schemas"]["ProjectOut"][];
            total: number;
        };
        PushIn: {
            /** Format: uuid */
            key: string;
            commit: string;
        };
        /** @enum {string} */
        PushRule: "write" | "owner" | "blocked";
        RenameIn: {
            path: components["schemas"]["Text"];
            expected: components["schemas"]["Text"];
            name: components["schemas"]["Text"];
        };
        ReplaceIn: {
            path: components["schemas"]["Text"];
            file: components["schemas"]["UploadedIn"];
        };
        RepoChoiceOut: {
            /** Format: uuid */
            instance_id: string;
            instance_name: string;
            remote_id: string;
            path: string;
            name: string;
            description: string;
            open_to_all: boolean;
            used: boolean;
            used_by: string | null;
        };
        RepoChoicesOut: {
            items: components["schemas"]["RepoChoiceOut"][];
            has_more: boolean;
            notices: string[];
        };
        RepoIn: {
            /** Format: uuid */
            instance_id: string;
            remote_id: string;
        };
        RepoPreviewOut: {
            path: string;
            name: string;
            open_to_all: boolean;
            push_rule: components["schemas"]["PushRule"];
            used: boolean;
            too_many_files: boolean;
            members: components["schemas"]["NewcomerOut"][];
            unlinked: components["schemas"]["UnlinkedAccountOut"][];
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        /** @enum {string} */
        RowOp: "+" | "-";
        RowOut: {
            sheet: string;
            op: components["schemas"]["RowOp"];
            row: number;
            values: string[];
        };
        SamplePart: {
            op: components["schemas"]["PartOp"];
            text: string;
        };
        SearchOut: {
            projects: components["schemas"]["ProjectHitOut"][];
            items: components["schemas"]["HitOut"][];
            total: number;
            indexing: boolean;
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
        SheetOut: {
            name: string;
            rows: string[][];
            truncated: boolean;
        };
        SignatureOut: {
            author_name: string;
            author_email: string;
            edited_by: string | null;
        };
        StagedOut: {
            id: string;
            name: string;
            size: number;
        };
        StandingOut: {
            undone_by: string | null;
        };
        SubjectIn: {
            type: components["schemas"]["MemberType"];
            /** Format: uuid */
            id: string;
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
        Text: string;
        TextOut: {
            path: string;
            kind: components["schemas"]["FileKind"];
            commit: string;
            blob_id: string;
            text: string;
            offset: number;
            total: number;
        };
        TouchedProjectOut: {
            /** Format: uuid */
            id: string;
            name: string;
            editable: boolean;
        };
        TreeOut: {
            project: components["schemas"]["ProjectOut"];
            commit: string | null;
            /** Format: date-time */
            at: string;
            stale: boolean;
            home: string | null;
            files: components["schemas"]["FileOut"][];
            edit: components["schemas"]["EditOut"];
        };
        UnlinkedAccountOut: {
            username: string;
            role: string;
        };
        UnlinkedOut: {
            username: string;
            role: string;
            inherited: boolean;
        };
        UploadIn: {
            folder?: string;
            files: components["schemas"]["UploadedIn"][];
        };
        UploadedIn: {
            id: components["schemas"]["Text"];
            name: components["schemas"]["Text"];
            expected?: string | null;
        };
        /** @enum {string} */
        UserType: "human" | "digital";
        /** @enum {string} */
        View: "text" | "pdf" | "sheets" | "image" | "none";
        /** @enum {string} */
        Visibility: "public" | "private";
        /** @enum {string} */
        Way: "lines" | "cells" | "size";
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type ArchiveIn = components['schemas']['ArchiveIn'];
export type CellOut = components['schemas']['CellOut'];
export type ChangeKind = components['schemas']['ChangeKind'];
export type ChangedFile = components['schemas']['ChangedFile'];
export type CheckoutOut = components['schemas']['CheckoutOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type ConversationChangeOut = components['schemas']['ConversationChangeOut'];
export type ConversationChangesOut = components['schemas']['ConversationChangesOut'];
export type CountsOut = components['schemas']['CountsOut'];
export type DeleteIn = components['schemas']['DeleteIn'];
export type DeptOut = components['schemas']['DeptOut'];
export type DiffOut = components['schemas']['DiffOut'];
export type DiscardIn = components['schemas']['DiscardIn'];
export type DoneOut = components['schemas']['DoneOut'];
export type EditOut = components['schemas']['EditOut'];
export type FileDiffOut = components['schemas']['FileDiffOut'];
export type FileKind = components['schemas']['FileKind'];
export type FileOut = components['schemas']['FileOut'];
export type GitMembersOut = components['schemas']['GitMembersOut'];
export type GrantLevel = components['schemas']['GrantLevel'];
export type HistoryOut = components['schemas']['HistoryOut'];
export type HistoryPageOut = components['schemas']['HistoryPageOut'];
export type HitOut = components['schemas']['HitOut'];
export type HunkOut = components['schemas']['HunkOut'];
export type InheritedOut = components['schemas']['InheritedOut'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type IssueOut = components['schemas']['IssueOut'];
export type JobsOut = components['schemas']['JobsOut'];
export type LevelIn = components['schemas']['LevelIn'];
export type LevelName = components['schemas']['LevelName'];
export type LineOut = components['schemas']['LineOut'];
export type MeOut = components['schemas']['MeOut'];
export type MemberOut = components['schemas']['MemberOut'];
export type MemberType = components['schemas']['MemberType'];
export type MembersIn = components['schemas']['MembersIn'];
export type MembersOut = components['schemas']['MembersOut'];
export type NewcomerOut = components['schemas']['NewcomerOut'];
export type PartOp = components['schemas']['PartOp'];
export type PersonOut = components['schemas']['PersonOut'];
export type PreparedOut = components['schemas']['PreparedOut'];
export type PreviewOut = components['schemas']['PreviewOut'];
export type PreviewState = components['schemas']['PreviewState'];
export type ProjectHitOut = components['schemas']['ProjectHitOut'];
export type ProjectIn = components['schemas']['ProjectIn'];
export type ProjectOut = components['schemas']['ProjectOut'];
export type ProjectPatch = components['schemas']['ProjectPatch'];
export type ProjectStatus = components['schemas']['ProjectStatus'];
export type ProjectsOut = components['schemas']['ProjectsOut'];
export type PushIn = components['schemas']['PushIn'];
export type PushRule = components['schemas']['PushRule'];
export type RenameIn = components['schemas']['RenameIn'];
export type ReplaceIn = components['schemas']['ReplaceIn'];
export type RepoChoiceOut = components['schemas']['RepoChoiceOut'];
export type RepoChoicesOut = components['schemas']['RepoChoicesOut'];
export type RepoIn = components['schemas']['RepoIn'];
export type RepoPreviewOut = components['schemas']['RepoPreviewOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RowOp = components['schemas']['RowOp'];
export type RowOut = components['schemas']['RowOut'];
export type SamplePart = components['schemas']['SamplePart'];
export type SearchOut = components['schemas']['SearchOut'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SheetOut = components['schemas']['SheetOut'];
export type SignatureOut = components['schemas']['SignatureOut'];
export type StagedOut = components['schemas']['StagedOut'];
export type StandingOut = components['schemas']['StandingOut'];
export type SubjectIn = components['schemas']['SubjectIn'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type Text = components['schemas']['Text'];
export type TextOut = components['schemas']['TextOut'];
export type TouchedProjectOut = components['schemas']['TouchedProjectOut'];
export type TreeOut = components['schemas']['TreeOut'];
export type UnlinkedAccountOut = components['schemas']['UnlinkedAccountOut'];
export type UnlinkedOut = components['schemas']['UnlinkedOut'];
export type UploadIn = components['schemas']['UploadIn'];
export type UploadedIn = components['schemas']['UploadedIn'];
export type UserType = components['schemas']['UserType'];
export type View = components['schemas']['View'];
export type Visibility = components['schemas']['Visibility'];
export type Way = components['schemas']['Way'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
