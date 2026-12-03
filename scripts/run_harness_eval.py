"""Harness-optimization experiment: run one harness variant over a set of instances, report resolve rate.

Used for both arms of the comparison: base Qwen3.5-4B and the GRPO adapter (served via vLLM
on an OpenAI-compatible endpoint), each with the baseline and the optimized harness.
"""


def main() -> None:
    # TODO(user): args (instances, model/endpoint, harness variant, output dir); for each instance
    # run harness.agent.CodeAgent in harness.env.Environment, grade with harness.eval.harness.evaluate,
    # write per-instance results + aggregate resolve rate.
    raise NotImplementedError


if __name__ == "__main__":
    main()
