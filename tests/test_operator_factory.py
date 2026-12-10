import sys

import pytest


def test_import_operator_loads_class_from_file(tmp_path, monkeypatch):
    from voyager_sdk.operator.operator_factory import OperatorFactory

    module_name = "voyager_test_operator"
    monkeypatch.delitem(sys.modules, module_name, raising=False)
    source = tmp_path / "operator.py"
    source.write_text(
        "class SampleOperator:\n"
        "    def get_jobs(self):\n"
        "        return [{'name': 'sample', 'inputs': {'sample': 'S1'}}]\n"
    )
    try:
        operator_class = OperatorFactory.import_operator(
            f"{module_name}.SampleOperator", str(source)
        )
        assert operator_class().get_jobs() == [
            {"name": "sample", "inputs": {"sample": "S1"}}
        ]
    finally:
        sys.modules.pop(module_name, None)


def test_import_installed_operator_uses_python_imports(tmp_path, monkeypatch):
    from voyager_sdk.operator.operator_factory import OperatorFactory

    module_name = "voyager_test_installed_operator"
    source = tmp_path / f"{module_name}.py"
    source.write_text(
        "class SampleOperator:\n"
        "    def get_jobs(self):\n"
        "        return [{'name': 'installed'}]\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, module_name, raising=False)
    try:
        operator_class = OperatorFactory.import_installed_operator(
            f"{module_name}.SampleOperator"
        )
        assert operator_class().get_jobs() == [{"name": "installed"}]
        with pytest.raises(AttributeError):
            OperatorFactory.import_installed_operator(f"{module_name}.MissingOperator")
    finally:
        sys.modules.pop(module_name, None)
