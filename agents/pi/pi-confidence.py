#!/usr/bin/env python3
"""
Pi Confidence Scorer — reads logprobs from llama-server response,
calculates average confidence, flags low-confidence generations.
"""
import json
import sys
import math

LOW_CONF_THRESHOLD = 0.6  # average probability below this = low confidence

def score_response(response_data):
    try:
        data = json.loads(response_data)
    except json.JSONDecodeError:
        # Passthrough if not JSON
        print(response_data)
        return
    
    try:
        content = data["choices"][0]["message"]["content"]
        logprobs_data = data["choices"][0].get("logprobs")
    except (KeyError, IndexError):
        print(content if 'content' in dir() else response_data)
        return
    
    if not logprobs_data or "content" not in logprobs_data:
        # No logprobs in response — return raw content
        print(content)
        return
    
    # Calculate average confidence from logprobs
    token_probs = []
    low_conf_tokens = []
    
    for token_info in logprobs_data["content"]:
        if "logprob" in token_info:
            prob = math.exp(token_info["logprob"])
            token_probs.append(prob)
            if prob < LOW_CONF_THRESHOLD:
                token = token_info.get("token", "?")
                low_conf_tokens.append((token, prob))
    
    if not token_probs:
        print(content)
        return
    
    avg_confidence = sum(token_probs) / len(token_probs)
    min_confidence = min(token_probs)
    
    # Output with confidence annotation
    if avg_confidence < LOW_CONF_THRESHOLD or min_confidence < 0.3:
        # Low confidence — flag it
        flagged_tokens = "; ".join([f"\"{t}\" ({p:.0%})" for t, p in low_conf_tokens[:5]])
        if len(low_conf_tokens) > 5:
            flagged_tokens += f" ... +{len(low_conf_tokens)-5} more"
        
        print(f"{content}")
        print(f"\n---")
        print(f"> ⚠️ **Low confidence** — avg: {avg_confidence:.0%}, min: {min_confidence:.0%}")
        print(f"> Flagged tokens: {flagged_tokens}")
        print(f"> Suggest cross-checking with Hermes/OpenClaw.")
    else:
        print(content)
        # Optionally silent confidence note
        # print(f"\n<!-- confidence: {avg_confidence:.0%} -->")

if __name__ == "__main__":
    data = sys.stdin.read()
    score_response(data)
