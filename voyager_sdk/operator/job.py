from dataclasses import dataclass, field


@dataclass
class Job(object):
    """
    One pipeline run an Operator wants Voyager/Beagle to create.

    inputs: pipeline inputs (required)
    name: run name. If not set, Voyager/Beagle generates one
    tags: run tags
    output_metadata: metadata attached to the run outputs
    output_directory: where outputs are written. If not set, the default output directory is used
    app: pipeline id. If not set, the operator's registered pipeline is used
    """

    inputs: dict
    name: str = None
    tags: dict = field(default_factory=dict)
    output_metadata: dict = field(default_factory=dict)
    output_directory: str = None
    app: str = None

    def __post_init__(self):
        if not isinstance(self.inputs, dict):
            raise TypeError(
                f"Job inputs must be a dict, got {type(self.inputs).__name__}"
            )
        self.tags = self.tags or {}
        self.output_metadata = self.output_metadata or {}

    def to_dict(self):
        """Serializable job. Unset optional fields are omitted so the receiver applies its defaults."""
        job = {"inputs": self.inputs}
        if self.name:
            job["name"] = self.name
        if self.tags:
            job["tags"] = self.tags
        if self.output_metadata:
            job["output_metadata"] = self.output_metadata
        if self.output_directory:
            job["output_directory"] = self.output_directory
        if self.app:
            job["app"] = self.app
        return job

    @classmethod
    def from_dict(cls, data):
        return cls(
            inputs=data["inputs"],
            name=data.get("name"),
            tags=data.get("tags"),
            output_metadata=data.get("output_metadata"),
            output_directory=data.get("output_directory"),
            app=data.get("app"),
        )
