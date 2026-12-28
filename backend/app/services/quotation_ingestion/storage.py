"""Storage abstraction for quotation uploads & staging metadata (local, Supabase, S3)."""

from __future__ import annotations

from pathlib import Path
import tempfile
from typing import Any, Protocol

import httpx

from app.core.config import Settings, get_settings
from app.services.quotation_ingestion.security import safe_resolve_within_dir


def _validate_safe_key_component(name: str) -> str:
    """Reject path traversal or nested directory components in object keys."""
    if not name or "/" in name or "\\" in name or ".." in name:
        raise ValueError("Invalid storage object name.")
    return name


class DocumentStorageBackend(Protocol):
    """Protocol for quotation document binary & staging JSON storage."""

    def save_upload(self, stored_filename: str, data: bytes) -> str: ...

    def read_upload(self, stored_filename: str) -> bytes: ...

    def upload_exists(self, stored_filename: str) -> bool: ...

    def materialize_local_path(self, stored_filename: str) -> Path: ...

    def save_staging_json(self, document_id: str, payload: str) -> None: ...

    def load_staging_json(self, document_id: str) -> str | None: ...

    def delete_upload(self, stored_filename: str) -> bool: ...

    def delete_staging_json(self, document_id: str) -> bool: ...

    def generate_presigned_download_url(
        self, stored_filename: str, expires_in: int = 300
    ) -> str | None: ...


class LocalDocumentStorage:
    """Filesystem-backed storage confined to configured upload & staging directories."""

    def __init__(self, upload_dir: str | Path, staging_dir: str | Path) -> None:
        self.upload_dir = Path(upload_dir)
        self.staging_dir = Path(staging_dir)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.staging_dir.mkdir(parents=True, exist_ok=True)

    def save_upload(self, stored_filename: str, data: bytes) -> str:
        safe_name = _validate_safe_key_component(stored_filename)
        target = safe_resolve_within_dir(self.upload_dir, safe_name)
        target.write_bytes(data)
        return str(target)

    def read_upload(self, stored_filename: str) -> bytes:
        safe_name = _validate_safe_key_component(stored_filename)
        target = safe_resolve_within_dir(self.upload_dir, safe_name)
        return target.read_bytes()

    def upload_exists(self, stored_filename: str) -> bool:
        safe_name = _validate_safe_key_component(stored_filename)
        target = safe_resolve_within_dir(self.upload_dir, safe_name)
        return target.exists()

    def materialize_local_path(self, stored_filename: str) -> Path:
        safe_name = _validate_safe_key_component(stored_filename)
        return safe_resolve_within_dir(self.upload_dir, safe_name)

    def save_staging_json(self, document_id: str, payload: str) -> None:
        safe_id = _validate_safe_key_component(document_id)
        target = safe_resolve_within_dir(self.staging_dir, f"{safe_id}.json")
        target.write_text(payload, encoding="utf-8")

    def load_staging_json(self, document_id: str) -> str | None:
        safe_id = _validate_safe_key_component(document_id)
        target = safe_resolve_within_dir(self.staging_dir, f"{safe_id}.json")
        if not target.exists():
            return None
        return target.read_text(encoding="utf-8")

    def delete_upload(self, stored_filename: str) -> bool:
        safe_name = _validate_safe_key_component(stored_filename)
        target = safe_resolve_within_dir(self.upload_dir, safe_name)
        if not target.exists():
            return False
        target.unlink()
        return True

    def delete_staging_json(self, document_id: str) -> bool:
        safe_id = _validate_safe_key_component(document_id)
        target = safe_resolve_within_dir(self.staging_dir, f"{safe_id}.json")
        if not target.exists():
            return False
        target.unlink()
        return True

    def generate_presigned_download_url(
        self, stored_filename: str, expires_in: int = 300
    ) -> str | None:
        return None


