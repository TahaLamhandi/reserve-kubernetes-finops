"""Verify a local Git -> SHA image -> Argo CD -> rollback -> recovery pipeline.

The local Git daemon must be reachable on the kind Docker network. This is a
local acceptance path; it does not claim GitHub Actions or GHCR execution.
"""
import argparse
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import Request, urlopen
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'apps/demo-api'))
from app.validation import summary, validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kubeconfig', default='.local/witness.kubeconfig')
    parser.add_argument('--context', default='kind-witness')
    parser.add_argument('--cluster', default='witness')
    parser.add_argument('--release', default='witness-app')
    parser.add_argument('--repository-url', required=True)
    parser.add_argument('--report', default='.local/final-validation/validation.json')
    parser.add_argument('--proposal', default='.local/final-proposal.json')
    parser.add_argument('--candidate', default='.local/final-candidate/values.yaml')
    args = parser.parse_args()
    directory = ROOT / '.local/gitops'
    source = directory / 'source'
    bare = directory / 'repositories/finops.git'
    evidence = ROOT / '.local/final-delivery'
    evidence.mkdir(parents=True, exist_ok=True)
    report = json.loads((ROOT / args.report).read_text(encoding='utf-8'))
    proposal = json.loads((ROOT / args.proposal).read_text(encoding='utf-8'))
    access = json.loads((ROOT / '.local/access.json').read_text())
    kube = ['kubectl', '--kubeconfig', args.kubeconfig, '--context', args.context]
    if not report.get('passed') or not proposal.get('approved_for_test'):
        raise SystemExit('Passing load evidence and an eligible recorded recommendation are required')
    expected = proposal['candidate']
    if report['resources'][2:] != [expected['cpu_millicores'], expected['memory_mib']]:
        raise SystemExit('Evidence does not match the recorded proposal')

    def command(parts, check=True):
        result = subprocess.run(list(map(str, parts)), cwd=ROOT, text=True, capture_output=True)
        if check and result.returncode:
            raise RuntimeError(f'{parts[0]} failed: {result.stderr[-2500:]} {result.stdout[-1000:]}')
        return result.stdout.strip()

    def api(path, payload=None):
        # Each short-lived forward binds to the current pod after Argo replaces it.
        with (evidence / 'api-forward.log').open('a') as log:
            process = subprocess.Popen(kube + ['-n', 'demo', 'port-forward', 'service/'+args.release, '18000:80'],
                                       cwd=ROOT, stdout=log, stderr=log,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            try:
                for attempt in range(40):
                    try:
                        urlopen('http://localhost:18000/healthz', timeout=1).close()
                        break
                    except Exception:
                        time.sleep(0.3)
                request = Request('http://localhost:18000'+path, data=json.dumps(payload).encode() if payload is not None else None,
                                  headers={'Content-Type': 'application/json', 'Authorization': 'Bearer '+access['FINOPS_REVIEWER_TOKEN']},
                                  method='POST' if payload is not None else 'GET')
                with urlopen(request, timeout=20) as response:
                    return json.load(response)
            finally:
                process.terminate()
                process.wait(timeout=10)

    def progress(message):
        print(message, flush=True)

    identity = proposal['id']
    record = api('/api/recommendations/'+identity)
    if record['status'] == 'proposed':
        api('/api/recommendations/'+identity+'/validation', report)
        record = api('/api/recommendations/'+identity)
    if record['status'] == 'validated':
        api('/api/recommendations/'+identity+'/approve', {})
    if api('/api/recommendations/'+identity)['status'] != 'approved':
        raise SystemExit('Recommendation did not pass review')
    progress('Measured recommendation validated and approved for this authorized local demonstration.')

    if source.exists():
        raise SystemExit('The isolated source snapshot already exists; inspect .local/gitops/source before starting another delivery.')
    source.mkdir(parents=True)
    files = command(['git', '-c', 'safe.directory='+ROOT.as_posix(), 'ls-files', '--cached', '--others', '--exclude-standard']).splitlines()
    for name in files:
        original = (ROOT / name).resolve()
        if not original.is_relative_to(ROOT) or not original.is_file():
            continue
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original, target)
    command(['git', 'init', '-b', 'main', source])

    def git(*parts):
        return command(['git', '-c', 'user.name=FinOps local demonstration', '-c', 'user.email=finops@localhost', '-C', source, *parts])

    def commit(message):
        git('add', '--all')
        git('commit', '-m', message)
        return git('rev-parse', 'HEAD')

    source_sha = commit('Application source for the verified local FinOps demonstration')
    image = 'witness-app:'+source_sha
    progress('Building immutable source image '+image)
    command(['docker', 'build', '-t', image, source / 'apps/demo-api'])
    kind = ROOT / '.tools/kind.exe' if os.name == 'nt' else 'kind'
    command([kind, 'load', 'docker-image', image, '--name', args.cluster])
    values_path = source / 'charts/demo-app/values.yaml'
    values = yaml.safe_load(values_path.read_text())
    values['image']['repository'] = 'witness-app'
    values['image']['tag'] = source_sha
    values['monitoring']['enabled'] = True
    values['vpa']['enabled'] = True
    values['persistence']['enabled'] = True
    values['auth']['existingSecret'] = 'finops-access'
    values_path.write_text(yaml.safe_dump(values, sort_keys=False))
    baseline_requests = report['resources'][:2]
    baseline_values = {'resources': {'requests': {'cpu': str(baseline_requests[0])+'m', 'memory': str(baseline_requests[1])+'Mi'}}}
    candidate_path = source / 'charts/demo-app/values-candidate.yaml'
    candidate_path.write_text(yaml.safe_dump(baseline_values))
    baseline_sha = commit('Approved baseline with a source-SHA image and persistent review history')
    shutil.copy2(ROOT / args.candidate, candidate_path)
    candidate_sha = commit('Deploy the measured and load-validated resource recommendation')
    git('remote', 'add', 'origin', str(bare))
    git('push', 'origin', 'main')
    state = {'source_revision': source_sha, 'baseline_revision': baseline_sha,
             'candidate_revision': candidate_sha, 'image': image, 'repository': args.repository_url}
    (evidence / 'revisions.json').write_text(json.dumps(state, indent=2))

    def apply(manifest):
        subprocess.run(kube + ['apply', '-f', '-'], cwd=ROOT, input=json.dumps(manifest), text=True, check=True)

    project = yaml.safe_load((ROOT / 'gitops/project.yaml').read_text())
    project['spec']['sourceRepos'] = [args.repository_url]
    apply(project)
    application = yaml.safe_load((ROOT / 'gitops/application.yaml').read_text())
    application['metadata']['name'] = args.release
    application['spec']['source']['repoURL'] = args.repository_url
    application['spec']['source']['targetRevision'] = baseline_sha
    application['spec']['source']['helm']['releaseName'] = args.release
    application['spec']['source']['helm']['parameters'] = [
        {'name': 'image.repository', 'value': 'witness-app'}, {'name': 'image.tag', 'value': source_sha},
        {'name': 'monitoring.enabled', 'value': 'true'}, {'name': 'vpa.enabled', 'value': 'true'},
        {'name': 'persistence.enabled', 'value': 'true'}, {'name': 'auth.existingSecret', 'value': 'finops-access'}]
    apply(application)

    def sync(revision, label):
        progress('Argo CD '+label+' sync: '+revision)
        patch = {'spec': {'source': {'targetRevision': revision}},
                 'operation': {'sync': {'revision': revision, 'prune': False, 'syncStrategy': {'apply': {}}}}}
        command(kube + ['-n', 'argocd', 'patch', 'application', args.release, '--type=merge', '-p', json.dumps(patch)])
        for attempt in range(90):
            status = json.loads(command(kube + ['-n', 'argocd', 'get', 'application', args.release, '-o', 'json'])).get('status', {})
            operation = status.get('operationState', {})
            if operation.get('phase') in ('Failed', 'Error') and operation.get('operation', {}).get('sync', {}).get('revision') == revision:
                raise RuntimeError(operation.get('message', 'Argo sync failed'))
            if (operation.get('phase') == 'Succeeded' and status.get('sync', {}).get('revision') == revision
                    and status.get('health', {}).get('status') == 'Healthy'):
                (evidence / ('argo-'+label+'.json')).write_text(json.dumps(status, indent=2))
                return
            time.sleep(2)
        raise RuntimeError('Argo did not reach Healthy at the requested Git revision')

    def load(label):
        service = command(kube + ['-n', 'demo', 'get', 'service', args.release, '-o', 'jsonpath={.spec.clusterIP}'])
        parts = ['docker', 'run', '--rm', '--network', 'container:'+args.cluster+'-control-plane']
        if os.name != 'nt':
            parts += ['--user', f'{os.getuid()}:{os.getgid()}']
        parts += ['-e', 'BASE_URL=http://'+service, '-e', 'DURATION=30s', '-v', str(ROOT / 'load')+':/scripts:ro',
                  '-v', str(evidence)+':/results', 'grafana/k6:0.56.0', 'run', '--quiet', '--summary-export', '/results/'+label+'.json', '/scripts/work.js']
        progress('Verifying '+label+' with 30 seconds of steady load')
        output = command(parts)
        (evidence / (label+'.log')).write_text(output)
        measurement = summary(json.loads((evidence / (label+'.json')).read_text()))
        validate(measurement, measurement, report['resources'])
        return measurement

    try:
        sync(baseline_sha, 'baseline')
        sync(candidate_sha, 'candidate')
        report['initial_deployment_verification'] = load('candidate-verification')
        sync(baseline_sha, 'git-rollback')
        report['git_rollback_verification'] = load('git-recovery')
        sync(candidate_sha, 'final')
        report['verification'] = load('final-verification')
    except Exception:
        sync(baseline_sha, 'failure-recovery')
        raise
    report['recommendation'] = proposal
    report['delivery'] = {'mode': 'local_argo', 'revision': candidate_sha, 'source_revision': source_sha,
                          'baseline_revision': baseline_sha, 'repository': args.repository_url,
                          'image': image, 'git_rollback_verified': True, 'github_verified': False}
    report['created_at'] = datetime.now(timezone.utc).isoformat()
    receipt = api('/api/recommendations/'+identity+'/deployment', report)
    report['run_id'] = receipt['id']
    (evidence / 'result.json').write_text(json.dumps(report, indent=2))
    shutil.copy2(ROOT / args.candidate, ROOT / 'charts/demo-app/values-candidate.yaml')
    progress('Local GitOps pipeline verified. Final application is optimized, healthy, and its dashboard receipt is persisted.')
    print(json.dumps(report['delivery'], indent=2), flush=True)


if __name__ == '__main__':
    main()
