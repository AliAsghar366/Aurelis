"""AWS access for AURELIS.

On Vercel: each request carries a short-lived OIDC token (header ``x-vercel-oidc-token``). It is exchanged
with AWS STS (AssumeRoleWithWebIdentity) for temporary credentials of the role in ``AURELIS_AWS_ROLE_ARN``.
No AWS keys or database passwords are stored on Vercel.
Elsewhere (ECS, local): boto3's default credential chain (task role, CloudShell, profile).
"""
import contextvars
import json
import os
import threading
import time

import boto3
from botocore.config import Config

REGION = os.environ.get("AURELIS_AWS_REGION") or os.environ.get("AWS_REGION", "ap-southeast-2")
_token: contextvars.ContextVar = contextvars.ContextVar("vercel_oidc_token", default=None)
_last_token = {"value": None}          # most recent token seen (valid ~1h); used by lazy DB connects
_lock = threading.Lock()
_session = {"s": None, "exp": 0.0}
_secrets: dict = {}

FAST = Config(connect_timeout=3, read_timeout=8, retries={"max_attempts": 2})
SLOW = Config(connect_timeout=5, read_timeout=30, retries={"max_attempts": 2})


def set_request_token(token):
    if token:
        _token.set(token)
        _last_token["value"] = token


def using_vercel_role() -> bool:
    return bool(os.environ.get("AURELIS_AWS_ROLE_ARN"))


def session() -> boto3.Session:
    if not using_vercel_role():
        return boto3.Session(region_name=REGION)
    with _lock:
        if _session["s"] is not None and time.time() < _session["exp"] - 300:
            return _session["s"]
        token = _token.get() or _last_token["value"] or os.environ.get("VERCEL_OIDC_TOKEN")
        if not token:
            raise RuntimeError("No Vercel OIDC token available yet")
        sts = boto3.client("sts", region_name=REGION, config=FAST)
        cred = sts.assume_role_with_web_identity(RoleArn=os.environ["AURELIS_AWS_ROLE_ARN"],
                                                 RoleSessionName="aurelis-vercel", WebIdentityToken=token,
                                                 DurationSeconds=3600)["Credentials"]
        _session["s"] = boto3.Session(aws_access_key_id=cred["AccessKeyId"], aws_secret_access_key=cred["SecretAccessKey"],
                                      aws_session_token=cred["SessionToken"], region_name=REGION)
        _session["exp"] = cred["Expiration"].timestamp()
        return _session["s"]


def client(name: str, slow: bool = False):
    return session().client(name, region_name=REGION, config=SLOW if slow else FAST)


def secret(arn: str) -> str:
    """Secrets Manager value, cached for the life of the instance."""
    if arn not in _secrets:
        _secrets[arn] = client("secretsmanager").get_secret_value(SecretId=arn)["SecretString"]
    return _secrets[arn]


def secret_json(arn: str) -> dict:
    return json.loads(secret(arn))
