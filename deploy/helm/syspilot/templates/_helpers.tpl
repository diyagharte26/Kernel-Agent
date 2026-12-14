{{- define "syspilot.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "syspilot.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{- define "syspilot.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | quote }}
app.kubernetes.io/name: {{ include "syspilot.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "syspilot.selectorLabels" -}}
app.kubernetes.io/name: {{ include "syspilot.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: engine
{{- end }}

{{- define "syspilot.postgresql.fullname" -}}
{{- printf "%s-postgresql" (include "syspilot.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "syspilot.postgresql.selectorLabels" -}}
app.kubernetes.io/name: {{ include "syspilot.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: postgresql
{{- end }}

{{- define "syspilot.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "syspilot.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{/* The Secret and key that hold the password of the engine's database role. */}}
{{- define "syspilot.db.secretName" -}}
{{- if .Values.postgresql.enabled }}
{{- default (include "syspilot.postgresql.fullname" .) .Values.postgresql.auth.existingSecret }}
{{- else }}
{{- default (printf "%s-database" (include "syspilot.fullname" .)) .Values.externalDatabase.existingSecret }}
{{- end }}
{{- end }}

{{- define "syspilot.db.secretKey" -}}
{{- if .Values.postgresql.enabled }}password{{ else if .Values.externalDatabase.existingSecret }}{{ .Values.externalDatabase.existingSecretKey }}{{ else }}password{{ end }}
{{- end }}

{{/* The address of the database without the password, which libpq takes from PGPASSWORD. */}}
{{- define "syspilot.db.url" -}}
{{- if .Values.postgresql.enabled }}
{{- printf "postgresql://%s@%s:5432/%s" (urlquery .Values.postgresql.auth.username) (include "syspilot.postgresql.fullname" .) (urlquery .Values.postgresql.auth.database) }}
{{- else }}
{{- $db := .Values.externalDatabase }}
{{- $host := required "externalDatabase.host is required when postgresql.enabled is false" $db.host }}
{{- printf "postgresql://%s@%s:%v/%s" (urlquery $db.username) $host $db.port (urlquery $db.database) }}
{{- if $db.sslmode }}?sslmode={{ $db.sslmode }}{{ end }}
{{- end }}
{{- end }}

{{- define "syspilot.publicUrl" -}}
{{- if .Values.engine.publicUrl }}{{ .Values.engine.publicUrl | trimSuffix "/" }}
{{- else if .Values.ingress.enabled }}{{ ternary "https" "http" .Values.ingress.tls.enabled }}://{{ .Values.ingress.host }}
{{- end }}
{{- end }}
