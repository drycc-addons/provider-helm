{{- define "generic.name" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "generic.labels" -}}
app.kubernetes.io/name: generic
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "generic.fullname" -}}
{{- printf "%s-generic" (include "generic.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "generic.values" -}}
{{- $defaults := fromYaml `
imagePullPolicy: IfNotPresent
image:
  repository: ""
  tag: ""
replicas: 1
command: []
args: []
env: {}
ports: []
healthCheck: {}
resources: {}
persistence:
  enabled: false
  size: 1Gi
  storageClassName: ""
  mountPath: /data
service:
  enabled: true
  type: ClusterIP
  ports:
    - name: http
      port: 80
      targetPort: 8080
      protocol: TCP
nodeSelector: {}
` -}}
{{- mergeOverwrite $defaults .Values.instance | toYaml -}}
{{- end -}}
