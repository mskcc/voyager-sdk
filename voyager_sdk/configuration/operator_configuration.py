import os
import json
from dataclasses import dataclass, field, fields, asdict
from exceptions.operator_exceptions import OperatorNotFoundException


class _ConfigSection(object):
    """
    Base for config.json sections. Known keys become attributes; unknown keys
    are kept in `extra` so they survive a load/dump round trip.
    """

    @classmethod
    def from_dict(cls, data):
        data = dict(data or {})
        known = {f.name for f in fields(cls) if f.name != "extra"}
        kwargs = {k: data.pop(k) for k in list(data) if k in known}
        return cls(**kwargs, extra=data)

    def to_dict(self):
        data = asdict(self)
        extra = data.pop("extra")
        data = {
            key: value for key, value in data.items() if value not in (None, [], {})
        }
        return {**extra, **data}

    def __getitem__(self, key):
        if key in self.to_dict():
            return self.to_dict()[key]
        raise KeyError(key)

    def __setitem__(self, key, value):
        if hasattr(self, key):
            setattr(self, key, value)
        else:
            self.extra[key] = value

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default


@dataclass
class PipelineConfig(_ConfigSection):
    pipeline_id: str = None
    pipeline_name: str = None
    pipeline_link: str = None
    pipeline_version: str = None
    pipeline_entrypoint: str = None
    pipeline_format: str = None
    nfcore_template: bool = False
    nfcore: bool = field(default=None, repr=False)
    extra: dict = field(default_factory=dict, repr=False)

    def __post_init__(self):
        if self.nfcore_template is None:
            self.nfcore_template = bool(self.nfcore)
        elif self.nfcore is None:
            self.nfcore = self.nfcore_template

    def to_dict(self):
        data = super().to_dict()
        data.pop("nfcore", None)
        if self.nfcore_template:
            data["nfcore_template"] = True
        else:
            data.pop("nfcore_template", None)
        return data


@dataclass
class OperatorConfig(_ConfigSection):
    operator_id: str = None
    operator_name: str = ""
    operator_version: str = ""
    class_name: str = None
    package_name: str = None
    args: list = field(default_factory=list)
    environment: dict = field(default_factory=dict)
    image_id: str = None
    image_tag: str = None
    extra: dict = field(default_factory=dict, repr=False)


class OperatorConfiguration(object):
    def __init__(self, config, inputs, outputs=None):
        self.config = config
        self.pipeline = PipelineConfig.from_dict(config.get("pipeline"))
        self.input_schema = inputs
        self.operator = OperatorConfig.from_dict(config.get("operator"))

    @staticmethod
    def config_path(directory=None):
        # Resolve the cwd at call time, not at import time
        config_dir = os.path.join(directory or os.getcwd(), ".voyager")
        config_file = os.path.join(config_dir, "config.json")
        return config_file

    @staticmethod
    def input_schema_path(directory=None):
        input_schema_dir = os.path.join(directory or os.getcwd(), ".voyager")
        input_schema_file = os.path.join(input_schema_dir, "inputs.json")
        return input_schema_file

    @staticmethod
    def output_schema_path(directory=os.getcwd()):
        return os.path.join(directory, ".voyager", "outputs.json")

    @classmethod
    def load(cls, config_path=None):
        configuration_path = config_path or OperatorConfiguration.config_path()
        inputs_path = os.path.join(os.path.dirname(configuration_path), "inputs.json")
        missing = [
            p for p in (configuration_path, inputs_path) if not os.path.exists(p)
        ]
        if missing:
            raise OperatorNotFoundException(
                f"Operator configuration file(s) not found: {', '.join(missing)}"
            )
        with open(configuration_path, "r") as f:
            config = json.load(f)
        with open(inputs_path, "r") as f:
            inputs = json.load(f)
        outputs = []
        outputs_path = OperatorConfiguration.output_schema_path()
        if os.path.exists(outputs_path):
            with open(outputs_path, "r") as f:
                outputs = json.load(f)
        instance = cls(config, inputs, outputs)
        instance.configuration_path = configuration_path
        return instance

    def dump(self, configuration_path=None):
        self.config["pipeline"] = self.pipeline.to_dict()
        self.config["operator"] = self.operator.to_dict()
        if not configuration_path:
            configuration_path = getattr(
                self, "configuration_path", OperatorConfiguration.config_path()
            )
        with open(configuration_path, "w") as f:
            json.dump(self.config, f, indent=4)
