import contextlib
import hashlib
import http.client
import io
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

TAILSCALE_ROOT = "/opt/tailscale"
TAILSCALE = TAILSCALE_ROOT + "/tailscale"
TAILSCALE_INDEX = "https://pkgs.tailscale.com/stable/?mode=json"
TAILSCALE_PACKAGES = "https://pkgs.tailscale.com/stable/"
TAILSCALE_DIRECTORIES = (TAILSCALE_ROOT, "/etc/systemd/system/tailscaled.service.d", "/etc/default", "/etc/profile.d",
                         "/etc/atomic-update.conf.d")
TAILSCALE_PROFILE = 'PATH="$PATH:/opt/tailscale"\n'
TAILSCALE_OVERRIDE = (
    "[Service]\n"
    "ExecStartPre=\n"
    "ExecStartPre=/opt/tailscale/tailscaled --cleanup\n"
    "ExecStart=\n"
    "ExecStart=/opt/tailscale/tailscaled --state=/var/lib/tailscale/tailscaled.state"
    " --socket=/run/tailscale/tailscaled.sock --port=${PORT} $FLAGS\n"
    "ExecStopPost=\n"
    "ExecStopPost=/opt/tailscale/tailscaled --cleanup\n"
)
TAILSCALE_ATOMIC_UPDATE = (
    "/etc/default/tailscaled\n"
    "/etc/profile.d/tailscale.sh\n"
)
ISCSI_ROOT = "/opt/iscsi"
ISCSI_MIRROR = "https://steamdeck-packages.steamos.cloud/archlinux-mirror/{0}/os/x86_64"
ISCSI_PACKAGE = "-[a-zA-Z0-9.+_~-]+-x86_64\\.pkg\\.tar\\.(zst|xz|gz)"
ISCSI_DIRECTORIES = (ISCSI_ROOT + "/bin", ISCSI_ROOT + "/lib", "/etc/iscsi", "/etc/ld.so.conf.d",
                     "/etc/atomic-update.conf.d", "/etc/systemd/system/k3s-agent.service.d", "/etc/udev/rules.d")
ISCSID_CONF = "/etc/iscsi/iscsid.conf"
INITIATOR = "/etc/iscsi/initiatorname.iscsi"
ISCSI_MOUNT = (
    "[Unit]\n"
    "Description=Expose persistent iSCSI binaries to host workloads\n"
    "RequiresMountsFor=/opt/iscsi/bin\n"
    "Before=iscsid.service k3s-agent.service\n"
    "\n"
    "[Mount]\n"
    "What=/opt/iscsi/bin\n"
    "Where=/usr/local/sbin\n"
    "Type=none\n"
    "Options=bind,ro\n"
    "\n"
    "[Install]\n"
    "WantedBy=multi-user.target\n"
)
ISCSI_SERVICE = (
    "[Unit]\n"
    "Description=Open-iSCSI daemon on SteamOS\n"
    "Requires=usr-local-sbin.mount\n"
    "After=usr-local-sbin.mount\n"
    "RequiresMountsFor=/opt/iscsi\n"
    "\n"
    "[Service]\n"
    "Type=notify\n"
    "ExecStartPre=/usr/bin/ldconfig\n"
    "ExecStartPre=/sbin/modprobe iscsi_tcp\n"
    "ExecStart=/opt/iscsi/bin/iscsid -f\n"
    "Restart=on-failure\n"
    "\n"
    "[Install]\n"
    "WantedBy=multi-user.target\n"
)
ISCSI_K3S_DROPIN = (
    "[Unit]\n"
    "Requires=usr-local-sbin.mount iscsid.service\n"
    "After=usr-local-sbin.mount iscsid.service\n"
)
LONGHORN_UDISKS_RULES = "/etc/udev/rules.d/90-longhorn-udisks-ignore.rules"
LONGHORN_UDISKS_RULE = (
    'SUBSYSTEM=="block", ENV{ID_VENDOR}=="IET", ENV{ID_MODEL}=="VIRTUAL-DISK", ENV{UDISKS_IGNORE}="1"\n'
)
ISCSI_ATOMIC_UPDATE = (
    LONGHORN_UDISKS_RULES + "\n"
    "/etc/iscsi/**\n"
    "/etc/ld.so.conf.d/iscsi.conf\n"
    "/etc/systemd/system/usr-local-sbin.mount\n"
    "/etc/systemd/system/iscsid.service\n"
    "/etc/systemd/system/k3s-agent.service.d/iscsi.conf\n"
)
K3S_ROOT = "/opt/k3s"
KUBELET_CONFIG_DIR = K3S_ROOT + "/data/agent/etc/kubelet.conf.d"
NODE_DIR = K3S_ROOT + "/node"
PASSWORD = NODE_DIR + "/password"
RANCHER_PASSWORD = "/etc/rancher/node/password"
CHANNEL = "https://update.k3s.io/v1-release/channels/stable"
RELEASES = "https://github.com/k3s-io/k3s/releases/download/"
CHECKSUMS = "sha256sum-amd64.txt"
CHECKSUM = re.compile("([0-9a-fA-F]{64}) [ *](.+)")
CLUSTER_CIDR = "10.42.0.0/16"
K3S_DIRECTORIES = ("/etc/atomic-update.conf.d", "/etc/profile.d", "/etc/sysctl.d", "/etc/systemd/system",
                   "/etc/rancher/node", "/opt/longhorn", "/var/lib/longhorn", "/var/lib/kubelet")
