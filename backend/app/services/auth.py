"""Amazon Cognito sign-in (email + password, email verification).

Cognito's SignUp / ConfirmSignUp / InitiateAuth / GetUser calls are public APIs, so no AWS credentials are used.
The browser keeps the Cognito access token; every API request that carries it is resolved to a workspace member
by the verified email. Demo accounts keep working through the persona switcher.
"""
import os
import threading
import time
from typing import Optional

import boto3
from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi import HTTPException

_cache: dict = {}
_lock = threading.Lock()
_client_obj = {"c": None}
TTL = 300


def enabled() -> bool:
    return bool(os.environ.get("AURELIS_COGNITO_CLIENT_ID"))


def _client():
    if _client_obj["c"] is None:
        region = os.environ.get("AURELIS_COGNITO_REGION") or os.environ.get("AURELIS_AWS_REGION") or os.environ.get("AWS_REGION", "ap-southeast-2")
        _client_obj["c"] = boto3.client("cognito-idp", region_name=region, config=Config(
            signature_version=UNSIGNED, connect_timeout=3, read_timeout=8, retries={"max_attempts": 2}))
    return _client_obj["c"]


def _fail(e: ClientError):
    code = e.response.get("Error", {}).get("Code", "")
    msg = {
        "UsernameExistsException": (409, "An account with this email already exists. Sign in instead."),
        "InvalidPasswordException": (422, "Password must be at least 8 characters with upper-case, lower-case and a number."),
        "InvalidParameterException": (422, "Check the email and password and try again."),
        "CodeMismatchException": (400, "That code is not correct."),
        "ExpiredCodeException": (400, "That code has expired. Request a new one."),
        "NotAuthorizedException": (401, "Incorrect email or password."),
        "UserNotFoundException": (401, "Incorrect email or password."),
        "UserNotConfirmedException": (403, "not_confirmed"),
        "TooManyRequestsException": (429, "Too many attempts. Wait a minute and try again."),
        "LimitExceededException": (429, "Too many attempts. Wait a minute and try again."),
        "CodeDeliveryFailureException": (502, "The verification email could not be sent."),
    }.get(code)
    raise HTTPException(*(msg or (502, "Sign-in service is unavailable right now.")))


def _call(fn, **kw):
    if not enabled():
        raise HTTPException(409, "Sign-in with Amazon Cognito is not connected on this deployment")
    try:
        return fn(**kw)
    except ClientError as e:
        _fail(e)
    except Exception:
        raise HTTPException(502, "Sign-in service is unavailable right now.")


def sign_up(email: str, password: str, name: str):
    c = _client()
    return _call(c.sign_up, ClientId=os.environ["AURELIS_COGNITO_CLIENT_ID"], Username=email, Password=password,
                 UserAttributes=[{"Name": "email", "Value": email}, {"Name": "name", "Value": name}])


def confirm(email: str, code: str):
    c = _client()
    return _call(c.confirm_sign_up, ClientId=os.environ["AURELIS_COGNITO_CLIENT_ID"], Username=email, ConfirmationCode=code)


def resend(email: str):
    c = _client()
    return _call(c.resend_confirmation_code, ClientId=os.environ["AURELIS_COGNITO_CLIENT_ID"], Username=email)


def login(email: str, password: str) -> dict:
    c = _client()
    r = _call(c.initiate_auth, ClientId=os.environ["AURELIS_COGNITO_CLIENT_ID"], AuthFlow="USER_PASSWORD_AUTH",
              AuthParameters={"USERNAME": email, "PASSWORD": password})
    a = r.get("AuthenticationResult") or {}
    if not a.get("AccessToken"):
        raise HTTPException(401, "Sign-in could not be completed.")
    return {"access_token": a["AccessToken"], "expires_in": a.get("ExpiresIn", 3600)}


def email_for_token(token: str) -> str:
    """Verified email for a Cognito access token (checked with Cognito; cached for a few minutes)."""
    now = time.time()
    with _lock:
        hit = _cache.get(token)
        if hit and hit[1] > now:
            return hit[0]
    try:
        r = _client().get_user(AccessToken=token)
    except ClientError:
        raise HTTPException(401, "Your session has expired. Sign in again.")
    except Exception:
        raise HTTPException(502, "Sign-in service is unavailable right now.")
    attrs = {a["Name"]: a["Value"] for a in r.get("UserAttributes", [])}
    email = (attrs.get("email") or "").lower()
    if not email or attrs.get("email_verified") == "false":
        raise HTTPException(401, "Email is not verified.")
    with _lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[token] = (email, now + TTL)
    return email
