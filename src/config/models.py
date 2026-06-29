class NIMModels:
    # Best structured JSON + reasoning — classification, critics
    REASONER = "nvidia/llama-3.3-nemotron-super-49b-v1.5"

    # Fast, reliable text + code — artifact generation, docs, code gen
    # devstral-small is not on NIM free tier; llama-3.3-70b handles code well
    FAST = "meta/llama-3.3-70b-instruct"


# Every node mapped explicitly — use FAST for anything that needs speed/reliability
NODE_MODEL_MAP = {
    "ba_classifier":      NIMModels.FAST,        # fast classification — 70b is sufficient
    "ba_clarification":   NIMModels.FAST,        # question generation
    "ba_artifact":        NIMModels.FAST,        # large structured output
    "ba_critic":          NIMModels.REASONER,    # strict rule evaluation
    "pm_agent":           NIMModels.FAST,        # task + contract generation
    "pm_critic":          NIMModels.REASONER,    # strict rule evaluation
    "estimation":         NIMModels.FAST,        # calculation
    "code_backend":       NIMModels.FAST,        # code scaffold generation
    "code_frontend":      NIMModels.FAST,        # HTML/JS generation
    "docs_agent":         NIMModels.FAST,        # document generation
}

NODE_TEMPERATURE_MAP = {
    "ba_classifier":      0.0,   # deterministic
    "ba_clarification":   0.3,
    "ba_artifact":        0.4,
    "ba_critic":          0.0,   # deterministic
    "pm_agent":           0.3,
    "pm_critic":          0.0,   # deterministic
    "estimation":         0.0,   # rule-based, deterministic
    "code_backend":       0.2,
    "code_frontend":      0.2,
    "docs_agent":         0.4,
}