POD_LOGS_CONFIG = (
    "apiVersion: kubelet.config.k8s.io/v1beta1\n"
    "kind: KubeletConfiguration\n"
    "podLogsDir: /opt/k3s/pod-logs\n"
)
SYSCTL = "net.ipv4.ip_forward = 1\n"
K3S_PROFILE = 'PATH="$PATH:/opt/k3s"\n'
K3S_ATOMIC_UPDATE = (
    "/etc/profile.d/k3s.sh\n"
    "/etc/systemd/system/k3s-agent.service\n"
    "/etc/systemd/system/var-lib-longhorn.mount\n"
    "/etc/systemd/system/var-lib-kubelet.mount\n"
    "/etc/systemd/system/etc-rancher-node.mount\n"
    "/etc/sysctl.d/99-steamos-k3s-ip-forward.conf\n"
    "/etc/firewalld/zones/trusted.xml\n"
)
K3S_MOUNT = (
    "[Unit]\n"
    "Description={description}\n"
    "RequiresMountsFor={what}\n"
    "Before=k3s-agent.service\n"
    "\n"
    "[Mount]\n"
    "What={what}\n"
    "Where={where}\n"
    "Type=none\n"
    "Options=bind\n"
    "\n"
    "[Install]\n"
    "WantedBy=multi-user.target\n"
)
K3S_MOUNTS = (
    ("var-lib-longhorn.mount", "Longhorn data on /opt", "/opt/longhorn", "/var/lib/longhorn"),
    ("var-lib-kubelet.mount", "Kubelet data on /opt", "/opt/k3s/kubelet", "/var/lib/kubelet"),
    ("etc-rancher-node.mount", "K3s node password on /opt", "/opt/k3s/node", "/etc/rancher/node"),
)
K3S_SERVICE = (
    "[Unit]\n"
    "Description=K3s agent over Tailscale\n"
    "Wants=network-online.target\n"
    "After=network-online.target tailscaled.service var-lib-longhorn.mount var-lib-kubelet.mount"
    " etc-rancher-node.mount\n"
    "Requires=tailscaled.service var-lib-longhorn.mount var-lib-kubelet.mount etc-rancher-node.mount\n"
    "RequiresMountsFor=/opt/k3s\n"
    "\n"
    "[Service]\n"
    "Type=notify\n"
    "KillMode=process\n"
    "Delegate=yes\n"
    "LimitNOFILE=1048576\n"
    "TasksMax=infinity\n"
    "TimeoutStartSec=0\n"
    "Restart=always\n"
    "RestartSec=5s\n"
    "ExecStartPre=-/sbin/modprobe br_netfilter\n"
    "ExecStartPre=-/sbin/modprobe overlay\n"
    "ExecStartPre=/usr/lib/systemd/systemd-sysctl /etc/sysctl.d/99-steamos-k3s-ip-forward.conf\n"
    "ExecStart=/opt/k3s/k3s agent --config /opt/k3s/config.yaml\n"
    "\n"
    "[Install]\n"
    "WantedBy=multi-user.target\n"
)
K3S_MOUNT_UNITS = ("var-lib-kubelet.mount", "var-lib-longhorn.mount", "etc-rancher-node.mount")


