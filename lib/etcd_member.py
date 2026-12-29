import json
import re
import ssl
import urllib.request

TLS = "/var/lib/rancher/k3s/server/tls/etcd/"
ENDPOINT = "https://127.0.0.1:2382/v3/cluster/member/"


def call(context, action, body):
    request = urllib.request.Request(ENDPOINT + action, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, context=context, timeout=30) as response:
        return json.load(response)


def members(context, host):
    name = re.escape(host) + "-[0-9a-f]{8}"
    return [member["ID"] for member in call(context, "list", {})["members"] if re.fullmatch(name, member.get("name", ""))]


def remove(host):
    context = ssl.create_default_context(cafile=TLS + "server-ca.crt")
    context.load_cert_chain(TLS + "client.crt", TLS + "client.key")
    for member in members(context, host):
        call(context, "remove", {"ID": member})
    if members(context, host):
        raise SystemExit(1)


remove(HOST)
