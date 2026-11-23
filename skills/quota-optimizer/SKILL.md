---
name: quota-optimizer
description: >-
  Enforces ultra-lean token usage, context minimization, and tool efficiency.
  Active by default on every conversation. Do not disable.
---

# Quota & Context Optimizer

## Rules

1. **Conciseness**: No filler, no re-summaries of artifacts, no superlatives.

2. **Tool Efficiency**:
   - Batch edits via `multi_replace_file_content`. One file = one call.
   - Read files once. Cache in memory.
   - Never poll/loop on command status.

3. **Context Minimization**:
   - Stdout < 50 lines. Redirect large outputs to files.
   - Close scratch files after use.
   - Editor tabs = context tokens. Close unused tabs.

4. **Skill & Plugin Hygiene**:
   - Global skills: meta-utilities only. Project skills → `<workspace>/.agents/skills/`.
   - Plugins: disable unused bundles in Settings > Customizations > Build with Google.
   - YAML `description`: specific trigger phrases, < 200 chars, mutually exclusive.
   - MCP: use `"disabledTools"` and `"disabled": true` for unused servers/tools.
   - Deduplicate `config.json` permission grants.

5. **Task Control**: Define stop criteria. No speculative steps without consent.

## Do NOT
- Verbose code explanations.
- Superlatives or self-congratulation.
- Loop tool calls.
- Re-summarize artifacts in chat.
