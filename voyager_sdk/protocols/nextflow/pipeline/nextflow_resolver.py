import os
import json
from pathlib import Path
from voyager_sdk.protocols.pipeline_resolver import PipelineResolver
from exceptions.operator_exceptions import PipelineSchemaNotFoundException


class NextflowResolver(PipelineResolver):
    def __init__(self, github, entrypoint, version=None):
        super().__init__(github, entrypoint, version)

    def resolve(self):
        location = self._git_clone()
        schema_path = os.path.join(location, "nextflow_schema.json")
        template_path = os.path.join(location, "inputs.template.json")
        if os.path.exists(schema_path):
            # nf-core style pipeline: derive inputs from nextflow_schema.json
            with open(schema_path, "r") as f:
                nextflow_schema = json.load(f)
            inputs = self.schemas2template(nextflow_schema, location)
            pipeline = {"inputs": inputs, "Th": True}
        elif os.path.exists(template_path):
            # Non nf-core pipeline: inputs are described by inputs.template.json
            with open(template_path, "r") as f:
                pipeline = json.load(f)
            pipeline["nfcore"] = False
        else:
            raise PipelineSchemaNotFoundException(
                f"Neither nextflow_schema.json nor inputs.template.json found in {self.github}"
                f"{' @ ' + self.version if self.version else ''}"
            )
        return pipeline

    def schemas2template(self, nextflow_schema, location):
        # TODO Not sure if this is an exhaustive search of possible definitions
        # TODO parse everything in definitions
        reference = nextflow_schema["definitions"]["reference_genome_options"]["properties"]
        input = nextflow_schema["definitions"]["input_output_options"]["properties"]
        properties = {**reference, **input}
        # Check for sample-sheet CLI inputs
        samplesheets = [key for key, val in properties.items() if val.get("format") == "sample-sheet"]
        inputs = [
            {"id": key, "schema": {"type": val.get("format")}}
            for key, val in properties.items()
            if val.get("format") != "sample-sheet"
        ]
        # Check Assets for sample sheet schemas
        for schema in samplesheets:
            with open(os.path.join(location, f"assets/schema_{schema}.json"), "r") as f:
                nextflow_schema = json.load(f)
                samplesheet_props = nextflow_schema["items"]["properties"]
                fields = [{"id": key, "type": val.get("format")} for key, val in samplesheet_props.items()]
                header = "\t".join([f["id"] for f in fields]) + "\n"
                body_start = f"{{{{#{schema}}}}}\n"
                body_end = f"\n{{{{/{schema}}}}}"
                body = "\t".join([f'{{{{{f["id"]}}}}}' for f in fields])
                template = header + body_start + body + body_end
                samplesheet_input = {"id": schema, "schema": {"items": {"fields": fields}}, "template": template}
                inputs.append(samplesheet_input)
        return inputs

    def load(self):
        location = self._git_clone()
        output_name = os.path.join(location, self._file_name())
        if Path(output_name).exists():
            with open(os.path.join(location, self.entrypoint), "r") as f:
                ret = json.load(f)
            return ret