{{/*
Expand the name of the chart.
*/}}
{{- define "xcarve.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
*/}}
{{- define "xcarve.fullname" -}}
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

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "xcarve.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "xcarve.labels" -}}
helm.sh/chart: {{ include "xcarve.chart" . }}
{{ include "xcarve.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "xcarve.selectorLabels" -}}
app.kubernetes.io/name: {{ include "xcarve.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
CNCjs specific labels
*/}}
{{- define "xcarve.cncjs.labels" -}}
{{ include "xcarve.labels" . }}
app.kubernetes.io/component: cncjs
{{- end }}

{{- define "xcarve.cncjs.selectorLabels" -}}
{{ include "xcarve.selectorLabels" . }}
app.kubernetes.io/component: cncjs
{{- end }}

{{/*
MJPG-Streamer specific labels
*/}}
{{- define "xcarve.mjpgStreamer.labels" -}}
{{ include "xcarve.labels" . }}
app.kubernetes.io/component: mjpg-streamer
{{- end }}

{{- define "xcarve.mjpgStreamer.selectorLabels" -}}
{{ include "xcarve.selectorLabels" . }}
app.kubernetes.io/component: mjpg-streamer
{{- end }}

{{/*
Shell snippet: wait for the camera, then set $node to its device node.
Host /dev is mounted read-only at /host-dev only to resolve the stable by-id
link live; a missing or unplugged camera never creates anything on the host,
the container just waits and retries. V4L can't be opened through that
read-only mount, so use the same node in the container's own /dev
(privileged: a copy of host /dev taken at container start). If the camera
appeared after start it isn't in that copy yet: exit so the kubelet restarts
the container.
*/}}
{{- define "xcarve.mjpgStreamer.findCamera" -}}
link="/host-dev${CAMERA_LINK#/dev}"
until [ -c "$(readlink -f "$link")" ]; do
  echo "Waiting for camera $CAMERA_LINK"
  sleep 5
done
node="/dev$(readlink -f "$link" | sed 's#^/host-dev##')"
if [ ! -c "$node" ]; then
  echo "Camera appeared after container start; restarting to pick up $node"
  exit 1
fi
echo "Using camera $CAMERA_LINK -> $node"
{{- end }}

{{/*
Pendant config.json content: cncjs.pendant.config (values) if set, else the
chart file named by cncjs.pendant.configFile, else empty (the pendant
release's config.example.json is used).
*/}}
{{- define "xcarve.pendantConfig" -}}
{{- $pendant := .Values.cncjs.pendant -}}
{{- if $pendant.config -}}
{{- toPrettyJson $pendant.config -}}
{{- else if $pendant.configFile -}}
{{- .Files.Get $pendant.configFile -}}
{{- end -}}
{{- end }}
