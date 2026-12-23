{{- define "provider-helm.loadClass" -}}
{{- $root := .root -}}
{{- $directory := .directory -}}
{{- $values := $root.Files.Get (printf "%s/meta.yaml" $directory) | fromYaml -}}
{{- $_ := set $values "schema" ($root.Files.Get (printf "%s/schema.yaml" $directory) | fromYaml) -}}
{{- $_ := set $values "plans" ($root.Files.Get (printf "%s/plans.yaml" $directory) | fromYamlArray) -}}
{{- toYaml $values -}}
{{- end -}}

{{- define "provider-helm.iterateClasses" -}}
{{- $root := .root -}}
{{- $body := .body -}}
{{- range $path, $_ := $root.Files.Glob "files/*/meta.yaml" -}}
{{- $directory := dir $path -}}
{{- $values := include "provider-helm.loadClass" (dict "root" $root "directory" $directory) | fromYaml -}}
{{- include $body (dict "root" $root "values" $values "addonName" (base $directory)) -}}
{{- end -}}
{{- end -}}
