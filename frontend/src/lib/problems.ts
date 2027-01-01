// Turns findings (one per object) into problems (one per thing to fix): groups them by check
// and workload, and words each one so that its title names the object and the fact.
import type { ClusterMap, Finding, MapPod, Severity } from '../api/types'
import { SEVERITY_ORDER } from '../api/types'
import { plural, shortNode } from './text'
import { duration } from './time'

export interface Step {
  text: string
  command?: string
}

export interface Fact {
  label: string
  value: string
}

export interface Problem {
  /** Id of the first finding. Any finding's id opens the problem. */
  id: string
  findings: Finding[]
  severity: Severity
  title: string
  short: string
  cause: string
  steps: Step[]
  facts: Fact[]
  logs: { title: string; text: string }[]
  where: string
}

type Wording = Pick<Problem, 'title' | 'short' | 'steps'> & { cause?: string }

interface Workload {
  kind: string
  name: string
}

// Problems with one cause for the whole cluster, however many objects they affect.
const CLUSTER_WIDE = new Set(['workload.noresources', 'eks.ebs_csi'])
const CAN_ROLL_BACK = new Set(['Deployment', 'StatefulSet', 'DaemonSet'])

const podKey = (namespace: string | null, name: string) => `${namespace}/${name}`

export function indexPods(map: ClusterMap | undefined): Map<string, MapPod> {
  const pods = [...(map?.nodes ?? []).flatMap((n) => n.pods), ...(map?.waiting ?? [])]
  return new Map(pods.map((p) => [podKey(p.namespace, p.name), p]))
}

function workloadOf(finding: Finding, pods: Map<string, MapPod>): Workload {
  const { kind, namespace, name } = finding.resource
  // The backend names the workload in `problem`, which outlives the pod it was found on.
  const parts = finding.problem?.split('|')
  if (parts?.length === 4) return { kind: parts[2], name: parts[3] }
  const pod = kind === 'Pod' ? pods.get(podKey(namespace, name)) : undefined
  return pod ? { kind: pod.workload_kind, name: pod.workload } : { kind, name }
}

export function groupFindings(findings: Finding[], pods: Map<string, MapPod>): Problem[] {
  const groups = new Map<string, Finding[]>()
  for (const finding of findings) {
    const { namespace } = finding.resource
    const workload = workloadOf(finding, pods)
    const key = CLUSTER_WIDE.has(finding.check_id)
      ? finding.check_id
      : [finding.check_id, namespace, workload.kind, workload.name].join('|')
    const group = groups.get(key)
    if (group) group.push(finding)
    else groups.set(key, [finding])
  }
  const rank = (p: Problem) => SEVERITY_ORDER.indexOf(p.severity)
  return [...groups.values()]
    .map((group) => describe(group, pods))
    .sort(
      (a, b) =>
        rank(a) - rank(b) ||
        b.findings.length - a.findings.length ||
        a.title.localeCompare(b.title),
    )
}

export function matches(problem: Problem, query: string): boolean {
  const needle = query.trim().toLowerCase()
  if (!needle) return true
  const words = [
    problem.title,
    problem.short,
    problem.where,
    ...problem.findings.flatMap((f) => [f.check_id, f.title, f.resource.kind, f.resource.name]),
  ]
  return words.join(' ').toLowerCase().includes(needle)
}

export function describe(findings: Finding[], pods: Map<string, MapPod>): Problem {
  const first = findings[0]
  const wording = (WORDINGS[first.check_id] ?? plainWording)(first, findings, workloadOf(first, pods))
  return {
    id: first.id,
    findings,
    severity: first.severity,
    title: wording.title,
    short: wording.short,
    cause: wording.cause ?? wording.short,
    steps: wording.steps,
    ...readEvidence(first),
    where: whereIs(findings),
  }
}

function whereIs(findings: Finding[]): string {
  const namespaces = [...new Set(findings.flatMap((f) => f.resource.namespace ?? []))]
  const kinds = [...new Set(findings.map((f) => f.resource.kind))]
  const kind = kinds.length === 1 ? (KIND_WORDS[kinds[0]] ?? 'object') : 'workload'
  const shown =
    namespaces.length > 2 ? plural(namespaces.length, 'namespace') : namespaces.join(', ')
  return [shown, plural(findings.length, kind)].filter(Boolean).join(' · ')
}

