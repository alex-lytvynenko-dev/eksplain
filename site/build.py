#!/usr/bin/env python3
"""Builds the static eksplain.lakeguard.dev site into ./dist.
Usage: python3 -I build.py <eksplain repo clone>   (screenshots come from ./shots, guides from guides.py)"""
import glob, hashlib, html, json, os, re, shutil, sys
sys.dont_write_bytecode = True
from PIL import Image

REPO = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from guides import G  # noqa: E402

DIST = os.path.join(HERE, "dist")
BASE = "https://eksplain.lakeguard.dev"
GH = "https://github.com/alex-lytvynenko-dev/eksplain"
KL = "https://keeplearning.dev"
TODAY = "2027-01-02"

CL = open(f"{REPO}/CHANGELOG.md").read()
CSSHASH = hashlib.sha256(open(os.path.join(HERE, "src/style.css"), "rb").read()).hexdigest()[:8]
VERSION = re.search(r"^## \[(\d[^\]]*)\]", CL, re.M).group(1)

import hashlib
def fp(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()[:8]

shutil.rmtree(DIST, ignore_errors=True)
os.makedirs(DIST + "/img")
os.makedirs(DIST + "/fonts")

# ---------- fonts (the same files the dashboard bundles) ----------
for pat, name in [("jost-latin-500-normal", "jost-500"), ("ibm-plex-sans-latin-400-normal", "plex-400"),
                  ("ibm-plex-sans-latin-600-normal", "plex-600"), ("ibm-plex-mono-latin-400-normal", "mono-400")]:
    f = glob.glob(f"{REPO}/frontend/dist/assets/{pat}-*.woff2")[0]
    shutil.copy(f, f"{DIST}/fonts/{name}.woff2")

# ---------- images ----------
sizes = {}
ASSET = {}
def webp(src, name, width):
    im = Image.open(src).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    tmp = f"{DIST}/img/{name}.webp"
    im.save(tmp, quality=85, method=6)
    h = fp(tmp); os.rename(tmp, f"{DIST}/img/{name}.{h}.webp")
    ASSET[name] = f"/img/{name}.{h}.webp"
    sizes[name] = im.size
S = f"{HERE}/shots"
webp(f"{S}/overview-light.png", "overview-light", 1360)
webp(f"{S}/overview-dark.png", "overview-dark", 1360)
webp(f"{S}/problem-light.png", "problem-light", 1360)
webp(f"{S}/checks-dark.png", "checks-dark", 1360)
webp(f"{S}/phone-light.png", "phone-light", 390)
webp(f"{S}/phone-dark.png", "phone-dark", 390)
h = fp(f"{REPO}/docs/images/social-preview.png"); ASSET["social"] = f"/img/social.{h}.png"
shutil.copy(f"{REPO}/docs/images/social-preview.png", DIST + ASSET["social"])
h = fp(f"{REPO}/docs/images/hero.svg"); ASSET["hero"] = f"/img/hero.{h}.svg"
shutil.copy(f"{REPO}/docs/images/hero.svg", DIST + ASSET["hero"])
h = fp(f"{REPO}/docs/images/demo.gif"); ASSET["demo"] = f"/img/demo.{h}.gif"
shutil.copy(f"{REPO}/docs/images/demo.gif", DIST + ASSET["demo"])
shutil.copy(f"{REPO}/frontend/public/favicon.svg", f"{DIST}/favicon.svg")
gw, gh = Image.open(DIST + ASSET["demo"]).size

def img(name, alt, cls="", lazy=True):
    w, h = sizes[name]
    return (f'<img src="{ASSET[name]}" width="{w}" height="{h}" alt="{html.escape(alt)}"'
            f'{" loading=lazy" if lazy else ""}{f" class={cls}" if cls else ""}>')

# ---------- icons (simple line drawings, 24x24) ----------
ICON = {
 "lighthouse": '<path d="M9 21h6M10 21l1-11h2l1 11M10.5 10h3M11 10V7l1-2 1 2v3M4 6l4 1M20 6l-4 1M4 10l4-1M20 10l-4-1"/>',
 "ship": '<path d="M3 15h18l-2.5 4h-13zM7 15v-4h4v4M13 15v-3h5v3M9 11V8"/>',
 "box": '<path d="M3 7h18v11H3zM8 7v11M13 7v11M18 7v11"/>',
 "beam": '<circle cx="6" cy="12" r="2.5"/><path d="M9 10l12-5M9 14l12 5M9 12h12"/>',
 "bell": '<path d="M6 17h12l-1.5-2v-4a4.5 4.5 0 0 0-9 0v4zM10 20h4"/>',
 "shield": '<path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6zM9 12l2 2 4-4"/>',
 "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3 2"/>',
 "list": '<path d="M5 7l1.5 1.5L9 6M5 13l1.5 1.5L9 12M5 19l1.5 1.5L9 18M12 7h8M12 13h8M12 19h8"/>',
 "book": '<path d="M4 5h6a2 2 0 0 1 2 2v12a2 2 0 0 0-2-2H4zM20 5h-6a2 2 0 0 0-2 2v12a2 2 0 0 1 2-2h6z"/>',
 "wave": '<path d="M2 15c2.5-4 5-4 7.500 0s5 4 7.500 0 3-3 5-2M2 19c2.500-4 5-4 7.500 0s5 4 7.500 0 3-3 5-2"/>',
 "cloud": '<path d="M7 18h10a4 4 0 0 0 .5-8A6 6 0 0 0 6 11a3.500 3.500 0 0 0 1 7z"/>',
 "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.600 5.600l2.100 2.100M16.300 16.300l2.100 2.100M5.600 18.400l2.100-2.100M16.300 7.700l2.100-2.100"/>',
 "key": '<circle cx="8" cy="14" r="3.500"/><path d="M10.500 11.500L20 4M16 8l2.500 2.500"/>',
}
def icon(n, size=28):
    return (f'<svg class="ic" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICON[n]}</svg>')
RULE = '<div class="rule" aria-hidden="true"><i></i></div>'

# ---------- data ----------
CHECKS = [
 # id, title, severity, group, description, guide slug
 ("pod.crashloop","A pod keeps crashing","high","Workloads","The pod restarts over and over. eksplain also catches it between restarts, when kubectl shows Running, and shows the exit code and the last log lines.","crashloopbackoff"),
 ("pod.oomkilled","A container is killed for memory","high","Workloads","The kernel killed the container for going over its memory limit. The limit and the last state are shown as proof, even after the container came back.","oomkilled"),
 ("pod.imagepull","A pod cannot pull its image","high","Workloads","ErrImagePull and ImagePullBackOff, with the registry's own message, so a wrong tag is easy to tell from a missing pull secret.","imagepullbackoff"),
 ("pod.pending.resources","A pod waits for CPU or memory","medium","Workloads","The scheduler found no node with enough CPU or memory left for the pod's requests.","pod-pending-insufficient-resources"),
 ("pod.pending.scheduling","A pod waits on a scheduling rule","medium","Workloads","Taints, node selectors, affinity or topology spread keep the pod off every node.",None),
 ("pod.probes","A pod fails its liveness probe","medium","Workloads","The liveness probe keeps failing and the container keeps being restarted. Old probe failures that no longer apply are ignored.","liveness-readiness-probe-failing"),
 ("deployment.rollout","A Deployment rollout is stuck","high","Workloads","A rollout passed its progress deadline, and old and new pods are running side by side.","deployment-rollout-stuck"),
 ("job.failed","A Job or CronJob failed","high","Workloads","A Job used up its retries, or the latest runs of a CronJob fail.","job-cronjob-failed"),
 ("hpa.unhealthy","An autoscaler cannot scale","medium","Workloads","A HorizontalPodAutoscaler has no metrics, has lost its target, or sits at its maximum already.",None),
 ("workload.noresources","A workload has no resource requests","low","Workloads","No CPU or memory requests or limits are set. That is how one workload ends up starving its neighbours.",None),
 ("pvc.unbound","A volume claim is stuck Pending","high","Storage and network","No volume was bound to the claim. This includes claims that wait for their first pod.","pvc-pending"),
 ("svc.noendpoints","A Service has no ready endpoints","high","Storage and network","The Service's selector matches no ready pod, so every request to it fails.","service-no-endpoints"),
 ("ingress.broken","An Ingress cannot route traffic","high","Storage and network","The Ingress points at a Service or port that does not exist, or at an ingress class nothing serves.","ingress-not-routing"),
 ("dns.coredns","CoreDNS is unhealthy","critical","Cluster health","CoreDNS has no available pod. Name lookups fail everywhere in the cluster.","coredns-not-working"),
 ("node.notready","A node is NotReady or under pressure","critical","Cluster health","The node is NotReady, or reports memory, disk or PID pressure.","node-notready"),
 ("webhook.unavailable","An admission webhook has nothing to answer it","critical","Cluster health","A webhook's Service has no ready pod. If the webhook covers pods, nothing new can start.","admission-webhook-unavailable"),
 ("api.deprecated","A deprecated API version is still served","medium","Cluster health","Objects use API versions that a coming Kubernetes release removes.",None),
 ("eks.version","The EKS cluster or an add-on is out of date","high","Amazon EKS","The control plane is past, or within 90 days of, the end of standard support. Add-ons can be behind the version the cluster needs.","eks-version-support"),
 ("eks.cni.ip_exhaustion","The VPC CNI is running out of IP addresses","high","Amazon EKS","A node group's subnet has fewer than 20 free addresses, or a node could not assign an IP to a new pod.","vpc-cni-ip-exhaustion"),
 ("eks.auth","The aws-auth ConfigMap is misconfigured","critical","Amazon EKS","A node group's role is missing from aws-auth, or the YAML no longer parses. Nodes cannot join.","aws-auth-configmap"),
 ("eks.irsa","A service account points at a missing IAM role","high","Amazon EKS","The role in an IRSA annotation does not exist, so the pods get no AWS credentials.","irsa-role-not-found"),
 ("eks.nodegroup","A managed node group is unhealthy","medium","Amazon EKS","EKS reports the node group as degraded or lists health issues for it.",None),
 ("eks.ebs_csi","The EBS CSI driver is missing","high","Amazon EKS","A volume claim needs the EBS CSI driver and no driver is running.","ebs-csi-driver-missing"),
 ("eks.lb_controller","A load balancer never got an address","medium","Amazon EKS","A LoadBalancer Service has no external address. The AWS Load Balancer Controller is often missing or misconfigured.",None),
]
GROUPS = [("Workloads","ship"),("Storage and network","box"),("Cluster health","beam"),("Amazon EKS","cloud")]
N = len(CHECKS)
GSLUG = {g["slug"]: g for g in G}
CHECK_FIRST = {"imagepullbackoff","pvc-pending","coredns-not-working","node-notready","aws-auth-configmap","ebs-csi-driver-missing","ingress-not-routing","admission-webhook-unavailable"}

# ---------- layout ----------
def jsonld(o): return '<script type="application/ld+json">' + json.dumps(o, ensure_ascii=False) + "</script>"

NAV = [("Checks","/checks/"),("Guides","/guides/"),("Compare","/compare/"),("Install","/install/"),("Learn","/learn/")]

COPYJS = """<script>document.querySelectorAll('pre.code').forEach(function(p){var b=document.createElement('button');b.type='button';b.className='copy';b.textContent='Copy';b.addEventListener('click',function(){navigator.clipboard.writeText(p.innerText.replace(/\\s*Copy$/,'')).then(function(){b.textContent='Copied';setTimeout(function(){b.textContent='Copy'},1600)})});p.appendChild(b)})</script>"""

def page(path, title, desc, body, schema=None, og_title=None, crumbs=None, js=True):
    url = BASE + path
    graph = [
        {"@type":"Organization","@id":BASE+"/#org","name":"eksplain","url":BASE+"/","logo":BASE+"/favicon.svg","sameAs":[GH]},
        {"@type":"WebSite","@id":BASE+"/#site","url":BASE+"/","name":"eksplain","inLanguage":"en","publisher":{"@id":BASE+"/#org"}},
    ]
    if schema: graph += schema
    if crumbs:
        graph.append({"@type":"BreadcrumbList","itemListElement":[
            {"@type":"ListItem","position":i+1,"name":n,"item":BASE+p} for i,(n,p) in enumerate(crumbs)]})
    nav = "".join(f'<a class="nl" href="{p}"{" aria-current=page" if path.startswith(p) else ""}>{n}</a>' for n,p in NAV)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{url}">
<meta name="robots" content="index, follow, max-image-preview:large">
<meta name="theme-color" content="#0E1B2E">
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="preload" href="/fonts/jost-500.woff2" as="font" type="font/woff2" crossorigin>
<meta property="og:type" content="website">
<meta property="og:site_name" content="eksplain">
<meta property="og:title" content="{html.escape(og_title or title)}">
<meta property="og:description" content="{html.escape(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{BASE}{ASSET['social']}">
<meta property="og:image:width" content="1280"><meta property="og:image:height" content="640">
<meta property="og:image:alt" content="eksplain: a lighthouse beam picks out one faulty container on a cargo ship. Sheds light on every fault.">
<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="/style.{CSSHASH}.css">
{jsonld({"@context":"https://schema.org","@graph":graph})}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="top"><div class="wrap bar">
<a class="brand" href="/"><img src="/favicon.svg" width="34" height="34" alt="">eksplain</a>
<nav aria-label="Main">{nav}<a class="btn small" href="{GH}">GitHub</a></nav>
</div></header>
<main id="main">
{body}
</main>
<footer><div class="wrap fgrid">
<div><strong class="brand-f">eksplain</strong><p>Free, open source (Apache-2.0) and read-only. Version {VERSION}. Built by Alex Lytvynenko.</p></div>
<div><h2>Project</h2><ul><li><a href="{GH}">Source on GitHub</a></li><li><a href="{GH}/releases">Releases</a></li><li><a href="/changelog/">Changelog</a></li><li><a href="{GH}/blob/main/docs/api.md">API</a></li></ul></div>
<div><h2>This site</h2><ul><li><a href="/checks/">All {N} checks</a></li><li><a href="/guides/">Troubleshooting guides</a></li><li><a href="/compare/">Compared with other tools</a></li><li><a href="/install/">Install</a></li></ul></div>
<div><h2>Practise on keeplearning.dev</h2><ul>
<li><a href="{KL}/k8s/">Kubernetes quiz and practice</a></li><li><a href="{KL}/helm/">Helm quiz</a></li><li><a href="{KL}/docker/">Docker quiz</a></li><li><a href="{KL}/">All IT quizzes</a></li></ul></div>
</div>
<div class="wrap small">Not affiliated with Amazon Web Services or the Kubernetes project. Amazon EKS is a trademark of Amazon.</div>
</footer>
{COPYJS if js else ""}
</body></html>
"""

def write(path, content):
    fp = DIST + path + ("index.html" if path.endswith("/") else "")
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    open(fp, "w").write(content)

def band(eyebrow, h1, lead="", crumbs=""):
    return f"""<section class="pagehead"><div class="wrap">
{crumbs}<p class="eyebrow">{eyebrow}</p><h1>{h1}</h1>{f'<p class="lead">{lead}</p>' if lead else ''}
</div><div class="scallop" aria-hidden="true"></div></section>"""

def crumbs_html(*items):
    parts = "".join(f'<a href="{p}">{n}</a> / ' for n,p in items[:-1]) + items[-1][0]
    return f'<nav class="crumbs" aria-label="Breadcrumb">{parts}</nav>'

CMD_DOCKER = """docker run --rm --name eksplain -p 127.0.0.1:8000:8000 \\
  -v ~/.kube:/root/.kube:ro -v ~/.aws:/root/.aws:ro -v eksplain-data:/data \\
  ghcr.io/alex-lytvynenko-dev/eksplain"""
NOEKS = "This has only run against a mock of the AWS APIs so far, not on a real EKS cluster."

# ============================== HOME ==============================
faq = [
 ("What is eksplain?", f"A dashboard that scans a Kubernetes or Amazon EKS cluster with {N} checks. For each problem it shows the likely cause, commands you can copy to fix it, and the evidence: log lines, events or what AWS answered."),
 ("Can it change my cluster?", "No. The Helm chart's ClusterRole grants get, list and watch, plus get on pod logs, and nothing else. The IAM policy for EKS has nine read calls and no write calls."),
 ("Does it send data anywhere?", "No telemetry, no account. It talks to your cluster and to AWS. If you set a Slack or webhook address, new problems are sent there."),
 ("Is it safe to leave running?", "It has no login. Anyone who can open the page can read it, and the problem pages show raw log lines, which can contain secrets. The Docker command binds to 127.0.0.1 for that reason. Do not expose it to a network you do not trust. The Docker command also mounts your whole ~/.aws folder read-only. If you prefer, pass AWS_ACCESS_KEY_ID and the other variables instead."),
 ("Which clusters has it run on?", "A single-node k3s cluster, and many simulated clusters in the test suite. The README has steps for kind, k3d, minikube and Docker Desktop. GKE and AKS kubeconfigs call login plugins (gke-gcloud-auth-plugin, kubelogin) that are not in the image, so the Docker command will not work there as it is. Installing with Helm inside the cluster should work, but nobody has tried it."),
 ("Does it work on a real EKS cluster?", "That has not been tried yet. The EKS checks have only run against a mock of the AWS APIs, and were written from the AWS documentation. The Kubernetes checks do not depend on AWS. If you try the EKS checks, please tell us what you see on GitHub."),
 ("What does it cost?", "Nothing. It is Apache-2.0 licensed and there is no paid tier at the moment."),
]
faq_schema = {"@type":"FAQPage","mainEntity":[{"@type":"Question","name":q,"acceptedAnswer":{"@type":"Answer","text":a}} for q,a in faq]}
app_schema = {"@type":"SoftwareApplication","@id":BASE+"/#app","name":"eksplain","applicationCategory":"DeveloperApplication",
  "operatingSystem":"Linux, macOS, Windows (Docker)","softwareVersion":VERSION,"license":"https://www.apache.org/licenses/LICENSE-2.0",
  "url":BASE+"/","downloadUrl":GH+"/releases","codeRepository":GH,
  "description":"Free, read-only dashboard that finds problems in Kubernetes and Amazon EKS clusters and shows the cause and the fix.",
  "offers":{"@type":"Offer","price":"0","priceCurrency":"USD"},"author":{"@type":"Person","name":"Alex Lytvynenko"},"publisher":{"@id":BASE+"/#org"}}

feat = [
 ("lighthouse","Worst problem first","Findings with one cause are one entry, named after the broken thing: &ldquo;checkout-api keeps crashing&rdquo;, where other tools list three CrashLoopBackOff pods."),
 ("list","Commands with your names in them","Each problem has numbered steps. The kubectl commands already contain your pod, namespace and container."),
 ("cloud","EKS problems kubectl does not show","IAM roles that do not exist, subnets running out of addresses, versions leaving support, a missing EBS driver, node groups EKS reports as unhealthy."),
 ("clock","History","When a problem first appeared, what is new or fixed since the last scan, and the health score over time. It is kept in a file if you mount a volume."),
 ("bell","Alerts","Each new problem goes to Slack or a webhook once. You can mute a problem for a while or for good, and write down why."),
 ("shield","See what was skipped","The Checks page lists what ran, what passed and what was skipped because a permission or an AWS answer was missing."),
]
feat_html = "".join(f'<li>{icon(i,34)}<h3>{a}</h3><p>{b}</p></li>' for i,a,b in feat)
faq_html = "".join(f'<details><summary>{html.escape(q)}</summary><p>{html.escape(a)}</p></details>' for q,a in faq)

SAMPLE = """<div class="sample" role="figure" aria-label="Text of one problem from the sample cluster">
<p class="tag">Sample cluster shop-prod &middot; High &middot; namespace shop</p>
<h3>checkout-api keeps crashing</h3>
<p>Container &ldquo;app&rdquo; exits with code 1 soon after it starts, so Kubernetes keeps restarting it (23 restarts). First seen 7 days ago.</p>
<p class="lbl">What eksplain saw, the last log lines of the previous run</p>
<pre class="log">INFO  starting checkout-api 1.8.2
INFO  connecting to postgres at orders-db:5432
FATAL password authentication failed for user "checkout"</pre>
<p class="lbl">Steps it suggests</p>
<ol>
<li>Read the full log of the run that crashed: <code>kubectl logs checkout-api-dthdztvrs-2q7mj -n shop -c app --previous</code></li>
<li>Check what changed in the last releases: <code>kubectl rollout history deployment/checkout-api -n shop</code></li>
<li>If the latest release caused it, go back: <code>kubectl rollout undo deployment/checkout-api -n shop</code></li>
</ol></div>"""

home = f"""
<section class="hero"><div class="wrap herogrid">
<div>
<p class="eyebrow">Kubernetes and Amazon EKS</p>
<h1>See what is wrong with your cluster, and how to fix it</h1>
<p class="lead">eksplain reads a Kubernetes or Amazon EKS cluster, lists what is broken, and gives the likely cause with commands to try. It runs in your browser and cannot change anything.</p>
<p class="cta"><a class="btn" href="/install/">Install</a> <a class="btn ghost" href="{GH}">Source on GitHub</a></p>
</div>
<img class="hero-img" src="{ASSET['hero']}" width="1600" height="800" alt="eksplain: a lighthouse beam picks out one faulty container on a cargo ship. Slogan: Sheds light on every fault, for Kubernetes and Amazon EKS.">
</div>
<div class="wrap">
<pre class="code" aria-label="Install command"><code>{html.escape(CMD_DOCKER)}</code></pre>
<p class="note">Then open http://localhost:8000. You need Docker and a kubectl context that works. This is fine as it is on macOS and Windows. A cluster on the same Linux machine needs <code>--network host</code>, see the <a href="/install/#docker">install page</a>.</p>
</div>
<div class="scallop" aria-hidden="true"></div></section>

<section id="tour" class="paper"><div class="wrap">
<p class="eyebrow dk">How it works</p>
<h2>Scan, open the worst problem, copy the command</h2>
<p class="sub">The overview shows a ship for every node and a container for every pod. A lit container has a problem. Click it to see the cause, the steps and the evidence.</p>
<div class="frame"><img src="{ASSET['demo']}" width="{gw}" height="{gh}" loading="lazy" alt="A short tour: the overview shows a crashing pod lit up, one click opens its problem with the cause and the commands to fix it, then the list of checks and the health score over time."></div>
<p class="cap">Sample data from a made-up cluster, eksplain {VERSION}. <a href="{ASSET['demo']}">Open the clip full size</a>.</p>
</div></section>

<section class="night" id="features"><div class="wrap">
<p class="eyebrow">What it does</p>
<h2>What you get</h2>
<ul class="cards">{feat_html}</ul>
</div></section>

<section class="paper"><div class="wrap split">
<div><p class="eyebrow dk">A problem page</p><h2>The cause, the steps and the evidence</h2>
<p>Every problem page says why eksplain reported it: the log lines, the events or the answer from AWS. The steps below are for a crashing pod in the sample cluster.</p>
{SAMPLE}
<p><a href="/checks/">See all {N} checks</a> or read <a href="/guides/">the troubleshooting guides</a>.</p></div>
<div class="frame">{img("problem-light","A problem page in eksplain: the cause, numbered steps with commands to copy, and the last log lines")}</div>
</div></section>

<section class="night"><div class="wrap">
<p class="eyebrow">The dashboard</p>
<h2>Light, dark, and on a phone</h2>
<p class="sub">The page updates when a scan finishes. It has a light and a dark theme and a layout for phones. Nothing loads from outside your cluster, because clusters often have no internet access.</p>
<div class="duo">
<figure class="frame"><picture><source media="(max-width:700px)" srcset="{ASSET['phone-light']}">{img("overview-light","The eksplain overview in the light theme: health score 54 out of 100, a map of four nodes, and the first problems")}</picture><figcaption>Light</figcaption>
<div class="phoneframe">{img("phone-light","The eksplain overview on a phone in the light theme")}</div></figure>
<figure class="frame"><picture><source media="(max-width:700px)" srcset="{ASSET['phone-dark']}">{img("overview-dark","The eksplain overview in the dark theme, the same cluster")}</picture><figcaption>Dark</figcaption></figure>
</div>
</div></section>

<section class="paper" id="eks"><div class="wrap">
<p class="eyebrow dk">Amazon EKS</p>
<h2>The EKS checks read IAM and AWS too</h2>
<div class="two">
<ul class="tick">
<li>Cluster and add-on versions against the AWS support calendar</li>
<li>Free IP addresses in the node groups' subnets, and nodes that could not give a pod an address</li>
<li>The <code>aws-auth</code> ConfigMap and the node roles in it</li>
<li>IRSA annotations that name a role that does not exist</li>
<li>Managed node group health</li>
<li>The EBS CSI driver, and load balancers that never got an address</li>
</ul>
<div class="card"><h3>Read-only on AWS too</h3><p>The IAM policy has nine read calls and nothing that writes. See <a href="/install/#eks">the policy and the Helm install</a>.</p>
<p class="limit">The EKS checks have only run against a mock of the AWS APIs so far, not on a real EKS cluster. The Kubernetes checks do not depend on AWS.</p></div>
</div>
</div></section>

<section class="night" id="who"><div class="wrap two">
<div><p class="eyebrow">Who it is for</p><h2>Small teams, and whoever is on call</h2>
<ul class="tick">
<li>Teams that run Kubernetes or EKS without a platform group</li>
<li>Whoever is on call and wants a likely cause and a command to try</li>
<li>Anyone learning Kubernetes who wants to see why a pod fails</li>
</ul></div>
<div class="card dkcard"><h3>What it does not do</h3>
<ul class="plain"><li>No metrics or tracing. It does not replace Prometheus or an APM.</li>
<li>One cluster per install. No multi-cluster view.</li>
<li>No login and no roles, so keep it on a trusted network.</li>
<li>History is stored in a file on one volume. Without a volume it starts empty after a restart.</li>
<li>No AI explanations. The causes and steps are written by hand for each check.</li></ul>
<p><a href="/compare/">How it differs from k9s, Lens, Robusta, K8sGPT and others</a></p></div>
</div></section>

<section class="paper" id="faq"><div class="wrap narrow">
<p class="eyebrow dk">FAQ</p>
<h2>Questions</h2>
{faq_html}
</div></section>

<section class="cta2"><div class="wrap">
{RULE}
<h2>Install it</h2>
<p class="sub">One Docker command, or Helm inside the cluster. If a finding needs a concept you want to brush up on, <a href="{KL}/k8s/">keeplearning.dev has free Kubernetes quizzes and hands-on tasks</a>, and <a href="/learn/">this site lists the ones that match the problems above</a>.</p>
<p class="cta"><a class="btn" href="/install/">Install eksplain</a> <a class="btn ghost" href="{GH}/releases">Release {VERSION}</a> <a class="btn ghost" href="/changelog/">Changelog</a></p>
<p class="about">Built by Alex Lytvynenko as an open-source project. Current version {VERSION}.</p>
</div></section>
"""
write("/", page("/", "eksplain: find what is wrong with your Kubernetes or EKS cluster",
    f"Free, open-source, read-only dashboard for Kubernetes and Amazon EKS. {N} checks find crash loops, OOMKills, IRSA and aws-auth mistakes and show the cause and the commands to fix them.",
    home, schema=[app_schema, faq_schema], og_title="eksplain: sheds light on every Kubernetes and EKS fault"))

# ============================== CHECKS ==============================
sev_cls = {"critical":"s-crit","high":"s-high","medium":"s-med","low":"s-low"}
sections = ""
for g, ic in GROUPS:
    rows = ""
    for cid,t,sev,gg,d,slug in CHECKS:
        if gg != g: continue
        anchor = cid.replace(".", "")
        link = (f'<a class="more" href="/guides/{slug}/">Read the guide</a>' if slug
                else f'<a class="more" href="{GH}/blob/main/docs/checks.md#{anchor}">Detection details</a>')
        rows += (f'<article class="check"><header><h3>{t}</h3><span class="sev {sev_cls[sev]}">{sev}</span></header>'
                 f'<p>{d}</p><div class="foot"><code>{cid}</code>{link}</div></article>')
    sections += f'<h2 class="grp" id="{g.lower().replace(" ","-")}">{icon(ic,30)}{g}</h2><div class="grid">{rows}</div>'
checks_body = band("The checks", f"{N} checks, and what each one finds",
    "Each check looks at a snapshot of your cluster and never calls an API or changes anything. A problem costs points of the health score by severity: 25 for critical, 10 for high, 3 for medium, 1 for low.",
    crumbs_html(("eksplain","/"),("Checks","/checks/"))) + f"""
<section class="paper"><div class="wrap">
{sections}
<h2 class="grp">{icon("gear",30)}How the score works</h2>
<p>The score is <code>round(100 &times; 75 / (75 + penalty))</code>. Five crashing pods of one Deployment count as one problem. The score never reaches zero, so fixing a problem raises it even on a cluster in bad shape.</p>
<p>The detection logic and evidence of every check are in the <a href="{GH}/blob/main/docs/checks.md">check reference on GitHub</a>. If a check names something you do not know yet, <a href="{KL}/k8s/">the Kubernetes quiz on keeplearning.dev</a> covers the basics.</p>
</div></section>"""
il = {"@type":"ItemList","name":"eksplain checks","numberOfItems":N,"itemListElement":[
    {"@type":"ListItem","position":i+1,"name":c[1]} for i,c in enumerate(CHECKS)]}
write("/checks/", page("/checks/", f"{N} Kubernetes and EKS checks: crash loops, OOMKilled, IRSA, aws-auth | eksplain",
    "Every check eksplain runs: CrashLoopBackOff, OOMKilled, ImagePullBackOff, pending pods, PVCs, CoreDNS, deprecated APIs, EKS versions, VPC CNI addresses, aws-auth, IRSA and more.",
    checks_body, schema=[il], crumbs=[("eksplain","/"),("Checks","/checks/")]))

# ============================== GUIDES ==============================

LEARN = {
 "crashloopbackoff": ("k8s", 'Restart policies, probes and exit codes are all in the <a href="{KL}/k8s/">Kubernetes quiz</a>, which also has hands-on tasks.'),
 "oomkilled": ("k8s", 'To get requests and limits straight, try the questions on them in the <a href="{KL}/k8s/">Kubernetes quiz and tasks</a>.'),
 "imagepullbackoff": ("docker", 'Tags, digests and registries are covered in the <a href="{KL}/docker/">Docker quiz and tasks</a>.'),
 "pod-pending-insufficient-resources": ("k8s", 'Scheduling and resource requests have their own questions in the <a href="{KL}/k8s/">Kubernetes practice</a>.'),
 "pvc-pending": ("k8s", 'Volumes, claims and StorageClasses are part of the <a href="{KL}/k8s/">Kubernetes quiz</a>.'),
 "service-no-endpoints": ("k8s", 'Labels and selectors are a good place to start in the <a href="{KL}/k8s/">Kubernetes quiz</a>.'),
 "coredns-not-working": ("networking", 'If DNS is hazy, the <a href="{KL}/networking/">networking quiz</a> covers names, records and resolvers.'),
 "node-notready": ("linux", 'Most node problems end at a Linux host. The <a href="{KL}/linux/">Linux quiz</a> covers processes, disks and services.'),
 "irsa-role-not-found": ("security", 'The ideas behind roles and least privilege are in the <a href="{KL}/security/">security quiz</a>.'),
 "aws-auth-configmap": ("yaml", 'Mistakes in this ConfigMap are usually YAML mistakes. The <a href="{KL}/yaml/">YAML quiz and tasks</a> cover indentation and lists.'),
 "vpc-cni-ip-exhaustion": ("networking", 'CIDR blocks and subnets are explained in the <a href="{KL}/networking/">networking quiz</a>.'),
 "ebs-csi-driver-missing": ("k8s", 'StorageClasses and provisioners are part of the <a href="{KL}/k8s/">Kubernetes quiz</a>.'),
 "eks-version-support": ("k8s", 'Which objects and API versions change between releases is a topic in the <a href="{KL}/k8s/">Kubernetes practice</a>.'),
 "liveness-readiness-probe-failing": ("k8s", 'The <a href="{KL}/k8s/">Kubernetes quiz and tasks</a> have questions on liveness, readiness and startup probes.'),
 "deployment-rollout-stuck": ("k8s", 'Rolling updates and rollbacks are in the <a href="{KL}/k8s/">Kubernetes quiz</a>. Helm releases that fail are in the <a href="{KL}/helm/">Helm quiz</a>.'),
 "job-cronjob-failed": ("k8s", 'Jobs and CronJobs come up in the <a href="{KL}/k8s/">Kubernetes quiz and tasks</a>.'),
 "ingress-not-routing": ("k8s", 'Ingress rules and Services are covered in the <a href="{KL}/k8s/">Kubernetes practice</a>. For the HTTP side, see the <a href="{KL}/http/">HTTP quiz</a>.'),
 "admission-webhook-unavailable": ("k8s", 'Admission control is a more advanced topic in the <a href="{KL}/k8s/">Kubernetes quiz</a>.'),
}
def learn_box(g):
    path, sent = LEARN[g["slug"]] if "slug" in g else g["learn"]
    return (f'<aside class="learnbox">{icon("book",34)}<div><h2>Practise this</h2>'
            f'<p>{sent.format(KL=KL)}</p></div></aside>')

for g in G:
    cs = next(c for c in CHECKS if c[0] == g["check"])
    rel = "".join(f'<li><a href="/guides/{s}/">{GSLUG[s]["h1"]}</a></li>' for s in g["related"])
    plain_h1 = re.sub("<[^>]+>", "", html.unescape(g["h1"]))
    sections_ = {
      "causes": f"<h2>Common causes</h2><ul class=\"tick\">{''.join(f'<li>{c}</li>' for c in g['causes'])}</ul>",
      "check": f"<h2>Check it yourself</h2><pre class=\"code\"><code>{html.escape(g['commands'])}</code></pre>",
    }
    order = ["check","causes"] if g["slug"] in CHECK_FIRST else ["causes","check"]
    eks_note = ('<p class="limit">The EKS checks have only run against a mock of the AWS APIs so far, not on a real EKS cluster.</p>'
                if g["group"] == "Amazon EKS" else "")
    body = band(g["group"], g["h1"], g["intro"], crumbs_html(("eksplain","/"),("Guides","/guides/"),(html.escape(plain_h1),"#"))) + f"""
<section class="paper"><div class="wrap narrow prose">
<p class="first"><strong>Start here:</strong> {html.escape(g["first"])}</p>
<p class="meta">Check <code>{g["check"]}</code> &middot; severity <span class="sev {sev_cls[cs[2]]}">{cs[2]}</span></p>
{eks_note}
{sections_[order[0]]}
{sections_[order[1]]}
<h2>How to fix it</h2>
<ol class="steps">{"".join(f"<li>{x}</li>" for x in g["fix"])}</ol>
<h2>How eksplain finds it</h2>
<p>{g["how"]} <a href="{GH}/blob/main/docs/checks.md#{g["check"].replace(".","")}">Detection details on GitHub</a>.</p>
{learn_box(g)}
<h2>Related guides</h2>
<ul class="plain">{rel}<li><a href="/install/">Install eksplain and scan your own cluster</a></li></ul>
</div></section>"""
    art = {"@type":"TechArticle","headline":plain_h1,"description":g["desc"],"inLanguage":"en",
           "dateModified":TODAY,"author":{"@type":"Person","name":"Alex Lytvynenko"},"publisher":{"@id":BASE+"/#org"},
           "mainEntityOfPage":BASE+f"/guides/{g['slug']}/"}
    write(f"/guides/{g['slug']}/", page(f"/guides/{g['slug']}/", f"{plain_h1} | eksplain", g["desc"], body, schema=[art],
        crumbs=[("eksplain","/"),("Guides","/guides/"),(plain_h1,f"/guides/{g['slug']}/")]))

gl = ""
for grp, ic in GROUPS:
    items = [g for g in G if g["group"] == grp]
    if not items: continue
    gl += f'<h2 class="grp">{icon(ic,30)}{grp}</h2><div class="grid">' + "".join(
        f'<a class="tile" href="/guides/{g["slug"]}/"><h3>{g["h1"]}</h3><p>{g["desc"]}</p></a>' for g in items) + "</div>"
write("/guides/", page("/guides/", "Kubernetes and EKS troubleshooting guides | eksplain",
    "Guides for CrashLoopBackOff, OOMKilled, ImagePullBackOff, Pending pods, stuck PVCs, CoreDNS, NotReady nodes, IRSA, aws-auth, VPC CNI and the EBS CSI driver: causes, commands and fixes.",
    band("Guides","Troubleshooting guides", f"One page for each common failure: what it means, the usual causes, the commands to check, and the fix. {len(G)} so far.", crumbs_html(("eksplain","/"),("Guides","/guides/")))
    + f'<section class="paper"><div class="wrap">{gl}<p class="after">Want to see the same checks on your own cluster? <a href="/install/">Install eksplain</a>. New to the basics? <a href="{KL}/k8s/">Practise Kubernetes on keeplearning.dev</a>.</p></div></section>',
    crumbs=[("eksplain","/"),("Guides","/guides/")]))

# ============================== COMPARE ==============================
rows = [
 ("k9s","A terminal UI for browsing and managing a cluster, with plugins and skins. Apache-2.0.","It is a fast way to look around and act. It does not run checks and explain causes. Use it next to eksplain."),
 ("Kubernetes Dashboard","The official web UI. Its repository was archived on 21 January 2026 and points to Headlamp as the replacement.","A general browser for objects. It lists them, it does not diagnose them."),
 ("Headlamp","An extensible Kubernetes web UI, now under Kubernetes SIG UI.","Same idea: a UI to browse and manage. eksplain only reads, and gives diagnoses."),
 ("Lens","A desktop Kubernetes IDE from Mirantis. It has a free tier and paid plans; check its pricing page for the current terms.","A full management tool with terminals, Helm and logs. eksplain has no actions at all."),
 ("K8sGPT","An open-source (Apache-2.0) command-line tool with a set of analyzers for pods, services, PVCs, nodes and more. An AI backend is optional, for plain-language explanations. There is also an operator for running it in a cluster.","The closest in spirit. K8sGPT covers more Kubernetes object types and can use an LLM. eksplain has a dashboard with history and muting, and reads EKS and AWS details such as IAM roles and subnets."),
 ("Robusta and HolmesGPT","Robusta (MIT) enriches Prometheus alerts and sends them to Slack and other places, with a free hosted UI. HolmesGPT is an AI troubleshooting agent that became a CNCF Sandbox project in October 2025, and needs an LLM.","They start from alerts and metrics you already have. eksplain needs no Prometheus and no LLM and scans the cluster on its own."),
 ("Komodor","A commercial platform for troubleshooting and managing Kubernetes. See its pricing page for the plans.","A hosted product with a much larger scope. eksplain is free and self-hosted, and covers far less."),
]
tr = "".join(f"<tr><th scope='row'>{a}</th><td>{b}</td><td>{c}</td></tr>" for a,b,c in rows)
compare_body = band("Compare","eksplain next to other Kubernetes tools",
    "This page says what each tool is for and where eksplain fits. It was written on 2 January 2027 from each project's own pages, so check them for anything that has changed since.",
    crumbs_html(("eksplain","/"),("Compare","/compare/"))) + f"""
<section class="paper"><div class="wrap">
<div class="tablewrap"><table class="cmp"><thead><tr><th>Tool</th><th>What it is</th><th>Compared with eksplain</th></tr></thead><tbody>{tr}</tbody></table></div>
<h2>What eksplain is for</h2>
<p>It is a read-only diagnosis dashboard for one cluster, with a focus on what goes wrong in Amazon EKS. You install it, open a page, and see a short list of problems with their causes and commands. It is free, has no account and sends nothing out.</p>
<h2>Pick something else when</h2>
<ul class="plain">
<li>You need metrics, tracing or alert routing. Look at Prometheus with Robusta, or a commercial platform.</li>
<li>You manage many clusters or need roles and single sign-on. eksplain has neither.</li>
<li>You want to act on the cluster from the UI. Use k9s, Lens or Headlamp.</li>
<li>You want an LLM to explain a failure in its own words. Try K8sGPT or HolmesGPT.</li>
<li>You need something that is already proven on real EKS clusters. The EKS checks of eksplain have only run against a mock of AWS so far.</li>
</ul>
<p>Next: <a href="/checks/">what the checks cover</a> or <a href="/install/">install it</a> and try it on a test cluster.</p>
</div></section>"""
write("/compare/", page("/compare/", "eksplain compared with k9s, Lens, K8sGPT, Robusta and Komodor",
    "How eksplain differs from k9s, Headlamp, Lens, K8sGPT, Robusta, HolmesGPT and Komodor: what each tool is for, what it costs, and when to pick another one.",
    compare_body, crumbs=[("eksplain","/"),("Compare","/compare/")]))

# ============================== INSTALL ==============================
install_body = band("Install","Install eksplain",
    "Two ways: run it on your computer against the cluster kubectl points at, or install it inside a cluster with Helm. Both only read.",
    crumbs_html(("eksplain","/"),("Install","/install/"))) + f"""
<section class="paper"><div class="wrap narrow prose">
<h2 id="docker">1. On your computer, with Docker</h2>
<p>You need Docker and a kubeconfig. This starts the published image. Then open <code>http://localhost:8000</code>.</p>
<pre class="code"><code>{html.escape(CMD_DOCKER)}</code></pre>
<ul class="plain">
<li><strong>EKS:</strong> if the kubeconfig came from <code>aws eks update-kubeconfig</code>, eksplain takes the cluster name, region and profile from it and runs the EKS checks too. With SSO, run <code>aws sso login</code> first.</li>
<li><strong>Credentials in variables:</strong> leave out the <code>~/.aws</code> line and add <code>-e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN</code>.</li>
<li><strong>kind, k3d or Docker Desktop on macOS or Windows:</strong> the command works as it is.</li>
<li><strong>A local cluster on Linux:</strong> add <code>--network host</code>. The <a href="{GH}#local-clusters">README</a> has the full command.</li>
<li><strong>minikube:</strong> start it with <code>--embed-certs</code>, so the container can see the certificates.</li>
<li><strong>GKE and AKS:</strong> their kubeconfigs call login plugins that are not in the image. Use Helm below instead.</li>
</ul>

<h2 id="helm">2. Inside a cluster, with Helm</h2>
<pre class="code"><code>helm install eksplain oci://ghcr.io/alex-lytvynenko-dev/charts/eksplain -n eksplain --create-namespace
kubectl -n eksplain port-forward svc/eksplain 8000:8000</code></pre>
<p>eksplain has no login. Do not expose it to a network you do not trust.</p>

<h2 id="eks">3. Amazon EKS, with a role for the service account</h2>
<p>The Kubernetes checks work with the plain <code>helm install</code> above. The EKS checks also need a cluster name, a region and permission to read AWS. Create the policy, then install with a role for the service account:</p>
<pre class="code"><code>curl -fsSLO https://raw.githubusercontent.com/alex-lytvynenko-dev/eksplain/main/deploy/iam/eksplain-readonly-policy.json
aws iam create-policy --policy-name eksplain-readonly \\
  --policy-document file://eksplain-readonly-policy.json

helm upgrade --install eksplain oci://ghcr.io/alex-lytvynenko-dev/charts/eksplain -n eksplain --create-namespace \\
  --set aws.clusterName=&lt;cluster-name&gt; \\
  --set aws.region=&lt;region&gt; \\
  --set serviceAccount.annotations."eks\\.amazonaws\\.com/role-arn"=&lt;role-arn&gt;</code></pre>
<p>The policy has nine read calls and nothing that writes. Creating the role with eksctl is in the <a href="{GH}#install-in-an-eks-cluster">README</a>. The EKS checks have only run against a mock of the AWS APIs so far. If you run them on a real cluster, please <a href="{GH}/issues">tell us what you find</a>.</p>

<h2 id="requirements">What you need</h2>
<ul class="plain"><li>Docker, or Helm 3 and kubectl for the in-cluster install</li><li>A kubeconfig that can list pods, nodes and events (the chart's role has get, list and watch only)</li><li>For the EKS checks: the nine read permissions above</li></ul>

<aside class="learnbox">{icon("book",34)}<div><h2>Unsure about a term in a finding?</h2><p>Probes, requests and selectors all come up. The <a href="{KL}/k8s/">Kubernetes quiz and tasks on keeplearning.dev</a> are free and need no account.</p></div></aside>
</div></section>"""
howto = {"@type":"HowTo","name":"Install eksplain and scan a Kubernetes or EKS cluster","totalTime":"PT2M",
  "step":[{"@type":"HowToStep","name":"Run the container","text":"Run the ghcr.io/alex-lytvynenko-dev/eksplain image with your kubeconfig mounted read-only."},
          {"@type":"HowToStep","name":"Open the dashboard","text":"Open http://localhost:8000 and read the worst problem first."}]}
write("/install/", page("/install/", "Install eksplain: one Docker command or Helm, for Kubernetes and EKS",
    "Install eksplain with one docker run against your kubectl context, or with Helm inside the cluster. Read-only IAM policy and IRSA steps for Amazon EKS.",
    install_body, schema=[howto], crumbs=[("eksplain","/"),("Install","/install/")]))

# ============================== LEARN ==============================
topics = [
 ("k8s","Kubernetes","quiz and hands-on tasks","lighthouse","Pods, Deployments, Services, probes and resources, the objects most findings are about."),
 ("helm","Helm","quiz","box","Charts, values, upgrades and rollbacks. Useful for the Helm install and for a release that fails."),
 ("docker","Docker","quiz and tasks","ship","Images, tags and registries, which is where image pull errors start."),
 ("yaml","YAML","quiz and tasks","list","Indentation and lists. A broken aws-auth ConfigMap is usually a YAML slip."),
 ("linux","Linux","quiz","gear","Processes, disks and services. Node problems end up here."),
 ("networking","Networking","quiz","wave","Addresses, subnets, ports and DNS, for CNI and Service problems."),
 ("security","Security","quiz","key","Least privilege and secrets, the thinking behind IAM roles and a read-only tool."),
]
tl = "".join(f'<a class="tile" href="{KL}/{s}/">{icon(ic,34)}<h3>{t}</h3><p>{d}</p><span class="go">{k} on keeplearning.dev</span></a>' for s,t,k,ic,d in topics)
learn_body = band("Learn","Brush up on the basics behind the findings",
    f'eksplain shows what is wrong. These free quizzes and tasks on <a href="{KL}/">keeplearning.dev</a> help you understand why. They run in your browser and need no account.',
    crumbs_html(("eksplain","/"),("Learn","/learn/"))) + f"""
<section class="paper"><div class="wrap">
<div class="grid tiles">{tl}</div>
<h2>From a problem to a topic</h2>
<div class="tablewrap"><table class="cmp"><thead><tr><th>Problem</th><th>Practise</th></tr></thead><tbody>
<tr><th scope="row"><a href="/guides/crashloopbackoff/">Pod in CrashLoopBackOff</a></th><td><a href="{KL}/k8s/">Kubernetes: pods and restarts</a></td></tr>
<tr><th scope="row"><a href="/guides/oomkilled/">OOMKilled</a></th><td><a href="{KL}/k8s/">Kubernetes: requests and limits</a></td></tr>
<tr><th scope="row"><a href="/guides/imagepullbackoff/">ImagePullBackOff</a></th><td><a href="{KL}/docker/">Docker: images and registries</a></td></tr>
<tr><th scope="row"><a href="/guides/service-no-endpoints/">Service with no endpoints</a></th><td><a href="{KL}/k8s/">Kubernetes: Services and selectors</a></td></tr>
<tr><th scope="row"><a href="/guides/aws-auth-configmap/">Broken aws-auth</a></th><td><a href="{KL}/yaml/">YAML</a></td></tr>
<tr><th scope="row"><a href="/guides/vpc-cni-ip-exhaustion/">VPC CNI out of addresses</a></th><td><a href="{KL}/networking/">Networking</a></td></tr>
</tbody></table></div>
<p class="after">All the guides are <a href="/guides/">here</a>. Or <a href="/install/">install eksplain</a> and look at your own cluster.</p>
</div></section>"""
write("/learn/", page("/learn/", "Learn Kubernetes, Helm and Docker basics for troubleshooting | eksplain",
    "Free Kubernetes, Helm, Docker, YAML, Linux and networking quizzes and hands-on tasks on keeplearning.dev, matched to the problems eksplain finds in a cluster.",
    learn_body, crumbs=[("eksplain","/"),("Learn","/learn/")]))

# ============================== CHANGELOG ==============================
def inline(s):
    s = html.escape(s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
INTERNAL = re.compile(r"(\.bb/|Agent rules|role skills|`make |make check|Guard tests|how-it-works|simulator|VM_HOST|LIVE=1|mock lab|pre-push|GitHub Actions|test-ui|sim\.serve|Makefile|lint|Dockerfile\.backend|Targets that change|Scenarios are not applied|scenario)", re.I)
out, in_ul = [], 0
for line in CL.splitlines():
    if line.startswith("## "):
        m = re.match(r"## \[(.*?)\](.*)", line)
        if not m or m.group(1) in ("Unreleased", "0.1.0"): out.append("__skip__"); continue
        out += ["</ul>"] * in_ul; in_ul = 0
        out.append(f'<h2 id="v{m.group(1)}">Version {m.group(1)}<span class="date">{m.group(2).strip(" -")}</span></h2>')
    elif out and out[-1] == "__skip__" and not line.startswith("## "): continue
    elif line.startswith("### "): out += ["</ul>"] * in_ul; in_ul = 0; out.append(f"<h3>{inline(line[4:])}</h3>")
    elif re.match(r"\s*- ", line) and INTERNAL.search(line): continue
    elif re.match(r"\s*- ", line):
        if not in_ul: out.append("<ul>"); in_ul = 1
        out.append(f"<li>{inline(re.sub(r'^\s*- ', '', line))}</li>")
    elif line.strip() and not line.startswith("#") and in_ul is not None and out and out[-1] != "__skip__" and any(x.startswith("<h2") for x in out):
        out.append(f"<p>{inline(line.strip())}</p>")
out += ["</ul>"] * in_ul
cl_html = "\n".join(x for x in out if x != "__skip__")
write("/changelog/", page("/changelog/", "eksplain changelog: what changed in each version",
    "What changed in each eksplain release since 0.2.0, written for people who run it.",
    band("Changelog","What changed in each version", f"The latest version is {VERSION}. Releases and the image are on <a href='{GH}/releases'>GitHub</a>. Version 0.1.0 was an early preview and is not listed.", crumbs_html(("eksplain","/"),("Changelog","/changelog/")))
    + f'<section class="paper"><div class="wrap narrow prose cl">{cl_html}</div></section>', crumbs=[("eksplain","/"),("Changelog","/changelog/")]))

# ============================== 404 and files ==============================
write("/404.html", page("/404.html", "Page not found | eksplain", "This page does not exist.",
    band("404","Page not found","Try the <a href='/'>home page</a>, the <a href='/checks/'>checks</a> or the <a href='/install/'>install guide</a>.")))
s = open(DIST + "/404.html").read().replace('<meta name="robots" content="index, follow, max-image-preview:large">','<meta name="robots" content="noindex">')
open(DIST + "/404.html","w").write(s)

urls = ["/","/checks/","/guides/"] + [f"/guides/{g['slug']}/" for g in G] + ["/compare/","/install/","/learn/","/changelog/"]
open(DIST+"/sitemap.xml","w").write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
    "".join(f"<url><loc>{BASE}{u}</loc><lastmod>{TODAY}</lastmod></url>\n" for u in urls) + "</urlset>\n")
open(DIST+"/robots.txt","w").write(f"User-agent: *\nAllow: /\n\nSitemap: {BASE}/sitemap.xml\n")
open(DIST+"/llms.txt","w").write(f"""# eksplain

> eksplain is a free, open-source (Apache-2.0), read-only dashboard for Kubernetes and Amazon EKS. It runs {N} checks and shows each problem with its likely cause, commands to fix it and the evidence. Version {VERSION}. The EKS checks have only run against a mock of the AWS APIs so far, not on a real EKS cluster.

- [Home]({BASE}/): overview and FAQ
- [Checks]({BASE}/checks/): what each of the {N} checks finds
- [Guides]({BASE}/guides/): troubleshooting guides for common Kubernetes and EKS failures
- [Compare]({BASE}/compare/): how eksplain differs from k9s, Lens, K8sGPT, Robusta, Komodor
- [Install]({BASE}/install/): docker run and Helm, IAM read-only policy
- [Learn]({BASE}/learn/): Kubernetes, Helm and Docker practice on keeplearning.dev
- [Changelog]({BASE}/changelog/)
- [Source]({GH})
""")
open(DIST+"/_headers","w").write("""/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  X-Frame-Options: DENY
/img/*
  Cache-Control: public, max-age=31536000, immutable
/fonts/*
  Cache-Control: public, max-age=31536000, immutable
/style.*
  Cache-Control: public, max-age=31536000, immutable
""")
shutil.copy(HERE + "/src/style.css", DIST + f"/style.{CSSHASH}.css")
# Google Search Console ownership file
open(DIST + "/google0d9a2e2dbd780f8a.html", "w").write("google-site-verification: google0d9a2e2dbd780f8a.html")
print("built", sum(len(f) for _,_,f in os.walk(DIST)), "files;", len(urls), "pages; version", VERSION)
