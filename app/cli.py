import argparse
import json
from pathlib import Path
from .schemas import ScenarioRequest
from .engine import calculate_scenario


def main():
    parser = argparse.ArgumentParser(description="Run C3 sourcing scenario locally.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--scenario", default=None)
    parser.add_argument("--supplier-cap", type=float, default=None)
    args = parser.parse_args()
    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    if args.scenario:
        data["scenario"] = args.scenario
    if args.supplier_cap is not None:
        data["supplier_cap"] = args.supplier_cap
    result = calculate_scenario(ScenarioRequest.model_validate(data))
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
