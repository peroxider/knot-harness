"""AWS Bedrock authentication — cordis plugin.

Optional dependency: ``boto3`` (fallback credential loading).

Registered as ``ctx.aws_auth``.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class AwsCredentials:
    access_key_id: str
    secret_access_key: str
    session_token: str = ""
    region: str = "us-east-1"


@dataclass
class AwsAuth:
    region: str = ""

    def load_credentials(self) -> AwsCredentials | None:
        access_key = os.environ.get("AWS_ACCESS_KEY_ID")
        secret_key = os.environ.get("AWS_SECRET_ACCESS_KEY")
        session_token = os.environ.get("AWS_SESSION_TOKEN", "")
        region = self.region or os.environ.get(
            "AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
        )
        if access_key and secret_key:
            return AwsCredentials(
                access_key_id=access_key,
                secret_access_key=secret_key,
                session_token=session_token,
                region=region,
            )
        try:
            import boto3
            session = boto3.Session()
            creds = session.get_credentials()
            if creds:
                frozen = creds.get_frozen_credentials()
                return AwsCredentials(
                    access_key_id=frozen.access_key,
                    secret_access_key=frozen.secret_key,
                    session_token=frozen.token or "",
                    region=session.region_name or region,
                )
        except Exception:
            pass
        return None

    def is_configured(self) -> bool:
        return self.load_credentials() is not None

    def get_bedrock_endpoint(self, region: str | None = None) -> str:
        r = region or self.region or "us-east-1"
        return f"https://bedrock-runtime.{r}.amazonaws.com"


class AwsAuthComponent:
    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        auth = AwsAuth(region=cfg.get("region", ""))
        dispose = ctx.parent.register("aws_auth", {
            "load_credentials": auth.load_credentials,
            "is_configured": auth.is_configured,
            "get_bedrock_endpoint": auth.get_bedrock_endpoint,
            "AwsCredentials": AwsCredentials,
        })
        return dispose


component = AwsAuthComponent()
