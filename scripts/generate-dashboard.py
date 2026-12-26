"""Generate the version-controlled Grafana dashboard Helm template."""
import json
from pathlib import Path

release = '{{ .Release.Name }}'
namespace = '{{ .Release.Namespace }}'
pod = f'namespace="{namespace}",pod=~"{release}-.*",container="demo-api"'
http = f'namespace="{namespace}",service="{release}",route="/work"'
cpu = f'max(sum by (pod) (rate(container_cpu_usage_seconds_total{{{pod}}}[1m]))) * 1000'
memory = f'max(container_memory_working_set_bytes{{{pod}}}) / 1048576'
cpu_request = f'sum(kube_pod_container_resource_requests{{{pod},resource="cpu"}}) * 1000'
memory_request = f'sum(kube_pod_container_resource_requests{{{pod},resource="memory"}}) / 1048576'
latency = f'1000 * histogram_quantile(0.95, sum by (le) (rate(demo_http_request_duration_seconds_bucket{{{http}}}[2m])))'
errors = f'(sum(rate(demo_http_requests_total{{{http},status!~"2..|3.."}}[2m])) or vector(0)) / clamp_min(sum(rate(demo_http_requests_total{{{http}}}[2m])), 0.001) * 100'
cost = f'(({cpu_request}) / 1000 * 0.031611 + ({memory_request}) / 1024 * 0.004237) * 730'
panels = []


def panel(title, kind, x, y, w, h, unit, targets, color):
    item = {'id': len(panels)+1, 'title': title, 'type': kind,
            'gridPos': {'x': x, 'y': y, 'w': w, 'h': h},
            'datasource': {'type': 'prometheus', 'uid': 'prometheus'},
            'fieldConfig': {'defaults': {'unit': unit, 'decimals': 1,
                'color': {'mode': 'fixed', 'fixedColor': color},
                'custom': {'drawStyle': 'line', 'lineWidth': 2, 'fillOpacity': 12,
                           'showPoints': 'never', 'spanNulls': False, 'axisBorderShow': False}},
                'overrides': []},
            'targets': [{'expr': expr, 'legendFormat': label, 'refId': chr(65+i)} for i, (label, expr) in enumerate(targets)]}
    if kind == 'stat':
        item['options'] = {'colorMode': 'background', 'graphMode': 'area',
                           'textMode': 'value_and_name', 'reduceOptions': {'calcs': ['lastNotNull'], 'fields': '', 'values': False}}
    else:
        item['options'] = {'tooltip': {'mode': 'multi', 'sort': 'none'},
                           'legend': {'displayMode': 'list', 'placement': 'bottom', 'calcs': ['lastNotNull']}}
        item['fieldConfig']['overrides'] = [{'matcher': {'id': 'byName', 'options': 'Requested'},
            'properties': [{'id': 'color', 'value': {'mode': 'fixed', 'fixedColor': '#A6B3C9'}},
                           {'id': 'custom.fillOpacity', 'value': 0},
                           {'id': 'custom.lineStyle', 'value': {'fill': 'dash', 'dash': [7, 5]}}]}]
    panels.append(item)
    return item


panel('CPU requested · millicores', 'stat', 0, 0, 6, 4, 'suffix:m', [('CPU requested', cpu_request)], '#A98BDD')
panel('Memory requested · MiB', 'stat', 6, 0, 6, 4, 'suffix: MiB', [('Memory requested', memory_request)], '#E7B999')
panel('p95 latency · SLO < 500 ms', 'stat', 12, 0, 6, 4, 'ms', [('p95 latency', latency)], '#65BDA4')
panel('Estimated request cost / month', 'stat', 18, 0, 6, 4, 'currencyUSD', [('Illustrative reservation cost', cost)], '#7FA7CD')
panel('CPU · usage versus reservation', 'timeseries', 0, 4, 12, 8, 'suffix:m', [('Used', cpu), ('Requested', cpu_request)], '#A98BDD')
panel('Memory · working set versus reservation', 'timeseries', 12, 4, 12, 8, 'suffix: MiB', [('Used', memory), ('Requested', memory_request)], '#65BDA4')
panel('Request rate · controlled traffic', 'timeseries', 0, 12, 8, 7, 'reqps', [('Requests', f'sum(rate(demo_http_requests_total{{{http}}}[1m]))')], '#7FA7CD')
panel('Latency · p95 under load', 'timeseries', 8, 12, 8, 7, 'ms', [('p95', latency), ('SLO', 'vector(500)')], '#A98BDD')
panel('HTTP failure rate · SLO < 1%', 'timeseries', 16, 12, 8, 7, 'percent', [('Failures', errors)], '#E7B999')
panel('Estimated monthly allocation · reference versus current', 'timeseries', 0, 19, 12, 7, 'currencyUSD',
      [('Current', cost), ('Reference 250m / 256Mi', 'vector((0.25 * 0.031611 + 0.25 * 0.004237) * 730)')], '#65BDA4')
panel('CPU reservation utilization', 'timeseries', 12, 19, 12, 7, 'percent', [('Utilization', f'({cpu}) / clamp_min(({cpu_request}), 1) * 100')], '#A98BDD')
panels.append({'id': len(panels)+1, 'title': 'How to read this dashboard', 'type': 'text',
               'gridPos': {'x': 0, 'y': 26, 'w': 24, 'h': 4},
               'options': {'mode': 'markdown', 'content': '**Observe → recommend → validate → approve → Git sync → verify.**\n\nCompare requested capacity with actual usage under the same traffic. Requests affect scheduling; limits remain unchanged. Example prices are $0.031611/core-hour and $0.004237/GiB-hour at 730 hours/month. These are reservation estimates, not a cloud bill. [Open the Reserve control room](http://localhost:8000).'}})
dashboard = {'uid': release+'-finops', 'title': 'Reserve · '+release+' FinOps', 'tags': ['finops', 'reserve'],
             'schemaVersion': 39, 'version': 2, 'refresh': '15s', 'time': {'from': 'now-30m', 'to': 'now'},
             'timezone': 'browser', 'panels': panels,
             'annotations': {'list': [{'builtIn': 1, 'datasource': {'type': 'grafana', 'uid': '-- Grafana --'},
                                       'enable': True, 'hide': False, 'iconColor': '#A98BDD', 'name': 'Deployment events', 'type': 'dashboard'}]}}
content = '{{- if .Values.monitoring.enabled }}\napiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: '+release+'-dashboard\n  labels:\n    grafana_dashboard: "1"\ndata:\n  '+release+'.json: |\n'
content += '\n'.join('    '+line for line in json.dumps(dashboard, indent=2, ensure_ascii=False).splitlines())
content += '\n{{- end }}\n'
Path(__file__).resolve().parents[1].joinpath('charts/demo-app/templates/dashboard.yaml').write_text(content, encoding='utf-8')
print('Generated Grafana dashboard with', len(panels), 'panels')
