{{/* 镜像：标签给人看，摘要保证拉到的就是签过名的那一份 */}}
{{- define "service.image" -}}
{{ .Values.image.repository }}:{{ .Values.image.tag }}{{ with .Values.image.digest }}@{{ . }}{{ end }}
{{- end }}

{{/* 每个容器都一样的几行 */}}
{{- define "service.container" -}}
image: {{ include "service.image" . | quote }}
imagePullPolicy: IfNotPresent
# 不能提权、根目录只读（整个命名空间按 restricted 校验，00-namespaces.yaml）
securityContext: {allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: {drop: [ALL]}}
# 起不来时把最后几行日志写进 Pod 的状态：kubectl describe 就看得到原因
terminationMessagePolicy: FallbackToLogsOnError
command: [python, -m, {{ printf "atlas_%s" .Values.service }}]
{{- end }}

{{/*
迁移的容器。只有它挂迁移账号：能建表、改表的只有它。
参数：root；memory 上限（和主进程一样）
*/}}
{{- define "service.migrate" -}}
name: migrate
{{ include "service.container" .root }}
args: [migrate]
env:
  # 多租户迁移把已有数据归到哪个企业（apply.sh 按 .env 的 TENANT_BACKFILL_UUID 建；补完就没用了）
  - name: TENANT_BACKFILL_UUID
    valueFrom: {configMapKeyRef: {name: atlas-tenancy, key: backfill_uuid, optional: true}}
volumeMounts:
  - {name: config, mountPath: /etc/atlas-config, readOnly: true}
  - {name: migrate-login, mountPath: /etc/atlas-migrate, readOnly: true}
  - {name: tmp, mountPath: /tmp}
resources: {requests: {cpu: 50m, memory: 128Mi}, limits: {memory: {{ .memory }}}}
{{- end }}

{{/*
起来之前先跑的一步。
params：把系统参数的初始值写进库，只写还没设过的，运营改过的不动。
参数：root、step（migrate、params，或 {name, args}）、memory
*/}}
{{- define "service.step" -}}
{{- if eq (toString .step) "migrate" }}
{{- include "service.migrate" . }}
{{- else }}
{{- $params := eq (toString .step) "params" -}}
name: {{ if $params }}params{{ else }}{{ .step.name }}{{ end }}
{{ include "service.container" .root }}
args: {{ if $params }}[params, seed, /etc/atlas/params.json]{{ else }}{{ toJson .step.args }}{{ end }}
volumeMounts:
  - {name: config, mountPath: /etc/atlas-config, readOnly: true}
  {{- if $params }}
  - {name: params, mountPath: /etc/atlas, readOnly: true}
  {{- end }}
  - {name: tmp, mountPath: /tmp}
resources: {requests: {cpu: 50m, memory: 128Mi}, limits: {memory: {{ .memory }}}}
{{- end }}
{{- end }}

{{/*
配置卷：配置文件 + 挂成文件的机密。数据库、Redis、对象存储的账号由账号任务建好写进 Secret，换口令时文件跟着变，不用重启。
参数：root、load（进程）、login（要不要运行账号；单独的迁移任务不要）
*/}}
{{- define "service.config" -}}
{{- $root := .root }}{{ $name := .root.Values.service -}}
name: config
projected:
  sources:
    - configMap:
        name: {{ .configMap | default (printf "atlas-config-%s" $name) }}
        items:
          - {key: {{ $name }}.yaml, path: {{ $name }}.yaml}
          {{- with .load.overlay }}
          - {key: {{ . }}, path: {{ . }}}
          {{- end }}
    {{- if .login }}
    {{- if $root.Values.database }}
    - secret:
        name: atlas-db-{{ $name }}
        items:
          - {key: username, path: {{ $name }}.secrets/database_user}
          - {key: password, path: {{ $name }}.secrets/database_password}
    {{- end }}
    {{- if $root.Values.redis }}
    - secret:
        name: atlas-redis-{{ $name }}
        items:
          - {key: username, path: {{ $name }}.secrets/redis_user}
          - {key: password, path: {{ $name }}.secrets/redis_password}
    {{- end }}
    {{- if $root.Values.storage }}
    - secret:
        name: atlas-oss-{{ $name }}
        items:
          - {key: username, path: {{ $name }}.secrets/oss_access_key_id}
          - {key: password, path: {{ $name }}.secrets/oss_access_key_secret}
    {{- end }}
    {{- $wanted := .load.secrets | default (keys $root.Values.secrets | sortAlpha) }}
    {{- if and (hasKey .load "secrets") (not .load.secrets) }}{{ $wanted = list }}{{ end }}
    {{- range $field := $wanted }}
    {{- $from := required (printf "%s 用的机密 %s 没有写在 secrets 里" $name $field) (get $root.Values.secrets $field) }}
    - {{ if $from.secret }}secret{{ else }}configMap{{ end }}:
        name: {{ $from.secret | default $from.configMap }}
        {{- if $from.optional }}
        optional: true
        {{- end }}
        items: [{key: {{ $from.key }}, path: {{ $name }}.secrets/{{ $field }}}]
    {{- end }}
    {{- end }}
{{- end }}

