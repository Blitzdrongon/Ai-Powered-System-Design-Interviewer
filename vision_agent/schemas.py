# from enum import Enum
# from typing import List, Optional
# from pydantic import BaseModel, Field, model_validator


# class ComponentType(str, Enum):
#     CLIENT = "client"
#     LOAD_BALANCER = "load_balancer"
#     API_GATEWAY = "api_gateway"
#     WEB_SERVER = "web_server"
#     APPLICATION_SERVICE = "application_service"
#     DATABASE_SQL = "database_sql"
#     DATABASE_NOSQL = "database_nosql"
#     CACHE = "cache"
#     MESSAGE_QUEUE = "message_queue"
#     CDN = "cdn"
#     STORAGE_BLOB = "storage_blob"
#     SEARCH_ENGINE = "search_engine"
#     BACKGROUND_WORKER = "background_worker"
#     UNKNOWN = "unknown"


# class Component(BaseModel):
#     id: str = Field(..., description="Unique component id, e.g. comp_1, cache_redis")
#     name: str = Field(..., description="Label as shown in the diagram, e.g. Redis Cache")
#     type: ComponentType = Field(default=ComponentType.UNKNOWN)
#     description: Optional[str] = Field(None, description="Inferred role or technology")


# class Connection(BaseModel):
#     id: Optional[str] = None
#     source_id: str
#     target_id: str
#     protocol: Optional[str] = Field(None, description="e.g. HTTPS, gRPC, Kafka, SQL")
#     description: Optional[str] = Field(None, description="e.g. writes event, reads user profile")
#     bidirectional: bool = False


# class ComponentMap(BaseModel):
#     components: List[Component] = Field(default_factory=list)
#     connections: List[Connection] = Field(default_factory=list)

#     @model_validator(mode="after")
#     def check_references(self):
#         ids = [c.id for c in self.components]
#         if len(ids) != len(set(ids)):
#             raise ValueError("Duplicate component ids")
#         known = set(ids)
#         for conn in self.connections:
#             if conn.source_id not in known or conn.target_id not in known:
#                 raise ValueError(
#                     f"Connection references unknown component: {conn.source_id} -> {conn.target_id}"
#                 )
#         return self


# class DiagramAnalysis(BaseModel):
#     is_valid_diagram: bool = Field(True, description="False if the image is not a system design diagram")
#     invalid_reason: Optional[str] = None
#     summary: str = Field(..., description="Concise technical summary of the architecture shown")
#     detected_architecture_pattern: Optional[str] = Field(
#         None, description="e.g. Microservices with Cache-Aside and Event-Driven Queue"
#     )
#     component_map: ComponentMap = Field(default_factory=ComponentMap)
#     is_hand_drawn: bool = False
#     unclear_elements: List[str] = Field(
#         default_factory=list, description="Illegible text or ambiguous boxes/arrows"
#     )


from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, model_validator


class ComponentType(str, Enum):
    CLIENT = "client"
    LOAD_BALANCER = "load_balancer"
    API_GATEWAY = "api_gateway"
    WEB_SERVER = "web_server"
    APPLICATION_SERVICE = "application_service"
    DATABASE_SQL = "database_sql"
    DATABASE_NOSQL = "database_nosql"
    CACHE = "cache"
    MESSAGE_QUEUE = "message_queue"
    CDN = "cdn"
    STORAGE_BLOB = "storage_blob"
    SEARCH_ENGINE = "search_engine"
    BACKGROUND_WORKER = "background_worker"
    UNKNOWN = "unknown"


class Component(BaseModel):
    id: str = Field(
        ...,
        description="Unique component id, e.g. comp_1, cache_redis",
    )

    name: str = Field(
        ...,
        description="Label exactly as shown in the diagram",
    )

    type: ComponentType = Field(
        ...,
        description="Closest matching component type",
    )

    description: Optional[str] = Field(
        None,
        description="Inferred role or technology",
    )


class Connection(BaseModel):
    source_id: str = Field(
        ...,
        description="ID of the source component",
    )

    target_id: str = Field(
        ...,
        description="ID of the target component",
    )

    protocol: Optional[str] = Field(
        None,
        description="Protocol if explicitly labeled, e.g. HTTPS, gRPC, Kafka, SQL",
    )

    description: Optional[str] = Field(
        None,
        description="Data flow semantics, e.g. sync, async, read, write, event",
    )

    bidirectional: bool = Field(
        False,
        description="True only when the diagram explicitly shows bidirectional flow",
    )


class ComponentMap(BaseModel):
    components: List[Component] = Field(
        default_factory=list,
    )

    connections: List[Connection] = Field(
        default_factory=list,
    )

    @model_validator(mode="after")
    def check_references(self):
        ids = [component.id for component in self.components]

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate component ids")

        known_ids = set(ids)

        for connection in self.connections:
            if (
                connection.source_id not in known_ids
                or connection.target_id not in known_ids
            ):
                raise ValueError(
                    "Connection references unknown component: "
                    f"{connection.source_id} -> {connection.target_id}"
                )

        return self


class DiagramAnalysis(BaseModel):
    is_valid_diagram: bool = Field(
        ...,
        description="False if the image is not a system design diagram",
    )

    invalid_reason: Optional[str] = Field(
        None,
        description="Reason the image is not a valid system design diagram",
    )

    summary: str = Field(
        ...,
        description="Concise technical summary of the architecture",
    )

    detected_architecture_pattern: Optional[str] = Field(
        None,
        description="Primary recognized architecture pattern",
    )

    component_map: ComponentMap = Field(
        default_factory=ComponentMap,
    )

    is_hand_drawn: bool = Field(
        False,
        description="Whether the diagram appears hand-drawn",
    )

    unclear_elements: List[str] = Field(
        default_factory=list,
        description="Illegible labels or ambiguous boxes/arrows",
    )