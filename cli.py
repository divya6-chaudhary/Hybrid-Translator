import argparse
from translator import HybridTranslator

def main():
    parser = argparse.ArgumentParser(description="Translation Memory + LLM Hybrid Translator")
    parser.add_argument("--text", required=True)
    parser.add_argument("--source-language", default="English")
    parser.add_argument("--target-language", default="Hindi")
    parser.add_argument("--domain", default="general")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--force-llm", action="store_true")
    args = parser.parse_args()

    engine = HybridTranslator()
    result = engine.translate(
        args.text,
        args.source_language,
        args.target_language,
        args.domain,
        args.top_k,
        args.force_llm,
    )

    print("\nTranslation:\n", result["translation"])
    print("\nStrategy:", result["strategy"])
    print("Quality:", result["quality"]["score"])
    if result["quality"]["warnings"]:
        print("Warnings:")
        for warning in result["quality"]["warnings"]:
            print("-", warning)

if __name__ == "__main__":
    main()
