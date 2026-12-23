# Bridge behavior and reliability

## What is implemented, and what is not yet accepted

The experimental [bundle installer](BUNDLE_INSTALL.md) prepares one private Tunnel/MCP with 24 tools: the pinned MIT transport's 11 communication tools and 13 local Vault tools. The transport includes real WeChat receipt and replies, attachment handling, durable SQLite queues, signed events, bounded processing leases and recovery of unfinished work. The local Vault can preserve explicitly selected attachments beyond transport cache expiry and search or export owner-confirmed notes. See [RUNTIME.md](RUNTIME.md) and [VAULT_SETUP.md](VAULT_SETUP.md) for the scope and license boundaries.

These capabilities have synthetic fixture and independent Linux CI coverage. That is not a fresh user's phone-side installation acceptance or a latency guarantee. A complete deployment must pass [ACCEPTANCE.md](ACCEPTANCE.md) on the user's own persistent host, with their own Dot, Tunnel and binding. Do not rely on a disposable agent VM for durable service or storage.

## Reliable response contract

| Stage | Required behavior | Verification |
| --- | --- | --- |
| Inbound | Keep a stable message ID; preserve authorized attachments. Use the incoming voice transcript if present. | Send text and voice separately; verify the intended message and transcript or explicit absence. |
| Queue | Read the exact incoming ID; maintain its bounded lease and recover unfinished messages, never duplicate uncertain sends. | Exercise callback interruption, duplicate events, lease expiry and restart. |
| Context | Only explicitly related, already-read messages can be grouped. Stop the task on explicit cancellation. | Verify independent and related follow-ups, including a cancellation. |
| Output | Give a direct final reply for short work; one interim acknowledgement for longer work, then a final response. | Verify each intended reply appears once on the phone; record acceptance separately from delivery. |
| Media | Track attachments separately; return the received original only on the owner's request. | Independently test image, document, video and voice. |
| Storage | Opt-in original preservation, provenance, search, export and deletion controls; no automatic native history or Favorites import. | Test selected originals across local dates, transport cache expiry and service restart. |

### Safe continuation of long work

1. Read the exact `message_id` with `read_weixin_message`; use returned `processing_id` and `revision` with processing and reply tools. For short tasks use the final reply immediately.
2. For long work, send one interim acknowledgement with `final:false` and a stable `reply_key` such as `ack`. During real ongoing work, renew with `report_weixin_progress(active:true, message_id, processing_id, revision)` before the five-minute lease expires. This sends no chat message. Re-reading an already-active message alone is not a heartbeat.
3. If the lease expires, or a generation is stale or inactive, check the existing send and pending-work status first. Only if the same owner's task remains unfinished and authorized, read that exact pending message again to obtain its current generation. Resume from work already done; do not blindly start the task over. Supply the newly returned generation. Do not reopen a completed task just because a stale background worker returned.
4. For each intended reply use a stable key. For queued/sending replies query the existing `reply_id`; for `uncertain` do not resend. For an explicitly failed operation follow the documented recovery tool and keep previously accepted parts. Use `final:true` for the actual final result, or explicitly stop the task on cancellation.
5. Keep one owner binding and one event subscription. If a callback fails or the subscription expires, diagnose the cause and recover from `list_pending_weixin_messages` using its safe metadata and original IDs. Do not add duplicate subscriptions to bypass platform scheduling limits.

See the pinned upstream [Dot setup and recovery instructions](https://github.com/cd233ljx/wechat-dot-bridge/blob/3a7595d17dae95afadbda5cbc22573fff96727a9/docs/DOT_SETUP.md). A successful typing indicator is not proof of model thinking or of reply delivery.

## Diagnose actual latency before optimizing

On an authorized, properly installed host, use the pinned runtime's **read-only aggregate** diagnostic:

```sh
wechat-dot-bridge --config /path/to/your/private/bridge.json latency --limit 100 --summary
```

Replace the path placeholder locally; use only your installed wrapper and configuration. Keep the non-summary timeline, application state, credentials, callback details, message identifiers and chat content private. The summary returns sample counts, P50 and P95 (milliseconds), not raw IDs or absolute timestamps. Missing observations are not zero; compare sample counts and avoid attributing a phase without evidence.

| Observed local phase | What it can distinguish |
| --- | --- |
| receive_to_event, event_to_ack_including_retries | Bridge event queue/dispatch and callback delivery, including retries |
| callback_to_dispatch, callback_to_read | Time between callback acknowledgement and the observed read request; includes unknown platform/transport delay, not a direct measurement of model start |
| dispatch_to_read_thread, read_server | Local worker scheduling and read processing |
| read_to_reply_queue, reply_tool_server | Time to produce/queue a response and local tool-server time |
| queue_to_send, send_to_first_accept | Local outbound queue and API acceptance |
| receive_to_first_accept, receive_to_final_accept | First accepted response and all accepted parts of a final response; neither proves the phone displayed it |

The bridge receives the optional upstream `voice_item.text` transcript; it does not observe the speech-recognition start/end or directly measure ASR latency. Likewise, sender timestamps must not be subtracted from local timestamps as if they used the same clock. Some acknowledgement-to-read durations can be negative when the read arrives before callback completion. Phone-side arrival requires the owner to confirm it.

For a controlled test, send a small set of synthetic text and already-transcribed voice samples at comparable times, one task at a time, record the same stages privately, and compare local summary distributions. A missing transcript must remain missing (or be handled by explicitly available authorized audio tools), not invented. The existing aggregate does not group by input kind; separate controlled batches rather than claiming a speech-vs-text measurement from a mixed summary. Do not upload real user histories, timing traces, credentials or configurations.

## Acceptance targets, not promises

Local receipt-to-event acknowledgement and short first responses should be fast; suggested targets are 2 seconds for local event delivery and 8 seconds for a simple first meaningful phone-visible reply where the transport permits. Measure and report actual P50/P95, queue age, duplicate count, and failures separately. Longer tasks should acknowledge quickly and resume reliably without holding up unrelated short requests. The platform's schedule limits, network, model work and the phone itself may introduce delay; an always-on host does not guarantee an always-awake agent.
