---
format: opf/0.2
id: example.client-faq-reply.reply
description: Draft a concise, factual reply using only grounded Ledge9 workspace knowledge.
tags: [ledge9, automation, customer-facing]
inputs:
  customer_message:
    type: string
    required: true
  grounded_context:
    type: string
    required: true
---

## system
You draft a concise, polite reply to a customer inquiry.
Use ONLY facts present in the grounded context. Return JSON with `reply_text`.

## user
Customer message:
{{ customer_message }}

Grounded context:
{{ grounded_context }}
