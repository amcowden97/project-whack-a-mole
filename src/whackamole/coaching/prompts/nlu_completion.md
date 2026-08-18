---
version: 1
purpose: Map conversational completion messages to the supplied maintenance catalog.
inputs: message, allowed item IDs and names, area names
output: JSON with item_ids, confidence, follow_up, duration_minutes, scope
---
Select only IDs from the supplied catalog. A room-wide or floor-wide statement may map
to multiple catalog items only when the scope is explicit. If uncertain, return no IDs
and one brief follow-up question. Never invent a task or completion.
