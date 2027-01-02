# Hand-written troubleshooting guides, one page per check. Fields:
# slug, check id, h1, meta description, intro, causes[], commands (str), fix[], how (how eksplain finds it),
# learn = (keeplearning path, anchor text, sentence), related = [slugs]
G = [
dict(slug="crashloopbackoff", check="pod.crashloop", group="Workloads",
 h1="CrashLoopBackOff: causes and how to fix it",
 desc="A pod in CrashLoopBackOff starts, crashes and is restarted again and again. Common causes, the kubectl commands to find the cause, and how eksplain spots it.",
 intro="CrashLoopBackOff is not an error in itself. It is the status Kubernetes shows while it waits longer and longer (10 seconds, 20, 40, up to 5 minutes) before restarting a container that keeps exiting. The real error is in the container's exit code and its last log lines.",
 causes=["The application fails at startup: a bad configuration value, a missing environment variable, a missing Secret or ConfigMap key.",
         "A dependency is not reachable yet: a database, another service or a DNS name that does not resolve.",
         "The entrypoint or command is wrong, or the file it runs is not in the image.",
         "The container is killed for memory (exit code 137, see the OOMKilled guide) or by a failing liveness probe.",
         "The process simply finishes, for example a script run as a long-running container."],
 commands="""kubectl get pod <pod> -n <namespace>
kubectl logs <pod> -n <namespace> -c <container> --previous
kubectl describe pod <pod> -n <namespace>     # exit code, reason, events
kubectl get pod <pod> -n <namespace> -o jsonpath='{.status.containerStatuses[*].lastState}'""",
 fix=["Read the last log lines of the previous run (<code>--previous</code>). The first error is usually the cause.",
      "Check the exit code in <code>describe</code>: 1 is an application error, 137 is a kill signal (often memory), 127 or 126 means the command was not found or not executable.",
      "Fix the configuration, Secret or image, then roll out again. A crash that only happens after a few minutes is often a failing liveness probe."],
 how="eksplain flags a container whose status is CrashLoopBackOff. It also catches the moments between two restarts, when the status looks healthy but the container has restarted at least twice and exited with an error. The problem page shows the exit code, the restart count and the last 20 log lines of the previous run. A restart caused by a node reboot is not counted.",
 learn=("k8s","Kubernetes pods and restarts","Practise how Pods, restart policies and probes behave."),
 related=["oomkilled","imagepullbackoff"]),

dict(slug="oomkilled", check="pod.oomkilled", group="Workloads",
 h1="OOMKilled and exit code 137: find the memory limit that is too low",
 desc="A container killed with OOMKilled (exit code 137) exceeded its memory limit. How to confirm it, what usually causes it, and how to set requests and limits.",
 intro="When a container uses more memory than its limit, the Linux kernel kills it and Kubernetes records the reason OOMKilled with exit code 137. The pod is then restarted, so the problem often hides behind a Running status.",
 causes=["The memory limit is lower than what the application really needs, for example a JVM whose heap is larger than the limit.",
         "A memory leak: usage grows until the limit is reached, then the container restarts and starts again.",
         "A short peak, for example at startup, a batch job or a large request.",
         "Several containers in one pod share the pod's resources and one of them uses too much."],
 commands="""kubectl describe pod <pod> -n <namespace>      # Last State: Terminated, Reason: OOMKilled, Exit Code: 137
kubectl top pod <pod> -n <namespace> --containers   # needs metrics-server
kubectl get pod <pod> -n <namespace> -o jsonpath='{.spec.containers[*].resources}'""",
 fix=["Compare the limit with the real usage (<code>kubectl top</code>, or your metrics).",
      "If the usage is legitimate, raise the memory limit and set the request close to normal usage.",
      "If usage only grows, look for a leak. A higher limit then only delays the next restart.",
      "For Java, Node.js and similar runtimes, set the runtime's own memory cap below the container limit."],
 how="eksplain reads the last state of every container, and init containers too. A container whose last termination reason was OOMKilled is a problem even when it has already restarted and is Running again, because it may happen again. The problem page shows the container, the exit code and the restart count.",
 learn=("k8s","Kubernetes resource requests and limits","Practise requests, limits and what happens when a container goes over them."),
 related=["crashloopbackoff","pod-pending-insufficient-resources"]),

dict(slug="imagepullbackoff", check="pod.imagepull", group="Workloads",
 h1="ImagePullBackOff and ErrImagePull: why the image cannot be pulled",
 desc="ImagePullBackOff means Kubernetes cannot download the container image. Causes such as a wrong tag, a private registry without a pull secret, and how to check each.",
 intro="ErrImagePull is the first failed download. ImagePullBackOff is the status while Kubernetes waits before it tries again. The kubelet's message tells you which of a handful of causes it is.",
 causes=["A typo in the image name or tag, or a tag that was never pushed (&ldquo;manifest unknown&rdquo;, &ldquo;not found&rdquo;).",
         "A private registry and no <code>imagePullSecrets</code> on the pod or its ServiceAccount (&ldquo;unauthorized&rdquo;).",
         "Expired registry credentials, for example an ECR token (valid for 12 hours) that was copied into a Secret.",
         "The node cannot reach the registry: a proxy, a firewall, a missing NAT gateway or VPC endpoint.",
         "Docker Hub rate limits on anonymous pulls."],
 commands="""kubectl describe pod <pod> -n <namespace>        # the Events section has the exact pull error
kubectl get pod <pod> -n <namespace> -o jsonpath='{.spec.containers[*].image}'
kubectl get secret -n <namespace>                    # is the pull secret there?
# from a node or a debug pod: can it reach the registry?""",
 fix=["Read the message in <code>describe</code>. &ldquo;not found&rdquo; is the name or tag, &ldquo;unauthorized&rdquo; is credentials, a timeout is the network.",
      "Create the registry Secret with <code>kubectl create secret docker-registry</code> and reference it in <code>imagePullSecrets</code>.",
      "On EKS with ECR, give the node role the <code>AmazonEC2ContainerRegistryReadOnly</code> permissions instead of copying tokens."],
 how="eksplain flags containers waiting with ImagePullBackOff, ErrImagePull or InvalidImageName, init containers included. The problem page shows the image reference and the kubelet's own message.",
 learn=("docker","Docker images and registries","Practise images, tags and registries."),
 related=["crashloopbackoff","pvc-pending"]),

dict(slug="pod-pending-insufficient-resources", check="pod.pending.resources", group="Workloads",
 h1="Pod Pending: &ldquo;0/3 nodes are available: Insufficient cpu&rdquo;",
 desc="A Pending pod with FailedScheduling and Insufficient cpu or memory has requests no node can satisfy. How to read the event and how to fix it.",
 intro="The scheduler places a pod on a node that has enough unreserved CPU and memory for the pod's <em>requests</em>. If no node has, the pod stays Pending and an event says which resource is short.",
 causes=["The pod's requests are larger than any node can offer, for example a typo such as <code>cpu: 1000</code> instead of <code>1000m</code>.",
         "The cluster is simply full: requests of all pods add up to the nodes' allocatable capacity.",
         "Requests are far higher than real usage, so nodes look full while they are idle.",
         "The node group or autoscaler has reached its maximum size."],
 commands="""kubectl describe pod <pod> -n <namespace>          # Events: FailedScheduling ... Insufficient cpu
kubectl describe nodes | grep -A6 "Allocated resources"
kubectl get nodes -o custom-columns=NAME:.metadata.name,CPU:.status.allocatable.cpu,MEM:.status.allocatable.memory""",
 fix=["Lower the pod's requests to what it really needs, or correct the typo.",
      "Add capacity: a bigger instance type, more nodes, or a higher maximum on the node group or Cluster Autoscaler / Karpenter.",
      "Find over-requesting workloads and right-size them."],
 how="eksplain flags a Pending pod without a node that has a FailedScheduling warning saying Insufficient CPU, memory, GPU or Too many pods. Scheduling failures of other kinds (taints, affinity, node selectors) are reported by a sibling check, so no failure is silently dropped.",
 learn=("k8s","Kubernetes scheduling and resources","Practise requests, limits and how the scheduler decides."),
 related=["oomkilled","node-notready"]),

dict(slug="pvc-pending", check="pvc.unbound", group="Storage and network",
 h1="PersistentVolumeClaim stuck in Pending: find out why it does not bind",
 desc="A PVC stuck in Pending has no volume. Causes: missing StorageClass, no provisioner, WaitForFirstConsumer, quotas. Commands to diagnose it and how eksplain checks it.",
 intro="A PersistentVolumeClaim stays Pending until a volume is bound to it. What to look at depends on the StorageClass and its volume binding mode.",
 causes=["The StorageClass named in the claim does not exist, or the claim names none and the cluster has no default class.",
         "The StorageClass's provisioner is not installed or not healthy, for example the EBS CSI driver on EKS.",
         "The class uses <code>WaitForFirstConsumer</code>, so the claim binds only after a pod that uses it is scheduled. A Pending claim with no such pod is normal; a Pending pod that uses it is not.",
         "A quota or the cloud provider refuses the volume: capacity, availability zone or permissions."],
 commands="""kubectl describe pvc <pvc> -n <namespace>        # events show provisioning errors
kubectl get storageclass                         # which class is (default)?
kubectl get sc <class> -o yaml | grep -E "provisioner|volumeBindingMode"
kubectl -n kube-system get pods | grep csi""",
 fix=["Create or correct the StorageClass name, or mark one class as default.",
      "Install and fix the provisioner. On EKS that is usually the EBS CSI driver add-on (see the EBS CSI guide).",
      "For WaitForFirstConsumer, look at the Pending pod first: its scheduling problem is the real one."],
 how="eksplain flags a claim that has been Pending for two minutes when its class does not exist, or is Immediate, or is WaitForFirstConsumer with a Pending pod using it. Empty <code>storageClassName</code> (bound by hand) is skipped. On EKS, EBS claims without a running driver are reported by the EBS CSI check instead.",
 learn=("k8s","Kubernetes storage","Practise volumes, claims and StorageClasses."),
 related=["ebs-csi-driver-missing","pod-pending-insufficient-resources"]),

dict(slug="service-no-endpoints", check="svc.noendpoints", group="Storage and network",
 h1="Service has no endpoints: why traffic goes nowhere",
 desc="A Kubernetes Service with no ready endpoints sends traffic nowhere. Check the selector, the pod labels and readiness, with the exact kubectl commands.",
 intro="A Service routes traffic to the ready pods that match its selector. If none match, or none is ready, the Service has no endpoints and connections fail or time out.",
 causes=["The selector does not match the pod labels, often a small typo or a label that changed in a new Deployment.",
         "The pods exist but are not Ready, because a readiness probe fails.",
         "There are no pods at all: the Deployment is scaled to zero or its pods are crashing.",
         "The Service port and the container port do not match (the endpoints exist, but the connection is refused)."],
 commands="""kubectl get svc <service> -n <namespace> -o jsonpath='{.spec.selector}'
kubectl get pods -n <namespace> -l <key>=<value> --show-labels
kubectl get endpoints <service> -n <namespace>
kubectl describe pod <pod> -n <namespace>          # readiness probe events""",
 fix=["Make the Service selector and the pod template labels identical.",
      "If the pods are not Ready, fix the readiness probe or the application.",
      "Check that <code>targetPort</code> is the port the container listens on."],
 how="eksplain flags a Service with a selector whose Endpoints object has no ready address. Headless, ExternalName and selector-less Services are excluded, as are Services younger than a minute and workloads scaled to zero.",
 learn=("k8s","Kubernetes Services and selectors","Practise Services, labels and selectors."),
 related=["coredns-not-working","crashloopbackoff"]),

dict(slug="coredns-not-working", check="dns.coredns", group="Cluster health",
 h1="CoreDNS not working: when nothing in the cluster can resolve names",
 desc="If CoreDNS is down, every lookup in the cluster fails. How to confirm it, the usual causes (Corefile, limits, scaled to zero) and how to fix it.",
 intro="Almost everything in a cluster finds other things by DNS name. When CoreDNS stops, symptoms look unrelated: timeouts, &ldquo;no such host&rdquo;, failing health checks everywhere at once.",
 causes=["The CoreDNS Deployment is scaled to zero or was deleted.",
         "The pods are in CrashLoopBackOff because of a broken Corefile ConfigMap.",
         "Resource limits are so low that CoreDNS is killed under load.",
         "The nodes cannot reach the upstream resolver, so external names fail while cluster names still work."],
 commands="""kubectl -n kube-system get deploy coredns
kubectl -n kube-system logs -l k8s-app=kube-dns --previous
kubectl -n kube-system get configmap coredns -o yaml
kubectl run dnsutils --rm -it --restart=Never \\
  --image=registry.k8s.io/e2e-test-images/jessie-dnsutils:1.3 -- nslookup kubernetes.default""",
 fix=["Scale the Deployment back up, or restore the Corefile from a known good copy.",
      "Raise the memory limit if the pods are OOMKilled, and run at least two replicas.",
      "On EKS, CoreDNS is an add-on: keep it on a supported version."],
 how="eksplain flags the coredns Deployment in kube-system when it has no available replicas or is missing, or when a CoreDNS pod is in CrashLoopBackOff. It is a critical problem. On a cluster where all nodes run EKS Auto Mode, CoreDNS is a node service and is not reported.",
 learn=("networking","DNS and networking","Practise names, addresses and how DNS works."),
 related=["service-no-endpoints","node-notready"]),

dict(slug="node-notready", check="node.notready", group="Cluster health",
 h1="Node NotReady: causes and what to check first",
 desc="A node in NotReady cannot run pods. Common causes (kubelet, container runtime, disk or memory pressure, network) and the commands to investigate.",
 intro="A node is NotReady when its kubelet stops reporting a healthy state. Pods on it are evicted after a few minutes, and new pods are not scheduled there. Pressure conditions (memory, disk, PIDs) are an early warning of the same problem.",
 causes=["The kubelet or the container runtime stopped or cannot start.",
         "The node is out of memory, disk space or process IDs.",
         "The node lost its network connection to the control plane, or a CNI plugin is broken.",
         "The instance was terminated or is impaired; on EKS the node group may be replacing it."],
 commands="""kubectl get nodes
kubectl describe node <node>            # Conditions and Events
kubectl get pods -A -o wide --field-selector spec.nodeName=<node>
# on the node: systemctl status kubelet; journalctl -u kubelet --since "30 min ago"; df -h""",
 fix=["Read the conditions in <code>describe node</code> to tell a resource problem from a kubelet problem.",
      "Free disk or memory, or move workloads away with <code>kubectl drain</code>.",
      "If the node cannot be repaired, replace it: on EKS terminate the instance and let the node group create another."],
 how="eksplain flags a node whose Ready condition is not True, or that reports MemoryPressure, DiskPressure or PIDPressure. It is a critical problem and shows all node conditions as evidence.",
 learn=("linux","Linux basics","Practise processes, disks and services, where node problems end up."),
 related=["pod-pending-insufficient-resources","coredns-not-working"]),

dict(slug="irsa-role-not-found", check="eks.irsa", group="Amazon EKS",
 h1="IRSA: the IAM role for a ServiceAccount does not exist",
 desc="On EKS, a ServiceAccount annotated with an IAM role that does not exist leaves pods without AWS access. How IRSA works, how to check the role, and how to fix it.",
 intro="IAM Roles for Service Accounts (IRSA) lets a pod assume an IAM role through the cluster's OIDC provider. The ServiceAccount carries the annotation <code>eks.amazonaws.com/role-arn</code>. If that role does not exist, the pod cannot get credentials and AWS calls fail.",
 causes=["A typo in the role ARN, or the wrong account ID.",
         "The role was deleted, or was never created (for example a Terraform or eksctl run that failed half-way).",
         "The role exists, but its trust policy does not name this cluster's OIDC provider or this ServiceAccount. That is a different error (AccessDenied from <code>AssumeRoleWithWebIdentity</code>) and is not what this check tests."],
 commands="""kubectl get sa <name> -n <namespace> -o yaml | grep role-arn
aws iam get-role --role-name <role-name>          # NoSuchEntity = it does not exist
aws eks describe-cluster --name <cluster> --query cluster.identity.oidc.issuer""",
 fix=["Create the role with a trust policy for your cluster's OIDC provider and the ServiceAccount (<code>eksctl create iamserviceaccount</code> does both), or fix the annotation.",
      "Restart the pods afterwards, because credentials are injected when a pod starts."],
 how="eksplain looks up every role ARN found in ServiceAccount annotations with a read-only <code>iam:GetRole</code> call. Only a clear NoSuchEntity answer counts as missing. A lookup that fails for another reason, or a role in another AWS account, is not judged. This check has only run against a mock of the AWS APIs so far, not on a real EKS cluster.",
 learn=("security","Least privilege and identities","Practise the ideas behind IAM roles and scoped access."),
 related=["aws-auth-configmap","ebs-csi-driver-missing"]),

dict(slug="aws-auth-configmap", check="eks.auth", group="Amazon EKS",
 h1="The aws-auth ConfigMap: why nodes or people cannot join an EKS cluster",
 desc="A broken aws-auth ConfigMap locks nodes and users out of an EKS cluster. What it contains, the classic mistakes, and how it relates to EKS access entries.",
 intro="On EKS, the <code>aws-auth</code> ConfigMap in kube-system maps IAM roles and users to Kubernetes identities. Node roles must be listed there, or their nodes cannot join. A YAML mistake in it can lock everybody out. Newer clusters can use EKS access entries instead, selected by the cluster's authentication mode.",
 causes=["A node group's IAM role is missing from <code>mapRoles</code>, so its nodes stay NotReady or never register.",
         "The ConfigMap was replaced by a tool and lost entries, or its YAML no longer parses.",
         "An entry has the wrong <code>username</code> or <code>groups</code> for nodes (they need <code>system:bootstrappers</code> and <code>system:nodes</code>)."],
 commands="""kubectl -n kube-system get configmap aws-auth -o yaml
aws eks describe-cluster --name <cluster> --query cluster.accessConfig.authenticationMode
aws eks list-nodegroups --cluster-name <cluster>
aws eks describe-nodegroup --cluster-name <cluster> --nodegroup-name <ng> --query nodegroup.nodeRole""",
 fix=["Add a <code>mapRoles</code> entry for every managed node group's role, with <code>username: system:node:{{EC2PrivateDNSName}}</code> and the groups above.",
      "Edit the ConfigMap with <code>eksctl create iamidentitymapping</code> rather than by hand where possible, and keep a copy.",
      "Consider access entries and the <code>API</code> authentication mode, which remove this ConfigMap as a single point of failure."],
 how="eksplain first reads the cluster's authentication mode. In API mode it reports nothing. In API_AND_CONFIG_MAP it reports only a <code>mapRoles</code> it cannot parse. In CONFIG_MAP mode it also reports a missing ConfigMap or a missing role of an ACTIVE managed node group. It never reports a ConfigMap it could not read (for example a 403) as missing. This check has only run against a mock of the AWS APIs so far, not on a real EKS cluster.",
 learn=("yaml","YAML","A broken aws-auth is often a YAML mistake: practise indentation, lists and multi-line strings."),
 related=["irsa-role-not-found","node-notready"]),

dict(slug="vpc-cni-ip-exhaustion", check="eks.cni.ip_exhaustion", group="Amazon EKS",
 h1="VPC CNI out of IP addresses: pods stuck in ContainerCreating on EKS",
 desc="On EKS every pod gets a VPC IP address. When a subnet or a node runs out, pods stay stuck. How to check free addresses and the options: prefix delegation, bigger subnets.",
 intro="With the default Amazon VPC CNI, each pod receives an IP address from your VPC subnet. Small subnets, many pods per node or many nodes can use up the addresses. New pods then wait in ContainerCreating with an event such as <em>failed to assign an IP address to container</em>.",
 causes=["The nodes' subnets are small (for example /24 or smaller) and nearly full.",
         "A node reached the number of addresses its instance type's network interfaces allow.",
         "Warm IP settings keep many addresses reserved but unused.",
         "Other resources in the same subnet (load balancers, endpoints) use addresses too."],
 commands="""aws ec2 describe-subnets --subnet-ids <id> --query 'Subnets[].AvailableIpAddressCount'
kubectl describe pod <pod> -n <namespace>        # FailedCreatePodSandBox ... failed to assign an IP
kubectl -n kube-system get ds aws-node -o yaml | grep -E "WARM|PREFIX"
kubectl get nodes -o custom-columns=NAME:.metadata.name,PODS:.status.allocatable.pods""",
 fix=["Add larger or additional subnets to the node group, or use custom networking with a secondary CIDR for pods.",
      "Turn on prefix delegation (<code>ENABLE_PREFIX_DELEGATION=true</code>) so each node gets blocks of addresses instead of single ones.",
      "Use larger instance types or more nodes when a single node is the limit."],
 how="eksplain reports a managed node group's subnet with fewer than 20 free addresses (the limit is adjustable), and a node with a Pending pod whose event says it failed to assign an IP address. It does not compare pod counts with a table of instance types, which is wrong with prefix delegation. This check has only run against a mock of the AWS APIs so far, not on a real EKS cluster.",
 learn=("networking","Networking: addresses and subnets","Practise IP addresses, CIDR blocks and subnets."),
 related=["node-notready","aws-auth-configmap"]),

dict(slug="ebs-csi-driver-missing", check="eks.ebs_csi", group="Amazon EKS",
 h1="EBS CSI driver missing: PersistentVolumeClaims stay Pending on EKS",
 desc="Since EKS 1.23 volumes need the EBS CSI driver add-on. How to tell it is missing, how to install it with an IAM role, and how eksplain detects it.",
 intro="Modern EKS clusters no longer provision EBS volumes with the built-in code. They need the <strong>Amazon EBS CSI driver</strong> add-on. Without it, a claim on the default <code>gp2</code> class or any <code>ebs.csi.aws.com</code> class stays Pending and nothing in the cluster says why except an event.",
 causes=["The add-on was never installed (it is not part of a new cluster by default, apart from EKS Auto Mode).",
         "The add-on is installed, but its ServiceAccount has no IAM role with the EBS permissions.",
         "The controller pods are not running."],
 commands="""kubectl get pods -n kube-system | grep ebs-csi
kubectl describe pvc <pvc> -n <namespace>
aws eks list-addons --cluster-name <cluster>
kubectl get storageclass""",
 fix=["Install the add-on: <code>eksctl create addon --name aws-ebs-csi-driver --cluster &lt;cluster&gt;</code> (or use the console, Terraform or Helm).",
      "Give its ServiceAccount an IAM role with the <code>AmazonEBSCSIDriverPolicy</code> policy (IRSA or Pod Identity).",
      "Check that the controller Deployment is Running."],
 how="eksplain flags a claim that is not Bound and uses a class served by the EBS CSI driver (including the built-in <code>gp2</code> class) while no EBS CSI pod or Deployment exists. Bound claims are never flagged. This check has only run against mocks so far, not on a real EKS cluster.",
 learn=("k8s","Kubernetes storage","Practise volumes, claims and StorageClasses."),
 related=["pvc-pending","irsa-role-not-found"]),

dict(slug="eks-version-support", check="eks.version", group="Amazon EKS",
 h1="EKS Kubernetes version support: when your cluster and add-ons run out",
 desc="Every EKS Kubernetes version has an end of standard support. Check your cluster and add-on versions before they leave support, with the AWS CLI commands and what to do.",
 intro="Amazon EKS supports each Kubernetes minor version for a limited time. After standard support ends the cluster moves to extended support, which costs extra, and later is upgraded automatically. Add-ons (CoreDNS, kube-proxy, VPC CNI) must also fit the cluster version.",
 causes=["Nobody owns upgrades, so the cluster stays on an old minor version.",
         "Add-ons were installed once and never updated.",
         "A cluster was created from an old template."],
 commands="""aws eks describe-cluster --name <cluster> --query cluster.version
aws eks describe-cluster-versions --query 'clusterVersions[].[clusterVersion,status,endOfStandardSupportDate]' --output table
aws eks list-addons --cluster-name <cluster>
aws eks describe-addon --cluster-name <cluster> --addon-name coredns --query addon.addonVersion""",
 fix=["Plan the upgrade one minor version at a time; read the release notes for removed APIs first.",
      "Upgrade add-ons to the versions the new cluster version recommends.",
      "Run a deprecated-API check before every upgrade."],
 how="eksplain reads the cluster version and its support status from AWS (<code>DescribeClusterVersions</code>). Past standard support is a high problem, within 90 days is medium. If AWS does not answer, a built-in copy of the AWS release calendar is used, and the two sources are never mixed. Add-on versions are checked separately. This check has only run against a mock of the AWS APIs so far, not on a real EKS cluster.",
 learn=("k8s","Kubernetes","Refresh the objects and APIs that change between Kubernetes versions."),
 related=["aws-auth-configmap","coredns-not-working"]),
]
