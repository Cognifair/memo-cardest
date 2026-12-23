"""Local, dependency-free length policy. No account or membership inference."""
import json
from pathlib import Path

POLICY_PATH = Path(__file__).resolve().parents[2] / "references/txt/card-length-policy.json"


def load_policy(path=POLICY_PATH):
    policy = json.loads(Path(path).read_text(encoding="utf-8"))
    if policy.get("schema") != 1 or policy.get("counting") != "utf-16-le-code-units":
        raise ValueError("Unsupported length policy")
    tiers = policy.get("tiers")
    if not isinstance(tiers, dict) or set(tiers) != {"pro", "free"}:
        raise ValueError("Missing account tier")
    for limits in tiers.values():
        if (not isinstance(limits, dict) or set(limits) != {"platform", "hard", "soft"}
                or any(type(value) is not int for value in limits.values())
                or not 0 < limits["soft"] < limits["hard"] < limits["platform"]):
            raise ValueError("Invalid length limits")
    return policy


def limits_for(member):
    if member not in ("pro", "free"):
        raise ValueError("Explicit pro/free tier required")
    return load_policy()["tiers"][member].copy()


def utf16_length(text):
    return len(text.encode("utf-16-le")) // 2


if __name__ == "__main__":
    print(json.dumps(load_policy(), ensure_ascii=False, indent=2))
