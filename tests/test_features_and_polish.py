"""Feature catalogue, AWS architecture map, and clean (label-free) presentation of seeded data."""
import pathlib
import re
from backend.app.features import STATUSES, FEATURES, AWS_SERVICES
from backend.app.core import ROLE_PERMS, VIEWS

ROOT = pathlib.Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"


def test_feature_catalogue_shape(as_):
    for role in ("founder", "cs", "hr"):
        r = as_(role, "GET", "/api/features")
        assert r.status_code == 200
    f = r.json()
    assert len(f["features"]) >= 15 and f["aws_enabled"] is False
    assert sum(f["counts"].values()) == len(f["features"])
    for x in f["features"]:
        assert x["status"] in STATUSES and x["points"] and x["name"] and x["icon"]
    keys = {a["key"] for a in f["aws"]}
    assert set(f["flow"]) <= keys


def test_feature_permissions_and_routes_exist():
    all_perms = {p for ps in ROLE_PERMS.values() for p in ps} | {f"view.{v}" for v in VIEWS}
    app_js = (FRONT / "app.js").read_text()
    for x in FEATURES:
        if x["perm"]:
            assert x["perm"] in all_perms, x["perm"]
        if x["route"]:
            assert f"PAGES.{x['route']} =" in app_js, x["route"]


def test_every_referenced_asset_exists():
    icons = (FRONT / "assets" / "icons.js").read_text()
    for x in FEATURES:
        assert f'"{x["icon"]}"' in icons, x["icon"]
    for a in AWS_SERVICES:
        assert (FRONT / "assets" / "aws" / f"{a['key']}.svg").exists(), a["key"]
    app_js = (FRONT / "app.js").read_text()
    for name in set(re.findall(r'\[\"([a-z-]+)\", \"[A-Z]', app_js.split("const HERO")[1].split("};")[0])):
        assert (FRONT / "assets" / "illustrations" / f"{name}.svg").exists(), name
    for name in set(re.findall(r'"[a-z]+", "[^"]+", "([a-z-]+)", (?:"view\.[a-z]+"|null)', app_js)):
        assert f'"{name}"' in icons, name


def test_downloaded_svgs_have_no_active_content():
    for svg in (FRONT / "assets").rglob("*.svg"):
        t = svg.read_text(errors="ignore").lower()
        assert "<script" not in t and "javascript:" not in t and not re.search(r"\son[a-z]+=", t), svg.name


def test_no_demo_labels_in_user_facing_output(as_):
    pat = re.compile(r"synthetic|\(demo\)|demo data", re.I)
    for url in ["/api/meta", "/api/dashboard", "/api/projects", "/api/ops", "/api/finance", "/api/investor",
                "/api/customers", "/api/opportunities", "/api/leaves", "/api/research", "/api/ai/overview"]:
        r = as_("founder", "GET", url)
        assert r.status_code == 200, url
        assert not pat.search(r.text), url
    for f in ("index.html", "app.js"):
        assert not pat.search((FRONT / f).read_text()), f


def test_quote_draft_is_clean_and_labelled_as_draft(as_):
    opp = as_("founder", "GET", "/api/opportunities").json()[0]
    r = as_("founder", "POST", f"/api/opportunities/{opp['id']}/draft-quote")
    assert r.status_code in (200, 201)
    body = r.text
    assert "SYNTHETIC" not in body and "not been sent" in body


def test_static_shell_and_assets_served(client):
    html = client.get("/").text
    assert "/static/assets/icons.js" in html and "Built on AWS" in html
    for p in ["/static/styles.css", "/static/assets/icons.js", "/static/assets/aws/eventbridge.svg",
              "/static/assets/illustrations/dashboard.svg", "/static/assets/fonts/inter-latin-600-normal.woff2"]:
        assert client.get(p).status_code == 200, p
