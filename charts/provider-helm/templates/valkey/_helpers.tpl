{{- define "valkey.name" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "valkey.labels" -}}
app.kubernetes.io/name: valkey
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "valkey.tlsSecretName" -}}
{{- printf "%s-tls" (include "valkey.name" .) -}}
{{- end -}}

{{- define "valkey.values" -}}
{{- $defaults := fromYaml `
imagePullPolicy: IfNotPresent
shards: 1
replicas: 2
workloadType: StatefulSet
config: {}
persistence:
  enabled: true
  size: 1Gi
  storageClassName: ""
  reclaimPolicy: Retain
resources: {}
exporter:
  enabled: true
  resources: {}
tls:
  enabled: false
  certValidityDays: 36500
users: []
nodeSelector: {}
` -}}
{{- mergeOverwrite $defaults .Values.instance | toYaml -}}
{{- end -}}