class SupabaseDocumentStorage:
    """Supabase native Storage REST API adapter using backend secret/service-role key."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        bucket: str = "buildwise-ai-quotations",
        prefix: str = "quotations",
        timeout: float = 30.0,
        http_client: Any | None = None,
    ) -> None:
        self.supabase_url = supabase_url.rstrip("/")
        self._api_key = service_role_key.strip()
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self.timeout = timeout
        self._http_client = http_client

    def _headers(self, content_type: str | None = None, *, upsert: bool = False) -> dict[str, str]:
        headers: dict[str, str] = {"apikey": self._api_key}
        # New opaque sb_secret_ keys must NOT be sent as Authorization: Bearer;
        # only legacy JWT service_role keys use Bearer auth.
        if not self._api_key.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {self._api_key}"
        if content_type:
            headers["Content-Type"] = content_type
        if upsert:
            headers["x-upsert"] = "true"
        return headers

    def _object_url(self, key: str) -> str:
        return f"{self.supabase_url}/storage/v1/object/{self.bucket}/{key}"

    def _upload_key(self, stored_filename: str) -> str:
        safe_name = _validate_safe_key_component(stored_filename)
        return f"{self.prefix}/uploads/{safe_name}" if self.prefix else f"uploads/{safe_name}"

    def _staging_key(self, document_id: str) -> str:
        safe_id = _validate_safe_key_component(document_id)
        return f"{self.prefix}/staging/{safe_id}.json" if self.prefix else f"staging/{safe_id}.json"

    def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        if self._http_client is not None:
            return self._http_client.request(method, url, **kwargs)
        return httpx.request(method, url, timeout=self.timeout, **kwargs)

    def save_upload(self, stored_filename: str, data: bytes) -> str:
        key = self._upload_key(stored_filename)
        ext = Path(stored_filename).suffix.lower()
        content_type = (
            "application/pdf"
            if ext == ".pdf"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        resp = self._request(
            "POST",
            self._object_url(key),
            headers=self._headers(content_type=content_type, upsert=True),
            content=data,
        )
        resp.raise_for_status()
        return f"supabase://{self.bucket}/{key}"

    def read_upload(self, stored_filename: str) -> bytes:
        key = self._upload_key(stored_filename)
        resp = self._request("GET", self._object_url(key), headers=self._headers())
        resp.raise_for_status()
        return resp.content

    def upload_exists(self, stored_filename: str) -> bool:
        key = self._upload_key(stored_filename)
        try:
            resp = self._request("HEAD", self._object_url(key), headers=self._headers())
            return resp.status_code == 200
        except Exception:
            return False

    def materialize_local_path(self, stored_filename: str) -> Path:
        data = self.read_upload(stored_filename)
        suffix = Path(_validate_safe_key_component(stored_filename)).suffix
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        tmp.write(data)
        tmp.flush()
        tmp.close()
        return Path(tmp.name)

    def save_staging_json(self, document_id: str, payload: str) -> None:
        key = self._staging_key(document_id)
        resp = self._request(
            "POST",
            self._object_url(key),
            headers=self._headers(content_type="application/json", upsert=True),
            content=payload.encode("utf-8"),
        )
        resp.raise_for_status()

    def load_staging_json(self, document_id: str) -> str | None:
        key = self._staging_key(document_id)
        try:
            resp = self._request("GET", self._object_url(key), headers=self._headers())
            if resp.status_code in {400, 404}:
                return None
            resp.raise_for_status()
            return resp.content.decode("utf-8")
        except Exception:
            return None

    def delete_upload(self, stored_filename: str) -> bool:
        key = self._upload_key(stored_filename)
        resp = self._request("DELETE", self._object_url(key), headers=self._headers())
        if resp.status_code == 404:
            return False
        resp.raise_for_status()
        return True

    def delete_staging_json(self, document_id: str) -> bool:
        key = self._staging_key(document_id)
        resp = self._request("DELETE", self._object_url(key), headers=self._headers())
        if resp.status_code == 404:
            return False
        resp.raise_for_status()
        return True

    def generate_presigned_download_url(
        self, stored_filename: str, expires_in: int = 300
    ) -> str | None:
        key = self._upload_key(stored_filename)
        sign_url = f"{self.supabase_url}/storage/v1/object/sign/{self.bucket}/{key}"
        resp = self._request(
            "POST",
            sign_url,
            headers=self._headers(content_type="application/json"),
            json={"expiresIn": expires_in},
        )
        resp.raise_for_status()
        signed_path = resp.json().get("signedURL", "")
        if not signed_path:
            return None
        if signed_path.startswith("http"):
            return signed_path
        return f"{self.supabase_url}/storage/v1{signed_path}"


class S3DocumentStorage:
    """S3-compatible object storage adapter (optional AWS S3)."""

    def __init__(
        self,
        bucket: str,
        region: str = "ap-south-1",
        prefix: str = "quotations",
        endpoint_url: str | None = None,
        server_side_encryption: str | None = "AES256",
        client: Any | None = None,
    ) -> None:
        self.bucket = bucket
        self.region = region
        self.prefix = prefix.strip("/")
        self.endpoint_url = endpoint_url
        self._server_side_encryption = server_side_encryption
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            import boto3  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "boto3 is required when STORAGE_PROVIDER is 's3'."
            ) from exc
        self._client = boto3.client(
            "s3",
            region_name=self.region,
            endpoint_url=self.endpoint_url,
        )
        return self._client

    def _upload_key(self, stored_filename: str) -> str:
        safe_name = _validate_safe_key_component(stored_filename)
        return f"{self.prefix}/uploads/{safe_name}" if self.prefix else f"uploads/{safe_name}"

    def _staging_key(self, document_id: str) -> str:
        safe_id = _validate_safe_key_component(document_id)
        return f"{self.prefix}/staging/{safe_id}.json" if self.prefix else f"staging/{safe_id}.json"

    def save_upload(self, stored_filename: str, data: bytes) -> str:
        key = self._upload_key(stored_filename)
        put_kwargs: dict[str, Any] = {"Bucket": self.bucket, "Key": key, "Body": data}
        if self._server_side_encryption:
            put_kwargs["ServerSideEncryption"] = self._server_side_encryption
        self._get_client().put_object(**put_kwargs)
        return f"s3://{self.bucket}/{key}"

    def read_upload(self, stored_filename: str) -> bytes:
        key = self._upload_key(stored_filename)
        response = self._get_client().get_object(Bucket=self.bucket, Key=key)
        return response["Body"].read()

    def upload_exists(self, stored_filename: str) -> bool:
        key = self._upload_key(stored_filename)
        try:
            self._get_client().head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False

    def materialize_local_path(self, stored_filename: str) -> Path:
        data = self.read_upload(stored_filename)
        suffix = Path(_validate_safe_key_component(stored_filename)).suffix
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        tmp.write(data)
        tmp.flush()
        tmp.close()
        return Path(tmp.name)

    def save_staging_json(self, document_id: str, payload: str) -> None:
        key = self._staging_key(document_id)
        put_kwargs: dict[str, Any] = {
            "Bucket": self.bucket,
            "Key": key,
            "Body": payload.encode("utf-8"),
            "ContentType": "application/json",
        }
        if self._server_side_encryption:
            put_kwargs["ServerSideEncryption"] = self._server_side_encryption
        self._get_client().put_object(**put_kwargs)

    def load_staging_json(self, document_id: str) -> str | None:
        key = self._staging_key(document_id)
        try:
            response = self._get_client().get_object(Bucket=self.bucket, Key=key)
            return response["Body"].read().decode("utf-8")
        except Exception:
            return None

    def delete_upload(self, stored_filename: str) -> bool:
        key = self._upload_key(stored_filename)
        self._get_client().delete_object(Bucket=self.bucket, Key=key)
        return True

    def delete_staging_json(self, document_id: str) -> bool:
        key = self._staging_key(document_id)
        self._get_client().delete_object(Bucket=self.bucket, Key=key)
        return True

    def generate_presigned_download_url(
        self, stored_filename: str, expires_in: int = 300
    ) -> str | None:
        key = self._upload_key(stored_filename)
        return self._get_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_in,
        )


def get_document_storage(settings: Settings | None = None) -> DocumentStorageBackend:
    """Return configured DocumentStorageBackend ('local', 'supabase', or 's3')."""
    cfg = settings or get_settings()
    backend = cfg.storage_backend.strip().lower()
    if backend == "supabase":
        supa_key = cfg.supabase_secret_key or cfg.supabase_service_role_key
        if not cfg.supabase_url or not supa_key:
            raise ValueError(
                "SUPABASE_URL and SUPABASE_SECRET_KEY (or SUPABASE_SERVICE_ROLE_KEY) must be configured when STORAGE_PROVIDER=supabase."
            )
        return SupabaseDocumentStorage(
            supabase_url=cfg.supabase_url,
            service_role_key=supa_key,
            bucket=cfg.supabase_storage_bucket,
            prefix=cfg.s3_prefix,
        )
    if backend == "s3":
        if not cfg.s3_bucket:
            raise ValueError("S3_BUCKET must be configured when STORAGE_PROVIDER=s3.")
        return S3DocumentStorage(
            bucket=cfg.s3_bucket,
            region=cfg.s3_region,
            prefix=cfg.s3_prefix,
            endpoint_url=cfg.s3_endpoint_url,
        )
    if backend != "local":
        raise ValueError(f"Unsupported STORAGE_PROVIDER: '{cfg.storage_backend}'.")
    return LocalDocumentStorage(
        upload_dir=cfg.quotation_upload_dir,
        staging_dir=cfg.quotation_staging_dir,
    )
