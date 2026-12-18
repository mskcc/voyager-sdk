class SchemaProcessor(object):

    CWLTypes = [
        "Any",
        "null",
        "boolean",
        "int",
        "long",
        "float",
        "double",
        "string",
        "File",
        "Directory",
        "array",
        "record",
    ]

    @staticmethod
    def resolve_cwl_type(input_type, required=True):
        if isinstance(input_type, dict):
            port_type = input_type.get("type")
            if port_type == "record":
                t = {"type": "record", "fields": {}}
                for item in input_type.get("fields"):
                    for key in item:
                        value = item[key]
                        t["fields"][key] = SchemaProcessor.resolve_cwl_type(value)
                return t if required else ["null", t]
            elif port_type == "array":
                items = input_type.get("items")
                if isinstance(items, list):
                    resolved_items = [
                        SchemaProcessor.resolve_cwl_type(item) for item in items
                    ]
                elif isinstance(items, str):
                    resolved_items = items
                else:
                    resolved_items = SchemaProcessor.resolve_cwl_type(items)
                t = {"type": "array", "items": resolved_items}
                return t if required else ["null", t]

        elif isinstance(input_type, list):
            resolved_types = []
            if "null" in input_type:
                required = False
                input_type.remove("null")
            for pt in input_type:
                resolved_types.append(SchemaProcessor.resolve_cwl_type(pt))
            if len(resolved_types) == 1:
                resolved_types = resolved_types[0]
            if not required:
                resolved_types = (
                    ["null"] + resolved_types
                    if isinstance(resolved_types, list)
                    else ["null", resolved_types]
                )
            return resolved_types

        elif isinstance(input_type, str):
            is_required = True
            simple_type = input_type
            if simple_type.endswith("?"):
                is_required = False
                simple_type = simple_type.replace("?", "")
            if simple_type.endswith("[]"):
                simple_type = simple_type.replace("[]", "")
                t = {"type": "array", "items": simple_type}
            else:
                if is_required:
                    t = {"type": simple_type}
                else:
                    t = {"type": ["null", simple_type]}
            return t
