"""Read the usage log and print what people ask for most.  Usage: python scripts/top_questions.py"""
from field_analytics import usage


def main() -> None:
    summary = usage.summarize(usage.read())
    if not summary["queries"] and not summary["repeated_questions"]:
        print("The usage log is empty. Ask a few questions through the app or the MCP server first.")
        return
    print(f"{summary['queries']} queries logged\n")
    print("Most requested views (candidates for a screen or dashboard):")
    for row in summary["most_requested"]:
        print(f"  {row['count']:4}  {row['view']}")
    if summary["refusals"]:
        print("\nRefusals (missing access, or a question nobody has defined yet):")
        for row in summary["refusals"]:
            print(f"  {row['count']:4}  {row['role']}: {row['reason']}")
    if summary["repeated_questions"]:
        print("\nQuestions asked more than once:")
        for row in summary["repeated_questions"]:
            print(f"  {row['count']:4}  {row['question']}")


if __name__ == "__main__":
    main()
