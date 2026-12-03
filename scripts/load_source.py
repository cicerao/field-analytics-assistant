"""Load a file from a source through its data contract.

  python scripts/load_source.py machine_hours data/samples/machine_hours_after_upgrade.csv
  python scripts/load_source.py machine_hours <file> --with-claude    (needs ANTHROPIC_API_KEY)
"""
import argparse
import json

from field_analytics import assistant, contracts, intake


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source")
    parser.add_argument("file")
    parser.add_argument("--with-claude", action="store_true", help="ask Claude to propose the rename")
    args = parser.parse_args()

    if args.with_claude:
        import anthropic

        client = anthropic.Anthropic()
        result = intake.load(args.source, args.file, lambda s, p: contracts.propose_mapping_with_claude(s, p, client, assistant.DEFAULT_MODEL), "claude")
    else:
        result = intake.load(args.source, args.file)

    print(json.dumps(result, indent=2))
    if result["status"] == "pending_approval":
        print(f"\nA person decides:  python scripts/approve.py {result['id']} approve")
    elif result["status"] == "needs_a_person":
        print(f"\nNo rename explains this. Talk to the source owner: {result['source_owner']}.")


if __name__ == "__main__":
    main()