const KIND_WORDS: Record<string, string> = {
  Pod: 'pod',
  Node: 'node',
  Service: 'service',
  ServiceAccount: 'service account',
  PersistentVolumeClaim: 'volume claim',
  Deployment: 'workload',
  StatefulSet: 'workload',
  DaemonSet: 'workload',
  ConfigMap: 'config map',
  CustomResourceDefinition: 'resource type',
  Subnet: 'subnet',
  EksCluster: 'cluster',
  EksAddon: 'add-on',
  EksNodegroup: 'node group',
  Ingress: 'ingress',
  Job: 'job',
  CronJob: 'cron job',
  HorizontalPodAutoscaler: 'autoscaler',
  ValidatingWebhookConfiguration: 'webhook',
  MutatingWebhookConfiguration: 'webhook',
}

// ---- Wording per check. Evidence shapes are documented in docs/checks.md. ----

const str = (f: Finding, key: string) => {
  const value = f.evidence[key]
  return value === null || value === undefined ? '' : String(value)
}
const list = (f: Finding, key: string) => {
  const value = f.evidence[key]
  return Array.isArray(value) ? value.map(String) : []
}
const ns = (f: Finding) => (f.resource.namespace ? ` -n ${f.resource.namespace}` : '')
const freeAddresses = (f: Finding) => {
  const n = Number(f.evidence.available_ip_address_count)
  return `${n} free IP address${n === 1 ? '' : 'es'}`
}
const describePod = (f: Finding) => `kubectl describe pod ${f.resource.name}${ns(f)}`

type Worder = (first: Finding, all: Finding[], workload: Workload) => Wording

const plainWording: Worder = (f) => ({
  title: f.title,
  short: f.probable_cause,
  steps: [{ text: f.remediation }],
})

