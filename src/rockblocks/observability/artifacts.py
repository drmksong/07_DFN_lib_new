"""Artifact storage."""

import json
import os
from enum import Enum
from pathlib import Path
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
        candidate = Path(relative_path)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise ValueError("Artifact path must stay inside the run root")
        resolved = (self.root_directory / candidate).resolve()
        try:
            resolved.relative_to(self.root_directory)
        except ValueError as exc:
            raise ValueError("Artifact path escapes the run root") from exc
        resolved.parent.mkdir(parents=True, exist_ok=True)
        return resolved

    @staticmethod
    def _json_value(value):
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, Path):
            return value.as_posix()
        if isinstance(value, np.ndarray):
            raise TypeError("NumPy arrays require write_arrays() and array_ref")
        if isinstance(value, Mapping):
            return {
                str(key): FileArtifactStore._json_value(item)
                for key, item in value.items()
            }
        if isinstance(value, (tuple, list)):
            return [FileArtifactStore._json_value(item) for item in value]
        if isinstance(value, float) and not np.isfinite(value):
            raise ValueError("NaN and infinity are not valid JSON artifacts")
        return value

    @staticmethod
    def _atomic_write(destination: Path, data: bytes) -> None:
        temporary = destination.with_name(f".{destination.name}.tmp")
        with temporary.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)

    def write_json(
        self,
        relative_path: str,
        payload: Mapping[str, object],
    ) -> str:
        destination = self._resolve(relative_path)
        encoded = {
            "artifact_schema_version": "p0.v1",
            **{
                str(key): self._json_value(value)
                for key, value in payload.items()
            },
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
        temporary = destination.with_name(f".{destination.name}.tmp")
        with temporary.open("wb") as stream:
            np.savez(stream, **validated)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
        return destination.relative_to(self.root_directory).as_posix()

    def write_text(
        self,
        relative_path: str,
        text: str,
    ) -> str:
        destination = self._resolve(relative_path)
        self._atomic_write(destination, text.encode("utf-8"))
        return destination.relative_to(self.root_directory).as_posix()
