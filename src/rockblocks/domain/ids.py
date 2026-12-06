"""Object identifier types."""

from typing import NewType


SourceId = NewType("SourceId", str)

SurfaceId = NewType("SurfaceId", int)
TraceId = NewType("TraceId", int)
VertexId = NewType("VertexId", int)
EdgeId = NewType("EdgeId", int)
FaceId = NewType("FaceId", int)
FaceUseId = NewType("FaceUseId", int)
ShellId = NewType("ShellId", int)
BlockId = NewType("BlockId", int)

GeometryRef = NewType("GeometryRef", str)