const WORDINGS: Record<string, Worder> = {
  'pod.crashloop': (f, all, w) => {
    const restarts = Math.max(...all.map((x) => Number(x.evidence.restart_count) || 0))
    const code = str(f, 'last_exit_code')
    const container = str(f, 'container')
    const exits = code ? `exits with code ${code}` : 'keeps exiting'
    return {
      title: `${w.name} keeps crashing`,
      short: `Container “${container}” ${exits} and has restarted ${plural(restarts, 'time')}.`,
      cause:
        `Container “${container}” ${exits} soon after it starts, so Kubernetes keeps ` +
        'restarting it.' +
        (str(f, 'log_excerpt') ? ' The last log lines below usually name the reason.' : ''),
      steps: [
        {
          text: 'Read the full log of the run that crashed.',
          command: `kubectl logs ${f.resource.name}${ns(f)} -c ${container} --previous`,
        },
        ...(CAN_ROLL_BACK.has(w.kind)
          ? [
              {
                text: 'Check what changed in the last releases.',
                command: `kubectl rollout history ${w.kind.toLowerCase()}/${w.name}${ns(f)}`,
              },
              {
                text: 'If the latest release caused it, go back to the one before.',
                command: `kubectl rollout undo ${w.kind.toLowerCase()}/${w.name}${ns(f)}`,
              },
            ]
          : []),
        {
          text: 'Otherwise look for a missing setting or secret, or a service it depends on that is down.',
          command: describePod(f),
        },
      ],
    }
  },
  'pod.oomkilled': (f, _all, w) => ({
    title: `${w.name} ran out of memory`,
    short: `Container “${str(f, 'container')}” went over its memory limit and was killed.`,
    steps: [
      {
        text: 'Compare the memory it uses now with its limit.',
        command: `kubectl top pod ${f.resource.name}${ns(f)} --containers`,
      },
      { text: 'Find the limit that is set.', command: describePod(f) },
      { text: 'Raise the limit if the app really needs more. If its use only ever grows, look for a memory leak.' },
    ],
  }),
  'pod.imagepull': (f, _all, w) => ({
    title: `${w.name} cannot download its image`,
    short: `The image ${str(f, 'image')} could not be downloaded.`,
    steps: [
      { text: 'Read the registry’s answer.', command: describePod(f) },
      { text: 'Check the image name and tag for typing mistakes, and that the image exists in the registry.' },
      {
        text: 'For a private registry, check that the pod has a pull secret and that it has not expired.',
        command: `kubectl get pod ${f.resource.name}${ns(f)} -o jsonpath='{.spec.imagePullSecrets}'`,
      },
    ],
  }),
  'pod.probes': (f, _all, w) => ({
    title: `${w.name} keeps failing its liveness probe`,
    short: 'Kubernetes thinks the app is stuck and keeps restarting it.',
    steps: [
      { text: 'See the probe’s settings and why it failed.', command: describePod(f) },
      { text: 'Check that the app really answers on the probe’s path and port.' },
      { text: 'If the app starts slowly, give it more time with `initialDelaySeconds` or a startup probe.' },
    ],
  }),
  'pod.pending.resources': (f, _all, w) => {
    const short = list(f, 'short_of').map((r) => (r === 'cpu' ? 'CPU' : r))
    const what = short.filter((r) => r !== 'pods').join(' and ')
    return {
      title: `No node has room for ${w.name}`,
      short: what
        ? `It asks for more ${what} than any node has free, so it cannot start.`
        : 'Every node that could run it already has as many pods as it may.',
      steps: [
        { text: 'See how much it asks for and what the scheduler answered.', command: describePod(f) },
        { text: 'See how much each node has left.', command: 'kubectl describe nodes' },
        { text: 'Lower the pod’s requests if the app does not need them, or add a node.' },
      ],
    }
  },
  'pod.pending.scheduling': (f, _all, w) => ({
    title: f.evidence.classified
      ? `Placement rules keep ${w.name} off every node`
      : `${w.name} cannot be placed on a node`,
    short: f.evidence.classified
      ? 'No node matches its selector, affinity or tolerations, so it cannot start.'
      : 'The scheduler could not place it. Its message below says why.',
    steps: [
      { text: 'See the rules the pod asks for.', command: describePod(f) },
      {
        text: 'Compare them with the labels and taints on the nodes.',
        command: 'kubectl get nodes --show-labels',
      },
      { text: 'Correct the selector, add a toleration, or add a node that matches.' },
    ],
  }),
  'pvc.unbound': (f) => ({
    title: `Volume claim ${f.resource.name} is still waiting for storage`,
    short: `Storage class “${str(f, 'storage_class')}” has not created a volume for it.`,
    steps: [
      { text: 'Read what the storage class reported.', command: `kubectl describe pvc ${f.resource.name}${ns(f)}` },
      { text: `Check that its provisioner, ${str(f, 'provisioner')}, is installed and running.` },
      { text: 'Check that there is enough free capacity and quota.' },
    ],
  }),
  'node.notready': (f) => {
    const node = shortNode(f.resource.name)
    const describeNode = `kubectl describe node ${f.resource.name}`
    if (str(f, 'ready_condition') !== 'True') {
      return {
        title: `Node ${node} is not ready`,
        short: 'Kubernetes lost contact with it or its agent is unhealthy. Its pods may be down.',
        steps: [
          { text: 'See what the node last reported.', command: describeNode },
          { text: 'Check that the machine is running and can reach the cluster.' },
          { text: 'Read the kubelet log on the node.', command: 'journalctl -u kubelet --since "1 hour ago"' },
          { text: 'If it does not recover, replace the node.' },
        ],
      }
    }
    const pressures = JSON.stringify(f.evidence.pressure_conditions ?? '')
    const what = pressures.includes('Disk')
      ? 'disk'
      : pressures.includes('Memory')
        ? 'memory'
        : 'process IDs'
    return {
      title: `Node ${node} is running out of ${what}`,
      short: 'Kubernetes stops placing new pods here and may evict the ones that are running.',
      steps: [
        { text: 'See what is running there and what the node reports.', command: describeNode },
        {
          text: 'Move its pods to other nodes. This restarts them and deletes their temporary (emptyDir) data.',
          command: `kubectl drain ${f.resource.name} --ignore-daemonsets --delete-emptydir-data`,
        },
        { text: `Free up ${what}, or replace the node with a larger one.` },
      ],
    }
  },
  'svc.noendpoints': (f) => {
    const selector = Object.entries((f.evidence.selector ?? {}) as Record<string, string>)
      .map(([k, v]) => `${k}=${v}`)
      .join(',')
    return {
      title: `Service ${f.resource.name} has nothing behind it`,
      short: 'No ready pod matches its selector, so every request to it fails.',
      steps: [
        { text: 'Look for the pods it should send traffic to.', command: `kubectl get pods -l ${selector}${ns(f)}` },
        { text: 'If there are none, check that the app is deployed and that its labels match the selector exactly.' },
        { text: 'If there are some, find out why they are not ready.' },
      ],
    }
  },
  'dns.coredns': (f) => ({
    title: f.evidence.deployment_present === false ? 'Cluster DNS is missing' : 'Cluster DNS is not healthy',
    short: 'Apps may be unable to find each other or the internet by name.',
    steps: [
      { text: 'See whether CoreDNS is running.', command: 'kubectl get deployment coredns -n kube-system' },
      {
        text: 'If its pods crash, read why.',
        command: 'kubectl logs -n kube-system -l k8s-app=kube-dns --previous',
      },
      { text: 'Common reasons are a mistake in its Corefile, a memory limit that is too low, or a scale of 0.' },
    ],
  }),
  'workload.noresources': (f, all) => ({
    title:
      all.length === 1
        ? `${f.resource.name} has no CPU or memory settings`
        : `${all.length} workloads have no CPU or memory settings`,
    short: 'Kubernetes cannot plan for them, and one can take memory that others need.',
    steps: [
      { text: 'See what the pods really use.', command: `kubectl top pod${ns(f)} --containers` },
      { text: 'Set `resources.requests` a little above that, and a memory limit, for every container listed.' },
    ],
  }),
  'api.deprecated': (f) => ({
    title: `${str(f, 'kind')} still offers the outdated version ${str(f, 'deprecated_version')}`,
    short: `${f.resource.name} marks this version as deprecated, and it can be removed in an update.`,
    steps: [
      { text: 'Find the objects that use it.', command: `kubectl get ${f.resource.name} --all-namespaces` },
      { text: 'Move your manifests to a newer version that the resource type also serves.' },
      { text: 'Then stop serving the old version in the resource definition.' },
    ],
  }),
  'eks.version': (f) => {
    const version = str(f, 'cluster_version')
    if (f.evidence.addon) {
      const addon = str(f, 'addon')
      return {
        title: `Add-on ${addon} is too old for Kubernetes ${version}`,
        short: `It is at ${str(f, 'addon_version')}. The oldest version that fits is ${str(f, 'min_compatible_version')}.`,
        steps: [
          {
            text: 'List the versions that fit.',
            command: `aws eks describe-addon-versions --addon-name ${addon} --kubernetes-version ${version}`,
          },
          { text: 'Update the add-on to one of them in the AWS console or with `eksctl update addon`.' },
        ],
      }
    }
    const days = Number(f.evidence.days_remaining)
    const past = f.evidence.past_standard_support === true
    return {
      title:
        past || !f.evidence.days_remaining
          ? `Kubernetes ${version} is past standard support`
          : `Kubernetes ${version} leaves standard support in ${plural(days, 'day')}`,
      short: f.probable_cause,
      steps: [
        {
          text: 'See what would block an upgrade.',
          command: `aws eks list-insights --cluster-name ${f.resource.name}`,
        },
        {
          text: 'Upgrade one minor version at a time. Without `--approve` this only shows the plan.',
          command: `eksctl upgrade cluster --name ${f.resource.name}`,
        },
        { text: 'Then update the add-ons and the node groups.' },
      ],
    }
  },
  'eks.cni.ip_exhaustion': (f) => {
    if (f.resource.kind === 'Node') {
      return {
        title: `Node ${shortNode(f.resource.name)} has no IP address left for new pods`,
        short: `${plural(list(f, 'waiting_pods').length, 'pod')} on it cannot start.`,
        steps: [
          { text: 'See how many addresses are free in each subnet.', command: `aws ec2 describe-subnets --query 'Subnets[].[SubnetId,AvailableIpAddressCount]'` },
          { text: 'Add nodes, or use a larger instance type.' },
          { text: 'Or turn on prefix delegation in the VPC CNI, which gives each node more addresses.' },
        ],
      }
    }
    const zone = str(f, 'availability_zone')
    return {
      title: `Subnet ${f.resource.name} has ${freeAddresses(f)} left`,
      short: `New pods and nodes${zone ? ` in ${zone}` : ''} may soon fail to start.`,
      steps: [
        {
          text: 'See what is using the addresses.',
          command: `aws ec2 describe-network-interfaces --filters Name=subnet-id,Values=${f.resource.name} --query 'NetworkInterfaces[].Description'`,
        },
        { text: 'Delete network interfaces that nothing uses any more.' },
        { text: 'Add a larger subnet in the same zone and use it for the node group.' },
      ],
    }
  },
  'eks.auth': (f) => {
    const missing = list(f, 'missing_role_arns').length
    return {
      title: f.evidence.parse_error
        ? 'The aws-auth access map cannot be read'
        : `aws-auth is missing ${plural(missing, 'node role')}`,
      short: 'Nodes that use the role may be unable to join the cluster.',
      steps: [
        { text: 'Look at the current map.', command: 'kubectl get configmap aws-auth -n kube-system -o yaml' },
        {
          text: f.evidence.parse_error
            ? 'Correct the YAML under `mapRoles`.'
            : 'Add an entry under `mapRoles` for each role listed below, with the groups `system:bootstrappers` and `system:nodes`.',
        },
        { text: 'Or move the cluster to EKS access entries, which replace this map.' },
      ],
    }
  },
  'eks.irsa': (f) => ({
    title: `Service account ${f.resource.name} points to an IAM role that does not exist`,
    short: 'Pods that use it cannot sign in to AWS.',
    steps: [
      { text: 'Check the role name for typing mistakes.', command: `kubectl get serviceaccount ${f.resource.name}${ns(f)} -o yaml` },
      { text: 'Correct the `eks.amazonaws.com/role-arn` annotation, or create the role with a trust policy for this cluster.' },
      { text: 'Restart the pods that use it, so they pick up the change.' },
    ],
  }),
  'eks.nodegroup': (f) =>
    f.resource.kind === 'Node'
      ? {
          title: `Node ${shortNode(f.resource.name)} belongs to no known node group`,
          short: `Its label names the group “${str(f, 'node_nodegroup_label')}”, which EKS does not have.`,
          steps: [
            { text: 'Find out how the node joined the cluster.', command: `kubectl describe node ${f.resource.name}` },
            { text: 'If it is left over from a deleted group, drain and remove it. Otherwise correct its label.' },
          ],
        }
      : {
          title:
            str(f, 'status') === 'ACTIVE'
              ? `Node group ${f.resource.name} has a health issue`
              : `Node group ${f.resource.name} is not active`,
          short: list(f, 'health_issues')[0] || `EKS reports its status as ${str(f, 'status')}.`,
          steps: [
            { text: 'Open the node group in the EKS console and read its health issues and latest update.' },
            { text: 'An update that is stuck, a failed scale-up or a mistake in the launch template are the usual reasons.' },
          ],
        },
  'eks.ebs_csi': (f, all) => ({
    title:
      all.length === 1
        ? `Volume claim ${f.resource.name} needs the EBS driver, which is not installed`
        : `${all.length} volume claims need the EBS driver, which is not installed`,
    short: 'Without the driver nothing can create the disks, so pods that need them cannot start.',
    steps: [
      { text: 'Install the add-on `aws-ebs-csi-driver` from the EKS console or with `eksctl create addon`.' },
      { text: 'Check that it is running.', command: 'kubectl get deployment ebs-csi-controller -n kube-system' },
    ],
  }),
  'eks.lb_controller': (f) => ({
    title: `Service ${f.resource.name} has no public address`,
    short: 'AWS has not created its load balancer.',
    steps: [
      { text: 'Look for errors on the service.', command: `kubectl describe service ${f.resource.name}${ns(f)}` },
      ...(f.evidence.controller_present
        ? [
            {
              text: 'Read the log of the controller that creates load balancers.',
              command: 'kubectl logs -n kube-system deployment/aws-load-balancer-controller --tail=50',
            },
            { text: 'Check its IAM permissions, the subnet tags and your load balancer quota.' },
          ]
        : f.evidence.auto_mode
          ? [{ text: 'EKS Auto Mode creates the load balancer. The service’s events say why it did not.' }]
          : [
              {
                text: str(f, 'load_balancer_class')
                  ? 'Install the controller that serves this load balancer class, usually the AWS Load Balancer Controller.'
                  : 'Check the subnet tags and your load balancer quota. Installing the AWS Load Balancer Controller is the recommended way to get one.',
              },
            ]),
    ],
  }),
  'deployment.rollout': (f, _all, w) => ({
    title: `${w.name} is stuck rolling out`,
    short: str(f, 'message') || 'Its new pods did not become ready in time.',
    steps: [
      { text: 'See where the rollout stops.', command: `kubectl rollout status deployment/${w.name}${ns(f)} --timeout=10s` },
      { text: 'Read its conditions and events.', command: `kubectl describe deployment ${w.name}${ns(f)}` },
      { text: 'Fix the cause, or go back to the release before.', command: `kubectl rollout undo deployment/${w.name}${ns(f)}` },
    ],
  }),
  'job.failed': (f) => {
    const cron = f.resource.kind === 'CronJob'
    const job = str(f, 'job')
    return {
      title: cron ? `The last run of ${f.resource.name} failed` : `Job ${f.resource.name} failed`,
      short: `Kubernetes gave up on it (${str(f, 'reason')}), so its work was not done.`,
      steps: [
        { text: 'See what happened.', command: `kubectl describe job ${job}${ns(f)}` },
        { text: 'Read the log of its last pod.', command: `kubectl logs job/${job}${ns(f)}` },
        cron
          ? { text: 'Fix the cause and run it again.', command: `kubectl create job ${f.resource.name}-retry --from=cronjob/${f.resource.name}${ns(f)}` }
          : { text: 'Fix the cause, delete the job and apply it again.' },
      ],
    }
  },
  'hpa.unhealthy': (f) => {
    const full = str(f, 'condition') === 'ScalingLimited'
    const target = str(f, 'target')
    return {
      title: full
        ? `${target} is at its largest size`
        : `Autoscaler ${f.resource.name} cannot scale ${target}`,
      short: full
        ? `It runs the ${str(f, 'max_replicas')} pods its autoscaler allows and needs more.`
        : str(f, 'message') || 'Its conditions say it cannot work.',
      steps: [
        { text: 'See what the autoscaler reports.', command: `kubectl describe hpa ${f.resource.name}${ns(f)}` },
        full
          ? { text: 'Raise `maxReplicas` if the load is real, and check that the nodes have room.' }
          : { text: 'Check that the target exists, that metrics-server runs and that the pods set requests.' },
      ],
    }
  },
  'ingress.broken': (f) => {
    const missing = list(f, 'missing_services')
    const ports = list(f, 'wrong_ports')
    const missingClass = str(f, 'missing_ingress_class')
    return {
      title: `Ingress ${f.resource.name} cannot route traffic`,
      short: missing.length
        ? `It sends traffic to ${missing.join(', ')}, which does not exist.`
        : ports.length
          ? `It uses the port ${ports.join(', ')}, which the service does not have.`
          : missingClass
            ? `Its ingress class “${missingClass}” does not exist.`
            : 'No load balancer has been created for it.',
      steps: [
        { text: 'See its routes and the controller’s events.', command: `kubectl describe ingress ${f.resource.name}${ns(f)}` },
        { text: 'Compare them with the services that exist.', command: `kubectl get services${ns(f)}` },
        f.evidence.no_address
          ? { text: 'Read the log of the load balancer controller.', command: 'kubectl logs -n kube-system deployment/aws-load-balancer-controller --tail=50' }
          : { text: 'Correct the service name, port or class in the ingress.' },
      ],
    }
  },
  'webhook.unavailable': (f) => {
    const kind = f.resource.kind.toLowerCase()
    return {
      title: `Webhook ${f.resource.name} blocks changes`,
      short: `Nothing answers at ${str(f, 'service')}, and Kubernetes refuses ${list(f, 'resources').join(', ') || 'changes'} without its answer.`,
      steps: [
        { text: 'Bring back the workload behind the service.', command: `kubectl get pods -n ${str(f, 'service').split('/')[0]}` },
        { text: 'Look at the webhook’s settings.', command: `kubectl get ${kind} ${f.resource.name} -o yaml` },
        { text: 'If you removed that software on purpose, delete its webhook.', command: `kubectl delete ${kind} ${f.resource.name}` },
      ],
    }
  },
  'eks.aws_unreachable': (f) => ({
    title: 'AWS did not answer in the last scan',
    short: 'Checks that need AWS were skipped. Kubernetes checks ran as usual.',
    steps: [
      { text: 'Check that Eksplain has AWS credentials and that they are still valid.' },
      { text: `Check the cluster name and region below.${f.evidence.aws_endpoint_url ? ' Also check that the AWS address can be reached.' : ''}` },
    ],
  }),
}