class Failure(Exception):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


def status(code):
    return 128 - code if code < 0 else code


def run(arguments, stdout=None):
    try:
        return status(subprocess.run(arguments, check=False, stdout=stdout).returncode)
    except OSError as error:
        return 126 if isinstance(error, PermissionError) else 127


def require(code, arguments):
    if code:
        raise Failure("command failed: " + " ".join(arguments), code)


def check(arguments):
    require(run(arguments), arguments)


def capture(arguments, env=None):
    try:
        result = subprocess.run(arguments, check=False, env=env, stdout=subprocess.PIPE, encoding="utf-8",
                                errors="surrogateescape")
    except OSError as error:
        return 126 if isinstance(error, PermissionError) else 127, ""
    return status(result.returncode), result.stdout


def output(arguments, env=None):
    code, text = capture(arguments, env)
    require(code, arguments)
    return text.rstrip("\n")


def request(url):
    try:
        return urllib.request.urlopen(url)
    except OSError as error:
        raise Failure(url + ": " + str(error)) from None


def fetch(url):
    with request(url) as response:
        return response.read()


def download(url, path):
    with request(url) as response, open(path, "wb") as stream:
        shutil.copyfileobj(response, stream)


def verify(directory, name, expected):
    with open(os.path.join(directory, name), "rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != expected.lower():
        print(name + ": FAILED", flush=True)
        raise Failure("WARNING: 1 computed checksum did NOT match")
    print(name + ": OK", flush=True)


def replace(path, mode, source):
    directory, name = os.path.split(path)
    descriptor, temporary = tempfile.mkstemp(prefix="." + name + ".", dir=directory)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            shutil.copyfileobj(source, stream)
            os.fchmod(stream.fileno(), mode)
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def write(path, content, mode):
    replace(path, mode, io.BytesIO(content.encode(errors="surrogateescape")))


def copy(source, target, mode=None):
    with open(source, "rb") as stream:
        replace(target, os.fstat(stream.fileno()).st_mode & 0o755 if mode is None else mode, stream)


def extract(archive, directory):
    with tarfile.open(archive) as stream:
        stream.extractall(directory, filter="tar")


def require_steamos():
    if os.geteuid() != 0:
        raise Failure("Run this script as root")
    release = platform.freedesktop_os_release()
    version = re.fullmatch("([0-9]+)\\.([0-9]+)\\.[0-9]+", release.get("VERSION_ID", ""))
    if release.get("ID") != "steamos" or os.uname().machine != "x86_64" or not version:
        raise Failure("x86_64 SteamOS 3.x is required")
    return "extra-" + version[1] + "." + version[2]


def install_tailscale(hostname):
    if not os.path.exists(TAILSCALE_ROOT + "/tailscaled"):
        index = json.loads(fetch(TAILSCALE_INDEX))
        tarballs = index.get("Tarballs") if isinstance(index, dict) else None
        tarball = tarballs.get("amd64") if isinstance(tarballs, dict) else None
        if not isinstance(tarball, str):
            raise Failure("No amd64 tarball in " + TAILSCALE_INDEX)
        with tempfile.TemporaryDirectory(prefix="tmp.") as directory:
            archive = os.path.join(directory, "tailscale.tgz")
            download(TAILSCALE_PACKAGES + tarball, archive)
            extract(archive, directory)
            for path in TAILSCALE_DIRECTORIES:
                os.makedirs(path, exist_ok=True)
            source = os.path.join(directory, tarball.removesuffix(".tgz"))
            copy(source + "/tailscale", TAILSCALE)
            copy(source + "/tailscaled", TAILSCALE_ROOT + "/tailscaled")
            copy(source + "/systemd/tailscaled.service", "/etc/systemd/system/tailscaled.service")
            copy(source + "/systemd/tailscaled.defaults", "/etc/default/tailscaled")
    for path in TAILSCALE_DIRECTORIES:
        os.makedirs(path, exist_ok=True)
    write("/etc/profile.d/tailscale.sh", TAILSCALE_PROFILE, 0o644)
    write("/etc/systemd/system/tailscaled.service.d/override.conf", TAILSCALE_OVERRIDE, 0o644)
    write("/etc/atomic-update.conf.d/tailscale.conf", TAILSCALE_ATOMIC_UPDATE, 0o644)
    check(["hostnamectl", "set-hostname", hostname])
    check(["systemctl", "daemon-reload"])
    check(["systemctl", "enable", "--now", "tailscaled.service"])


def join_tailnet(hostname, authkey):
    if not capture([TAILSCALE, "ip", "-4"])[0]:
        return
    if not authkey:
        raise Failure("Tailscale is not logged in")
    with tempfile.NamedTemporaryFile("w", prefix="tailscale-authkey.", dir="/run") as stream:
        stream.write(authkey)
        stream.flush()
        code = run([TAILSCALE, "up", "--auth-key=file:" + stream.name, "--hostname=" + hostname,
                    "--operator=deck", "--ssh"])
    if code:
        raise Failure("could not log in to Tailscale", code)


def package_entry(names, name, repo):
    pattern = re.compile(re.escape(name) + "-[^/]+/desc")
    entry = ""
    for candidate in names:
        if pattern.fullmatch(candidate):
            if entry:
                raise Failure("Multiple " + name + " records in " + repo + ".db")
            entry = candidate
    if not entry:
        raise Failure("No " + name + " record in " + repo + ".db")
    return entry


def package_fields(database, entry):
    with tarfile.open(database, "r:gz") as archive:
        stream = archive.extractfile(entry)
        text = stream.read().decode(errors="surrogateescape") if stream else ""
    filename = sha = section = ""
    for line in text.split("\n")[:-1]:
        if line == "%FILENAME%":
            section = "filename"
        elif line == "%SHA256SUM%":
            section = "sha"
        elif not line:
            section = ""
        else:
            if section == "filename":
                filename = line
            elif section == "sha":
                sha = line
            section = ""
    return filename, sha


def download_package(directory, url, repo, names, name):
    filename, sha = package_fields(os.path.join(directory, "repo.db"), package_entry(names, name, repo))
    if not re.fullmatch(re.escape(name) + ISCSI_PACKAGE, filename) or not re.fullmatch("[a-fA-F0-9]{64}", sha):
        raise Failure("Invalid filename or SHA256 for " + name)
    download(url + "/" + filename, os.path.join(directory, filename))
    verify(directory, filename, sha)
    target = os.path.join(directory, name)
    os.makedirs(target, exist_ok=True)
    extract(os.path.join(directory, filename), target)
    return target


def initiator_name(iscsi):
    initiator = output([iscsi + "/usr/bin/iscsi-iname"], {**os.environ, "LD_LIBRARY_PATH": ISCSI_ROOT + "/lib"})
    if not initiator.startswith("iqn."):
        raise Failure("Cannot generate an iSCSI initiator name")
    return initiator


def identity(path):
    try:
        details = os.lstat(path)
    except OSError:
        return None
    return details.st_dev, details.st_ino


def read_only_bind(source, target):
    options = capture(["findmnt", "-rn", "-o", "OPTIONS", "-M", target])[1].rstrip("\n")
    return identity(target) == identity(source) and ",ro," in "," + options + ","


def install_iscsi(repo):
    url = ISCSI_MIRROR.format(repo)
    os.makedirs(ISCSI_ROOT, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".download.", dir=ISCSI_ROOT) as directory:
        database = os.path.join(directory, "repo.db")
        download(url + "/" + repo + ".db", database)
        with tarfile.open(database, "r:gz") as archive:
            names = archive.getnames()
        iscsi = download_package(directory, url, repo, names, "open-iscsi")
        isns = download_package(directory, url, repo, names, "open-isns")
        for path in ISCSI_DIRECTORIES:
            os.makedirs(path, exist_ok=True)
        copy(iscsi + "/usr/bin/iscsiadm", ISCSI_ROOT + "/bin/iscsiadm")
        copy(iscsi + "/usr/bin/iscsid", ISCSI_ROOT + "/bin/iscsid")
        copy(iscsi + "/usr/lib/libopeniscsiusr.so.0", ISCSI_ROOT + "/lib/libopeniscsiusr.so.0")
        copy(isns + "/usr/lib/libisns.so.0", ISCSI_ROOT + "/lib/libisns.so.0")
        if not os.path.lexists(ISCSID_CONF):
            copy(iscsi + "/etc/iscsi/iscsid.conf", ISCSID_CONF)
        if not os.path.lexists(INITIATOR):
            write(INITIATOR, "InitiatorName=" + initiator_name(iscsi) + "\n", 0o644)
    write("/etc/ld.so.conf.d/iscsi.conf", ISCSI_ROOT + "/lib\n", 0o644)
    check(["ldconfig"])
    check([ISCSI_ROOT + "/bin/iscsiadm", "--version"])
    check([ISCSI_ROOT + "/bin/iscsid", "--version"])
    write("/etc/systemd/system/usr-local-sbin.mount", ISCSI_MOUNT, 0o644)
    write("/etc/systemd/system/iscsid.service", ISCSI_SERVICE, 0o644)
    write("/etc/systemd/system/k3s-agent.service.d/iscsi.conf", ISCSI_K3S_DROPIN, 0o644)
    write("/etc/atomic-update.conf.d/iscsi.conf", ISCSI_ATOMIC_UPDATE, 0o644)
    write(LONGHORN_UDISKS_RULES, LONGHORN_UDISKS_RULE, 0o644)
    check(["udevadm", "control", "--reload"])
    check(["systemctl", "daemon-reload"])
    check(["systemctl", "enable", "--now", "usr-local-sbin.mount"])
    if not read_only_bind(ISCSI_ROOT + "/bin", "/usr/local/sbin"):
        raise Failure("/usr/local/sbin is not a read-only bind mount of " + ISCSI_ROOT + "/bin")
    check(["systemctl", "enable", "--now", "iscsid.service"])
    check(["systemctl", "is-active", "--quiet", "iscsid.service"])
    print("Open-iSCSI installed from " + repo, flush=True)


def install_k3s_binary():
    with request(CHANNEL) as response:
        response.read()
        version = response.geturl().rpartition("/")[2]
    with tempfile.TemporaryDirectory(prefix=".download.", dir=K3S_ROOT) as directory:
        download(RELEASES + version + "/k3s", os.path.join(directory, "k3s"))
        download(RELEASES + version + "/" + CHECKSUMS, os.path.join(directory, CHECKSUMS))
        with open(os.path.join(directory, CHECKSUMS), encoding="utf-8", errors="surrogateescape") as stream:
            listed = [CHECKSUM.fullmatch(line) for line in stream.read().split("\n")]
        expected = next((match[1] for match in listed if match and match[2] == "k3s"), "")
        if not expected:
            raise Failure(CHECKSUMS + ": no checksum for k3s")
        verify(directory, "k3s", expected)
        copy(os.path.join(directory, "k3s"), K3S_ROOT + "/k3s", 0o755)
    return version


def k3s_config(hostname, node_ip, server_ip, labels, dedicated=""):
    node_labels = ["fraguinha.com/platform=steamos"]
    if dedicated:
        node_labels.append("fraguinha.com/dedicated=" + dedicated)
    node_labels += [key + "=" + value for key, value in sorted(labels.items())]
    label_lines = "".join(f'  - {json.dumps(label)}\n' for label in node_labels)
    taint_lines = (
        "node-taint:\n"
        f'  - {json.dumps("fraguinha.com/dedicated=" + dedicated + ":NoSchedule")}\n'
    ) if dedicated else ""
    return (
        f'server: "https://{server_ip}:6443"\n'
        f'token-file: "{K3S_ROOT}/token"\n'
        f'data-dir: "{K3S_ROOT}/data"\n'
        f'node-name: "{hostname}"\n'
        f'node-ip: "{node_ip}"\n'
        'flannel-iface: "tailscale0"\n'
        f'resolv-conf: "{K3S_ROOT}/resolv.conf"\n'
        "node-label:\n"
        f"{label_lines}"
        f"{taint_lines}"
        "kubelet-arg:\n"
        '  - "root-dir=/var/lib/kubelet"\n'
    )


def install_k3s(settings):
    node_ip = output([TAILSCALE, "ip", "-4"])
    server_ip = output([TAILSCALE, "ip", "-4", settings["server"]])
    for path in (K3S_ROOT, KUBELET_CONFIG_DIR, K3S_ROOT + "/kubelet", K3S_ROOT + "/pod-logs", NODE_DIR):
        os.makedirs(path, exist_ok=True)
    os.chmod(NODE_DIR, 0o700)
    version = install_k3s_binary()
    write(K3S_ROOT + "/token", settings["token"] + "\n", 0o600)
    write(K3S_ROOT + "/config.yaml", k3s_config(settings["hostname"], node_ip, server_ip, settings.get("labels", {}), settings.get("dedicated", "")), 0o644)
    write(K3S_ROOT + "/resolv.conf", settings["resolv_conf"], 0o644)
    write(KUBELET_CONFIG_DIR + "/10-node.conf", settings["kubelet_config"], 0o644)
    write(KUBELET_CONFIG_DIR + "/50-pod-logs.conf", POD_LOGS_CONFIG, 0o644)
    for path in K3S_DIRECTORIES:
        os.makedirs(path, exist_ok=True)
    if not os.path.exists(PASSWORD) and os.path.isfile(RANCHER_PASSWORD) and os.path.getsize(RANCHER_PASSWORD):
        copy(RANCHER_PASSWORD, PASSWORD, 0o600)
    write("/etc/sysctl.d/99-steamos-k3s-ip-forward.conf", SYSCTL, 0o644)
    write("/etc/profile.d/k3s.sh", K3S_PROFILE, 0o644)
    write("/etc/atomic-update.conf.d/k3s.conf", K3S_ATOMIC_UPDATE, 0o644)
    check(["firewall-cmd", "--permanent", "--zone=trusted", "--add-source=" + CLUSTER_CIDR])
    check(["firewall-cmd", "--zone=trusted", "--add-source=" + CLUSTER_CIDR])
    for unit, description, what, where in K3S_MOUNTS:
        write("/etc/systemd/system/" + unit, K3S_MOUNT.format(description=description, what=what, where=where), 0o644)
    write("/etc/systemd/system/k3s-agent.service", K3S_SERVICE, 0o644)
    check(["systemctl", "daemon-reload"])
    for unit in K3S_MOUNT_UNITS:
        check(["systemctl", "enable", "--now", unit])
    check(["systemctl", "enable", "k3s-agent.service"])
    check(["systemctl", "restart", "k3s-agent.service"])
    print(f"K3s agent {version} joined {settings['server']} as {settings['hostname']} ({node_ip})", flush=True)


def setup(settings):
    repo = require_steamos()
    install_tailscale(settings["hostname"])
    join_tailnet(settings["hostname"], settings["authkey"])
    check([TAILSCALE, "set", "--auto-update"])
    install_iscsi(repo)
    install_k3s(settings)


def terminate(signum, frame):
    raise SystemExit(128 + signum)


def main():
    for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, terminate)
    try:
        setup(SETTINGS)
    except Failure as error:
        print(error, file=sys.stderr)
        return error.code
    except (OSError, ValueError, EOFError, tarfile.TarError, http.client.HTTPException) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
