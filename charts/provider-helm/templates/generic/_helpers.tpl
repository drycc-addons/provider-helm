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

{{- define "generic.validate" -}}
{{- $values := . -}}
{{- range $values.ports -}}
{{- if not (hasKey . "containerPort") -}}
{{- fail "generic containerPort is required for every container port" -}}
{{- end -}}
{{- end -}}
{{- if eq (len $values.service.ports) 0 -}}
{{- fail "generic service.ports must contain at least one port" -}}
{{- end -}}
{{- range $values.service.ports -}}
{{- if not (hasKey . "port") -}}
{{- fail "generic service port is required for every Service port" -}}
{{- end -}}
{{- end -}}
{{- range $probeName := list "liveness" "readiness" -}}
{{- $probe := index $values.healthCheck $probeName -}}
{{- if $probe -}}
{{- $handlers := list -}}
{{- range $handlerName := list "exec" "httpGet" "tcpSocket" -}}
{{- if hasKey $probe $handlerName -}}
{{- $handlers = append $handlers $handlerName -}}
{{- end -}}
{{- end -}}
{{- if ne (len $handlers) 1 -}}
{{- fail (printf "generic %s probe must define exactly one of exec, httpGet, tcpSocket" $probeName) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}