// ---- Evidence, without internal names or empty values. ----

const LABELS: Record<string, string> = {
  last_terminated_reason: 'Reason',
  restart_count: 'Restarts',
  available_ip_address_count: 'Free addresses',
  cidr_block: 'Address range',
  threshold: 'Warns below',
  event_count: 'Times reported',
  age_seconds: 'Waiting for',
  controller_present: 'Controller installed',
  ebs_csi_controller_present: 'EBS driver installed',
  address_count: 'Ready pods',
  containers_missing_resources: 'Containers without settings',
  role_arn: 'IAM role',
  missing_role_arns: 'Roles missing from the map',
  mapped_role_arns: 'Roles in the map',
  aws_endpoint_url: 'AWS address',
  eks_cluster_name: 'EKS cluster',
  aws_region: 'AWS region',
  all_conditions: 'Conditions',
  max_pods: 'Most pods it supports',
  pod_count: 'Pods',
  node_nodegroup_label: 'Node group label',
  known_nodegroup_names: 'Node groups in EKS',
  example_instance_count: 'Objects of this type',
  short_of: 'Short of',
  waiting_pods: 'Pods waiting for an address',
  health_issues: 'Health issues',
  load_balancer_class: 'Load balancer class',
  auto_mode: 'EKS Auto Mode',
  deprecated_versions: 'Outdated versions',
  missing_services: 'Missing services',
  wrong_ports: 'Missing ports',
  missing_ingress_class: 'Missing ingress class',
  no_address: 'No address',
  current_replicas: 'Pods now',
  max_replicas: 'Most pods allowed',
}

