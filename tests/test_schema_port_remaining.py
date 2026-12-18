from types import SimpleNamespace

import pytest

from voyager_sdk.protocols.processors.schema_processor import SchemaProcessor
from voyager_sdk.protocols.port_object import PortObject, PortType


@pytest.mark.parametrize(
    ("definition", "required"),
    [
        ("File", True),
        ("string?", False),
        ("File[]", True),
        (["null", "string"], False),
        (["string", "int"], True),
    ],
)
def test_resolve_cwl_string_and_list_types(definition, required):
    result = SchemaProcessor.resolve_cwl_type(definition, required)
    assert result is not None


def test_resolve_cwl_record_type():
    definition = {
        "type": "record",
        "fields": [{"sample": "string"}, {"number": "int"}],
    }
    result = SchemaProcessor.resolve_cwl_type(definition)
    assert result["type"] == "record"
    assert set(result["fields"]) == {"sample", "number"}
    optional = SchemaProcessor.resolve_cwl_type(definition, required=False)
    assert optional[0] == "null"
    assert optional[1]["type"] == "record"


def test_resolve_cwl_array_types():
    result = SchemaProcessor.resolve_cwl_type({"type": "array", "items": "string"})
    assert result == {"type": "array", "items": "string"}
    optional = SchemaProcessor.resolve_cwl_type(
        {"type": "array", "items": "string"}, required=False
    )
    assert optional[0] == "null"

    by_list = SchemaProcessor.resolve_cwl_type(
        {"type": "array", "items": ["string", "int"]}
    )
    assert by_list["type"] == "array"


def test_port_object_init_stubs_and_repr():
    port = PortObject(
        run_id="run-1",
        name="maf",
        port_type=PortType.OUTPUT,
        schema={"type": "File"},
        secondary_files=[],
        db_value=None,
        value="/data/a.maf",
        files=[],
        port_id=3,
        notify=True,
    )
    port.port_object = SimpleNamespace(id=10)
    assert port.ready() is None
    assert port.complete("/data/a.maf", "group", "notifier") is None
    assert PortObject.from_definition("run-1", "x", PortType.INPUT, []) is None
    assert PortObject.from_db(3) is None
    assert port.to_db() is None
    assert repr(port) == "(PORT) 10: Name: maf Type: OUTPUT"
