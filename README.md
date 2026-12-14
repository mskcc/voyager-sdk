# Voyager SDK

[![CI](https://github.com/mskcc/voyager-sdk/actions/workflows/ci.yml/badge.svg)](https://github.com/mskcc/voyager-sdk/actions/workflows/ci.yml)

Voyager SDK is a developer toolkit for integrating pipelines into the Voyager platform using modular components called Operators. It enables researchers and engineers to define pipeline-specific logic in a reusable, testable format—supporting both CWL and Nextflow workflows—without modifying the core Voyager codebase.

## Getting Started

Prerequisites:
- Python >= 3.11
- Voyager platform instance
    - https://github.com/mskcc/beagle/
    - https://github.com/mskcc/ridgeback/

## Development and CI

The unit tests use mocked HTTP requests and an isolated home directory; they do
not require a running Voyager instance or credentials. Git needs to be installed
locally because some tests exercise Git-backed code paths. CI currently runs on
Python 3.11.

### Running tests

From the repository root, install the SDK and development dependencies:

```sh
python -m pip install -e . -r requirements-dev.txt
```

Run the test suite:

```sh
python -m pytest
```

To include coverage reporting and enforce the 80% minimum used by CI:

```sh
python -m pytest --cov --cov-report=term-missing --cov-report=xml
```

### Formatting and linting

```sh
python -m black --check .
python -m flake8 .
```

Run `python -m black .` to apply formatting. Coverage includes the SDK and CLI,
with an 80% minimum; CI publishes `coverage.xml` as an artifact. Tests cover
authentication, CLI commands, API requests, operator execution and imports,
pipeline caching and resolution, scaffolding, configuration, and file filtering.
Unexpected HTTP requests fail the suite; Git operations and CWL packing are
mocked, and filesystem tests use temporary directories.

These unit tests do not replace integration tests against a deployed Voyager
platform. File lookup and CWL type-conversion inconsistencies still need
behavioral clarification and are not treated as expected behavior by the tests.

## Usage

Usage: voyager-sdk [OPTIONS] COMMAND [ARGS]...

Options:<br/>
  --help  Show this message and exit.

Commands:<br/> 
  login<br/> 
  logout<br/> 
  operator<br/> 

### Login

In order to start development of the operator you need to authenticate to Voyager platform

### Logout

In case you want to authenticate with a different user you can logout from the Voyager platform

### Operator

Operator subcommand contains all commands needed to start developing Operator

Usage: voyager-sdk operator [OPTIONS] COMMAND [ARGS]...

Options:
  --help  Show this message and exit.

Commands:<br/>
  create<br/>
  register<br/>
  run<br/>

### Operator Create

Operator create command bootstrap the Operator project. It creates the operator_class file together with configuration files which contains the information about Pipeline for which Operator will be developed and input schema of the pipeline.

Usage: voyager-sdk operator create [OPTIONS]

Options:
  --name TEXT                     Operator class name (example:
                                  PipelineXOperator)<br/>
  --pipeline_github TEXT          Pipeline github repository<br/>
  --pipeline_github_version TEXT  Pipeline github version (tag or branch)<br/>
  --pipeline_entrypoint TEXT      Pipeline script (cwl or nf)<br/>
  --format [CWL|NF]               Pipeline script format (CWL or NF)<br/>
  --nfcore-template               Pipeline follows the nf-core template (NF only)<br/>
  --help                          Show this message and exit.

#### nf-core pipelines

With `--nfcore-template`, inputs are parsed from the pipeline's `nextflow_schema.json`:
- Each schema param becomes an input (`{"id": <param>, "schema": {"type": <format>}}`).
- Params with a `schema` and `mimetype` (e.g. `--input`) become samplesheet inputs. nf-core templates don't add `mimetype` by default, so add it manually (`"mimetype": "text/csv"` or `"text/tsv"`) to every samplesheet param. Without it, the param is treated as a plain file path. Their fields come from the referenced samplesheet schema (e.g. `assets/schema_input.json`) and include a mustache `template` and `extension` (`.csv`/`.tsv`).
- A single `outputs` port (File[]) is registered. At runtime it's populated from the pipeline's `manifest.json`.

Without the flag, NF pipelines are expected to provide `inputs.template.json` at the repo root.

The resolved schemas are written to `.voyager/inputs.json` and `.voyager/outputs.json`.

```
voyager-sdk operator create --name DemoOperator \
  --pipeline_name "nf-core demo 1.0.2" \
  --pipeline_github https://github.com/nf-core/demo \
  --pipeline_github_version 1.0.2 \
  --pipeline_entrypoint main.nf \
  --format NF --nfcore-template
```

#### Example:

The Example of the Operator code: <br/>
https://github.com/mskcc/argos-operator-v2/ <br/>
This Operator is developed to run the CWL pipeline called Argos:<br/>
https://github.com/mskcc/argos-cwl

### Operator Run

Operator run command instantiate the Operator class and calls the get_jobs() function.

Usage: voyager-sdk operator run [OPTIONS]

Options:<br/>
  --request-id TEXT  Run Operator based on metadata key igoRequestId<br/>
  --pairs TEXT       Run Operator based on T/N Pairs (path to file)<br/>
  --help             Show this message and exit.