// Repeated elsewhere on the screen, or only meaningful to Eksplain itself.
const HIDDEN = new Set([
  'classified',
  'grace_period_seconds',
  'unclassified_event_messages',
  'pressure_conditions',
  'endpoints_object_present',
  'required_role_arns',
  'crd',
  'past_standard_support',
  'support_data_source',
])

const LOGS: Record<string, string> = {
  log_excerpt: 'Last log lines before the crash',
  event_messages: 'Kubernetes events',
  waiting_message: 'Registry answer',
  raw_map_roles: 'Current mapRoles',
  parse_error: 'Error',
}

function label(key: string): string {
  const words = key.replaceAll('_', ' ')
  return LABELS[key] ?? words[0].toUpperCase() + words.slice(1)
}

function format(key: string, value: unknown): string {
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (key.endsWith('_seconds')) return duration(Number(value))
  if (Array.isArray(value)) return value.map((v) => format('', v)).join('\n')
  if (typeof value === 'object' && value !== null) {
    return Object.entries(value)
      .map(([k, v]) => `${k}: ${format('', v)}`)
      .join('\n')
  }
  return String(value)
}

function readEvidence(finding: Finding): Pick<Problem, 'facts' | 'logs'> {
  const facts: Fact[] = []
  const logs: Problem['logs'] = []
  for (const [key, value] of Object.entries(finding.evidence)) {
    if (HIDDEN.has(key) || value === null || value === undefined) continue
    // A single container is named in the text already.
    if (key === 'containers' && Array.isArray(value) && value.length < 2) continue
    const text = format(key, value)
    if (!text.trim()) continue
    if (LOGS[key]) logs.push({ title: LOGS[key], text })
    else facts.push({ label: label(key), value: text })
  }
  return { facts, logs }
}

const DOCS_BASE = 'https://github.com/alex-lytvynenko-dev/eksplain/blob/main/'
export const docsUrl = (finding: Finding) => DOCS_BASE + finding.docs_link