{{/*
一个进程的 Pod。
参数：root、name（进程名）、load（进程）
*/}}
{{- define "service.pod" -}}
{{- $root := .root }}{{ $load := .load }}{{ $values := .root.Values -}}
{{- $steps := list }}
{{- range $step := $load.init | default (list "migrate" "params") }}
{{- $skip := or (and (eq (toString $step) "migrate") (or (not $values.database) (eq $values.migrate "job"))) (and (eq (toString $step) "params") (not $values.params)) }}
{{- if not $skip }}{{ $steps = append $steps $step }}{{ end }}
{{- end }}
{{- if $load.schedule }}{{ $steps = list }}{{ end -}}
# 普通用户；能写的只有 /tmp 和下面另要的临时目录
securityContext: {runAsNonRoot: true, runAsUser: 10001, runAsGroup: 10001, fsGroup: 10001, seccompProfile: {type: RuntimeDefault}}
# 不要 K8s 按同名 Service 塞进来的环境变量
enableServiceLinks: false
{{- if $load.access }}
serviceAccountName: atlas-{{ .name }}
{{- else }}
automountServiceAccountToken: false
{{- end }}
{{- with $load.grace }}
terminationGracePeriodSeconds: {{ . }}
{{- end }}
{{- with $steps }}
initContainers:
  {{- range . }}
  - {{ include "service.step" (dict "root" $root "step" . "memory" $load.memory.limit) | nindent 4 | trim }}
  {{- end }}
{{- end }}
containers:
  - name: {{ $load.container | default .name }}
    {{- include "service.container" $root | nindent 4 }}
    args: {{ toJson ($load.args | default (list "serve")) }}
    {{- if not $load.schedule }}
    ports:
      {{- with $load.port }}
      - {containerPort: {{ . }}, name: http}
      {{- end }}
      - {containerPort: 9464, name: metrics}
    {{- end }}
    {{- if $load.podIp }}
    env:
      - name: POD_IP
        valueFrom: {fieldRef: {fieldPath: status.podIP}}
    {{- end }}
    volumeMounts:
      - {name: config, mountPath: /etc/atlas-config, readOnly: true}
      - {name: tmp, mountPath: /tmp}
      {{- range $volume, $dir := $load.scratch }}
      - {name: {{ $volume }}, mountPath: {{ $dir.path }}}
      {{- end }}
      {{- range $volume, $file := $load.files }}
      - {name: {{ $volume }}, mountPath: {{ $file.dir }}, readOnly: true}
      {{- end }}
    {{- with $load.port }}
    # 停机交接期间返回 503，据此不再把新请求发过来
    readinessProbe: {httpGet: {path: /readyz, port: {{ . }}}, periodSeconds: 5}
    # 启动慢（同时起很多 Pod）最多等 5 分钟；起来以后连续 1 分钟没应答才算卡死、重启它。
    # ★ 存活只问进程能不能应答，不查库：库一抖就重启所有服务只会更糟
    startupProbe: {httpGet: {path: /healthz, port: {{ . }}}, periodSeconds: 5, failureThreshold: 60}
    livenessProbe: {httpGet: {path: /healthz, port: {{ . }}}, periodSeconds: 10, timeoutSeconds: 5, failureThreshold: 6}
    {{- end }}
    resources:
      requests: {cpu: {{ $load.cpu | default "50m" }}, memory: {{ $load.memory.request }}}
      limits: {memory: {{ $load.memory.limit }}{{ with $load.cpuLimit }}, cpu: {{ . | quote }}{{ end }}}
volumes:
  - {name: tmp, emptyDir: {sizeLimit: {{ $load.tmp | default "128Mi" }}}}
  {{- if has "migrate" $steps }}
  - {name: migrate-login, secret: {secretName: atlas-db-{{ $values.service }}-migrate}}
  {{- end }}
  {{- if has "params" $steps }}
  - {name: params, configMap: {name: atlas-params-{{ $values.service }}}}
  {{- end }}
  - {{ include "service.config" (dict "root" $root "load" $load "login" true) | nindent 4 | trim }}
  {{- range $volume, $dir := $load.scratch }}
  - {name: {{ $volume }}, emptyDir: {sizeLimit: {{ $dir.size }}}}
  {{- end }}
  {{- range $volume, $file := $load.files }}
  - {name: {{ $volume }}, secret: {secretName: {{ $file.secret }}, defaultMode: 0400, items: [{key: {{ $file.key }}, path: {{ $volume }}}]}}
  {{- end }}
{{- end }}
