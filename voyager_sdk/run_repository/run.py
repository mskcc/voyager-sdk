from fnmatch import fnmatch


class RunFile(object):
    """A File from a run's inputs or outputs, resolved to its path"""

    def __init__(
        self,
        id=None,
        path=None,
        basename=None,
        nameroot=None,
        nameext=None,
        size=None,
        checksum=None,
        secondary_files=None,
        contents=None,
    ):
        self.file_id = id
        self.path = path
        self.basename = basename
        self.nameroot = nameroot
        self.nameext = nameext
        self.size = size
        self.checksum = checksum
        self.secondary_files = secondary_files or []
        self.contents = contents

    @staticmethod
    def is_file(obj):
        return isinstance(obj, dict) and obj.get("class") == "File"

    @classmethod
    def from_json(cls, obj):
        return cls(
            id=obj.get("id"),
            path=obj.get("path"),
            basename=obj.get("basename"),
            nameroot=obj.get("nameroot"),
            nameext=obj.get("nameext"),
            size=obj.get("size"),
            checksum=obj.get("checksum"),
            secondary_files=[cls.from_json(f) for f in obj.get("secondaryFiles", [])],
            contents=obj.get("contents"),
        )

    def to_input(self):
        """Value to pass this file as an input to another pipeline run"""
        if self.file_id:
            value = {"class": "File", "location": f"bid://{self.file_id}"}
        elif self.contents is not None:
            value = {
                "class": "File",
                "basename": self.basename,
                "contents": self.contents,
            }
        else:
            value = {"class": "File", "location": f"juno://{self.path}"}
        if self.secondary_files:
            value["secondaryFiles"] = [f.to_input() for f in self.secondary_files]
        return value

    def to_json(self):
        value = {
            "class": "File",
            "id": self.file_id,
            "path": self.path,
            "basename": self.basename,
            "nameroot": self.nameroot,
            "nameext": self.nameext,
            "size": self.size,
            "checksum": self.checksum,
        }
        if self.contents is not None:
            value["contents"] = self.contents
        if self.secondary_files:
            value["secondaryFiles"] = [f.to_json() for f in self.secondary_files]
        return value

    def __repr__(self):
        return f"RunFile({self.path})"


def _parse_port_value(value):
    """Turn every File object in a port value into a RunFile, keeping the list/dict structure"""
    if RunFile.is_file(value):
        return RunFile.from_json(value)
    if isinstance(value, list):
        return [_parse_port_value(v) for v in value]
    if isinstance(value, dict):
        return {k: _parse_port_value(v) for k, v in value.items()}
    return value


def _serialize_port_value(value):
    if isinstance(value, RunFile):
        return value.to_json()
    if isinstance(value, list):
        return [_serialize_port_value(v) for v in value]
    if isinstance(value, dict):
        return {k: _serialize_port_value(v) for k, v in value.items()}
    return value


def _collect_files(value):
    if isinstance(value, RunFile):
        return [value]
    if isinstance(value, list):
        return [f for v in value for f in _collect_files(v)]
    if isinstance(value, dict):
        return [f for v in value.values() for f in _collect_files(v)]
    return []


class Run(object):
    """
    A Voyager run with inputs and outputs resolved to file paths.

    inputs/outputs map port name -> value, where every File is a RunFile. CWL runs have one port per
    pipeline output. Nextflow runs have a single "outputs" port listing every published file, so use
    output_files(pattern=...) to pick files from them.
    """

    def __init__(
        self,
        id,
        name=None,
        status=None,
        pipeline=None,
        tags=None,
        samples=None,
        inputs=None,
        outputs=None,
        output_metadata=None,
        output_directory=None,
        operator_run=None,
        job_group=None,
        created_date=None,
        finished_date=None,
        **kwargs,
    ):
        self.run_id = id
        self.name = name
        self.status = status
        self.pipeline = pipeline or {}
        self.tags = tags or {}
        self.samples = samples or []
        self.inputs = inputs or {}
        self.outputs = outputs or {}
        self.output_metadata = output_metadata or {}
        self.output_directory = output_directory
        self.operator_run = operator_run
        self.job_group = job_group
        self.created_date = created_date
        self.finished_date = finished_date

    @classmethod
    def from_json(cls, obj):
        obj = dict(obj)
        obj["inputs"] = {
            name: _parse_port_value(v) for name, v in (obj.get("inputs") or {}).items()
        }
        obj["outputs"] = {
            name: _parse_port_value(v) for name, v in (obj.get("outputs") or {}).items()
        }
        return cls(**obj)

    def to_json(self):
        return {
            "id": self.run_id,
            "name": self.name,
            "status": self.status,
            "pipeline": self.pipeline,
            "tags": self.tags,
            "samples": self.samples,
            "inputs": {
                name: _serialize_port_value(v) for name, v in self.inputs.items()
            },
            "outputs": {
                name: _serialize_port_value(v) for name, v in self.outputs.items()
            },
            "output_metadata": self.output_metadata,
            "output_directory": self.output_directory,
            "operator_run": self.operator_run,
            "job_group": self.job_group,
            "created_date": self.created_date,
            "finished_date": self.finished_date,
        }

    @property
    def pipeline_name(self):
        return self.pipeline.get("name")

    @property
    def pipeline_version(self):
        return self.pipeline.get("version")

    @property
    def pipeline_type(self):
        """CWL or NEXTFLOW"""
        return self.pipeline.get("pipeline_type")

    @property
    def is_completed(self):
        return self.status == "COMPLETED"

    @property
    def request_id(self):
        return self.tags.get("igoRequestId")

    def output(self, name, default=None):
        return self.outputs.get(name, default)

    def input(self, name, default=None):
        return self.inputs.get(name, default)

    def output_files(self, port=None, pattern=None):
        """
        Output files as a flat list (secondary files are on each file's secondary_files)
        :param port: only files from this output port
        :param pattern: glob matched against the file name, e.g. "*.maf"
        """
        values = [self.outputs.get(port)] if port else list(self.outputs.values())
        files = [f for v in values for f in _collect_files(v)]
        if pattern:
            files = [f for f in files if fnmatch(f.basename or "", pattern)]
        return files

    def input_files(self, port=None, pattern=None):
        values = [self.inputs.get(port)] if port else list(self.inputs.values())
        files = [f for v in values for f in _collect_files(v)]
        if pattern:
            files = [f for f in files if fnmatch(f.basename or "", pattern)]
        return files

    def __str__(self):
        return f"{self.run_id}: {self.name} {self.status}"
