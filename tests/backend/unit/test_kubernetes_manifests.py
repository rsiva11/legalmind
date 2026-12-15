"""Static guardrails for the opt-in Kubernetes staging reference."""
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
KUBE = ROOT / "deployment" / "kubernetes"


def documents(name):
    return list(yaml.safe_load_all((KUBE / name).read_text(encoding="utf-8")))


def deployment(name):
    return next(item for item in documents(name) if item["kind"] == "Deployment")


def test_backend_single_worker_and_exclusive_storage():
    backend = deployment("backend.yaml")["spec"]
    assert backend["replicas"] == 1
    assert backend["strategy"]["type"] == "Recreate"
    assert all(item["spec"]["accessModes"] == ["ReadWriteOncePod"]
               for item in documents("storage.yaml"))
    pod = backend["template"]["spec"]
    container = pod["containers"][0]
    assert pod["terminationGracePeriodSeconds"] >= 120
    assert container["readinessProbe"]["httpGet"]["path"] == "/health"
    assert "tcpSocket" in container["livenessProbe"]
    assert any(v["mountPath"] == "/opt/legalmind/data" and v["readOnly"]
               for v in container["volumeMounts"])


def test_application_pods_are_restricted_and_services_internal():
    for name in ("backend.yaml", "frontend.yaml"):
        resources = documents(name)
        service = next(r for r in resources if r["kind"] == "Service")
        assert service["spec"]["type"] == "ClusterIP"
        pod = deployment(name)["spec"]["template"]["spec"]
        assert pod["automountServiceAccountToken"] is False
        assert pod["securityContext"]["runAsNonRoot"] is True
        for container in pod["containers"]:
            security = container["securityContext"]
            assert security["readOnlyRootFilesystem"] is True
            assert security["allowPrivilegeEscalation"] is False
            assert security["capabilities"]["drop"] == ["ALL"]


def test_staging_external_database_and_explicit_secret_refs():
    config = documents("configmap.yaml")[0]["data"]
    assert config["APP_ENV"] == "testing"
    assert config["ENABLE_DEV_ENDPOINTS"] == "false"
    assert config["DEV_USER_API_KEY"] == config["DEV_REVIEWER_API_KEY"] == ""
    assert all(r["kind"] == "ConfigMap" for r in documents("mongodb.yaml"))
    env = deployment("backend.yaml")["spec"]["template"]["spec"]["containers"][0]["env"]
    assert {e["name"] for e in env} == {"MONGODB_URI", "GROQ_API_KEY", "JWT_SECRET_KEY"}
    for e in env:
        assert e["valueFrom"]["secretKeyRef"]["name"] == "legalmind-runtime"
        assert e["valueFrom"]["secretKeyRef"]["key"] == e["name"]


def test_loader_is_excluded_from_base():
    base = documents("kustomization.yaml")[0]
    assert "data-loader.yaml" not in base["resources"]
    assert base["namespace"] == "legalmind-staging"
    for resource in base["resources"]:
        assert all(item and "apiVersion" in item for item in documents(resource))


def test_backend_network_policy_and_frontend_upstream():
    policy = documents("network-policy.yaml")[0]["spec"]
    assert policy["podSelector"]["matchLabels"]["app.kubernetes.io/component"] == "backend"
    assert policy["policyTypes"] == ["Ingress"]
    assert policy["ingress"][0]["ports"] == [{"protocol": "TCP", "port": 8000}]
    frontend = deployment("frontend.yaml")["spec"]["template"]["spec"]["containers"][0]
    assert "proxy_pass http://backend:8000;" in frontend["args"][0]
    assert frontend["readinessProbe"]["httpGet"]["path"] == "/health"
    assert frontend["livenessProbe"]["httpGet"]["path"] == "/"
