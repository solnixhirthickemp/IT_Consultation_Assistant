class NIMModels:
    # Best structured JSON + reasoning — classification, critics
    REASONER = "nvidia/llama-3.3-nemotron-super-49b-v1.5"

    # Fast, reliable text + code — artifact generation, docs, code gen.
    # llama-3.1-8b runs ~70 tok/s on the NIM free tier (vs ~7 tok/s for 70b),
    # making a full live pipeline run complete in ~2 min instead of ~20.
    FAST = "meta/llama-3.1-8b-instruct"
    # Higher quality but ~10x slower on the free tier — kept for reference.
    FAST_70B = "meta/llama-3.3-70b-instruct"


# Every node mapped explicitly — use FAST for anything that needs speed/reliability
NODE_MODEL_MAP = {
    "ba_classifier":      NIMModels.FAST,        # fast classification — 70b is sufficient
    "ba_clarification":   NIMModels.FAST,        # question generation
    "ba_artifact":        NIMModels.FAST,        # large structured output
    "ba_critic":          NIMModels.FAST,        # FAST for demo speed (was REASONER)
    "pm_agent":           NIMModels.FAST,        # task + contract generation
    "pm_critic":          NIMModels.FAST,        # FAST for demo speed (was REASONER)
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
