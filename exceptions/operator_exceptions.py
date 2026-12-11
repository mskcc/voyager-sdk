class MissingArgumentsException(Exception):
    code = 401


class OperatorNotFoundException(Exception):
    code = 402



class PipelineSchemaNotFoundException(Exception):
    code = 403


class OperatorContainerException(Exception):
    code = 404

    def __init__(self, message, exit_code=None, stderr=None):
        super().__init__(message)
        self.exit_code = exit_code
        self.stderr = stderr


class OperatorBuildException(Exception):
    code = 405
