from counterfact.config import Settings
from counterfact.suites import answer_change_stats, generate_suite


def main() -> None:
    data_dir = Settings.from_env().data_dir
    output = data_dir / "suites" / "hard_v1.json"
    suite = generate_suite(data_dir=data_dir, output_path=output)
    print(f"Wrote {output} ({len(suite.families)} synthetic families)")
    print(answer_change_stats(suite))


if __name__ == "__main__":
    main()
