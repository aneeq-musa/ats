import argparse
import json
import os

from atsdata.tools.presentation import source_header
from atsdata.tools.schemas import OPERATIONS, function_schemas


def main():
    parser = argparse.ArgumentParser(description="ATS data foundation CLI")
    parser.add_argument("operation", choices=[*OPERATIONS, "schemas"])
    parser.add_argument("arguments", nargs="?", default="{}", help="JSON request object")
    args = parser.parse_args()
    if args.operation == "schemas":
        print(json.dumps(function_schemas(), indent=2))
        return
    from atsdata.api.app import composition

    dispatcher, auth = composition()
    consumer, config = auth.authenticate(os.environ.get("ATS_API_KEY", ""))
    result = dispatcher.call(args.operation, json.loads(args.arguments), consumer, config)
    print(json.dumps(result, indent=2, default=str))
    print(
        "\n"
        + source_header(
            result, {n: p["label"] for n, p in dispatcher.service.config["providers"].items()}
        )
    )


if __name__ == "__main__":
    main()
