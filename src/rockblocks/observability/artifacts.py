"""Artifact storage."""

from enum import Enum
import json
import os
from pathlib import Path
import tempfile
from typing import Mapping, Protocol

import numpy as np


class ArtifactStore(Protocol):
    def write_json(
        self,
        relative_path: str,
        payload: Mapping[str, object],
    ) -> str:
        ...

    def write_arrays(
        self,
        relative_path: str,
        arrays: Mapping[str, np.ndarray],
    ) -> str:
        ...

    def write_text(
        self,
        relative_path: str,
        text: str,
    ) -> str:
        ...


class FileArtifactStore:
    def __init__(self, root_directory: Path) -> None:
        self.root_directory = root_directory.resolve()
        self.root_directory.mkdir(parents=True, exist_ok=False)

    def _resolve(self, relative_path: str) -> Path:
        if not relative_path or not relative_path.strip():
            raise ValueError("Artifact path must be a non-empty relative path")
        candidate = Path(relative_path)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise ValueError("Artifact path must stay inside the run root")
        resolved = (self.root_directory / candidate).resolve()
        try:
            resolved.relative_to(self.root_directory)
        except ValueError as exc:
            raise ValueError("Artifact path escapes the run root") from exc
        if resolved == self.root_directory:
            raise ValueError("Artifact path must target a file inside the run root")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        return resolved

    def _json_value(self, value: object) -> object:
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, Path):
            if value.is_absolute():
                resolved = value.resolve()
            else:
                if ".." in value.parts:
                    raise ValueError("Artifact Path reference must not contain '..'")
                resolved = (self.root_directory / value).resolve()
            try:
                return resolved.relative_to(self.root_directory).as_posix()
            except ValueError as exc:
                raise ValueError(
                    "Artifact Path reference must stay inside the run root"
                ) from exc
        if isinstance(value, np.ndarray):
            raise TypeError("NumPy arrays require write_arrays() and array_ref")
        if isinstance(value, np.bool_):
            return bool(value)
        if isinstance(value, np.integer):
            return int(value)
        if isinstance(value, np.floating):
            scalar = float(value)
            if not np.isfinite(scalar):
                raise ValueError("NaN and infinity are not valid JSON artifacts")
            return scalar
        if isinstance(value, float):
            if not np.isfinite(value):
                raise ValueError("NaN and infinity are not valid JSON artifacts")
            return value
        if isinstance(value, Mapping):
            return {
                str(key): self._json_value(item)
                for key, item in value.items()
            }
        if isinstance(value, (tuple, list)):
            return [self._json_value(item) for item in value]
        return value

    @staticmethod
    def _atomic_write(destination: Path, data: bytes) -> None:
        with tempfile.NamedTemporaryFile(
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise
        try:
            os.replace(temporary, destination)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise

    def write_json(
        self,
        relative_path: str,
        payload: Mapping[str, object],
    ) -> str:
        destination = self._resolve(relative_path)
        if (
            "artifact_schema_version" in payload
            and payload["artifact_schema_version"] != "p0.v1"
        ):
            raise ValueError("artifact_schema_version cannot be overridden")
        encoded: dict[str, object] = {
            str(key): self._json_value(value)
            for key, value in payload.items()
            if str(key) != "artifact_schema_version"
        }
        encoded = {
            "artifact_schema_version": "p0.v1",
            **encoded,
        }
        data = json.dumps(
            encoded,
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        ).encode("utf-8")
        self._atomic_write(destination, data)
        return destination.relative_to(self.root_directory).as_posix()

    def write_arrays(
        self,
        relative_path: str,
        arrays: Mapping[str, np.ndarray],
    ) -> str:
        if not relative_path.endswith(".npz"):
            raise ValueError("Array artifacts must use the .npz extension")
        destination = self._resolve(relative_path)
        validated: dict[str, np.ndarray] = {}
        for key, array in arrays.items():
            candidate = np.asarray(array)
            if candidate.dtype.kind not in {"i", "u", "f"}:
                raise TypeError("Artifact arrays must use numeric integer or float dtypes")
            if candidate.dtype.hasobject:
                raise TypeError("Object arrays and pickle storage are forbidden")
            validated[str(key)] = candidate
        with tempfile.NamedTemporaryFile(
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            try:
                np.savez(stream, **validated)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise
        try:
            os.replace(temporary, destination)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        return destination.relative_to(self.root_directory).as_posix()

    def write_text(
        self,
        relative_path: str,
        text: str,
    ) -> str:
        destination = self._resolve(relative_path)
        self._atomic_write(destination, text.encode("utf-8"))
        return destination.relative_to(self.root_directory).as_posix()
